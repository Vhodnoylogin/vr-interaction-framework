#pragma once
#include "button_sequence.h"
#include "body_slots_runtime_api.h"
#include "body_slots_stock_grab_api.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <span>

namespace body_slots::player {
struct Target {
    const PlayerSlot* slot;
    const RuntimeRecord* row;
    const PlayerBindings* bindings{};
    const ControlMap* controls{&stockControls};
    std::uint64_t id() const { return row->configured.instance.instanceHandle; }
    bool inventory() const { return !bindings || slot->Choose; }
    bool accepts(PlayerButton button) const {
        return (inventory() && controls->get(button).enabled()) || (bindings && bound(actions(*bindings,button)));
    }
    Command command(PlayerButton button, PlayerGesture kind) const {
        if (bindings && callback(actions(*bindings,button),kind)) return Command::Handler;
        return inventory() ? controls->get(button).get(kind) : Command::None;
    }
    ButtonTiming timing(PlayerButton button) const {
        const auto hold=command(button,PlayerGesture::Hold);
        const auto twice=command(button,PlayerGesture::DoubleTap);
        const auto delay=bindings && bindings->holdMs ? bindings->holdMs : controls->holdMs;
        const auto gap=bindings && bindings->doubleTapMs ? bindings->doubleTapMs : controls->doubleTapMs;
        return {hold==Command::Edit ? 1500u : hold==Command::None ? 0u : delay, twice==Command::None ? 0u : gap};
    }
};
struct Intent {
    PlayerAction action{};
    std::uint32_t side{};
    std::uint64_t instance{};
    StockGrabIdentity object{};
    std::uint32_t equipped{}; // exact equipment form at the start of a tap
    PlayerInputEvent input{}; // dispatch or inspect, no stock transfer
    Command route{};
};
struct InputItem {
    std::uint32_t equipped{}, base{}, category{};
};
inline bool matches(const StockGrabFrame& frame, std::uint32_t hand, StockGrabEventKind kind,
                    StockGrabIdentity object) noexcept {
    if (!frame.eventsComplete || frame.eventCount > kMaxStockGrabEvents) return false;
    for (std::size_t i = 0; i < frame.eventCount; ++i) {
        const auto& e = frame.events[i];
        if (e.physicalHand == hand && e.kind == kind && e.object == object) return true;
    }
    return false;
}
inline float distance2(const float* a, const float* b) noexcept {
    float v{};
    for (int i = 0; i < 3; ++i) v += (a[i]-b[i]) * (a[i]-b[i]);
    return v;
}
inline bool before(const PlayerSlot& a, const PlayerSlot& b) {
    const int order = std::strcmp(a.definition.provider, b.definition.provider);
    return order ? order < 0 : std::strcmp(a.definition.key, b.definition.key) < 0;
}
inline const Target* winner(std::span<const Target> targets, unsigned side, const float* hand,
                            unsigned category=0, PlayerButton button=PlayerButton::Grip, bool storage=false) noexcept {
    const Target* best{};
    float bestD{};
    for (auto& t : targets) {
        const auto& row = *t.row;
        if (row.availability || !(row.insideHands & side) || !(row.configured.instance.effective.handMask & side)) continue;
        if (storage ? !t.inventory() : !t.accepts(button)) continue;
        if (category && !(row.configured.instance.effective.contentMask & category)) continue;
        const float d = distance2(hand, row.regionCenter);
        if (!std::isfinite(d)) continue;
        if (!best || t.slot->priority > best->slot->priority ||
           (t.slot->priority == best->slot->priority && (d < bestD || (d == bestD && before(*t.slot, *best->slot))))) {
            best = &t;
            bestD = d;
        }
    }
    return best;
}
inline const Target* findTarget(std::span<const Target> targets, std::uint64_t id) noexcept {
    for (auto& t : targets) if (id && t.id() == id && !t.row->availability) return &t;
    return nullptr;
}
// Preserve rejection feedback if no overlapping slot accepts that category.
// A consumer veto on the selected slot never routes to a different slot.
inline const Target* storageTarget(std::span<const Target> slots, unsigned side, const float* hand,
                                   const Target* first, unsigned category) noexcept {
    if (first && category && !(first->row->configured.instance.effective.contentMask & category))
        if (auto* compatible=winner(slots,side,hand,category,PlayerButton::Grip,true)) return compatible;
    return first;
}
// Convert the displacement of the access center from world back into anchor
// coordinates. The current slot rotation and local center remain unchanged.
inline bool relocate(const RuntimeRecord& row, const float* hand, float* position) noexcept {
    if (!std::isfinite(row.world.scale) || row.world.scale <= 0) return false;
    const auto& d = row.configured.instance.effective;
    float delta[3]{};
    for (int j = 0; j < 3; ++j)
        for (int k = 0; k < 3; ++k)
            delta[j] += row.world.rotation[k*3+j] * (hand[k]-row.regionCenter[k]) / row.world.scale;
    for (int j = 0; j < 3; ++j) {
        position[j] = d.position[j];
        for (int k = 0; k < 3; ++k) position[j] += d.rotation[j*3+k] * delta[k];
        if (!std::isfinite(position[j]) || std::abs(position[j]) > 200) return false;
    }
    return true;
}
class Gesture {
    using Id=std::uint64_t;
    using Button=PlayerButton;
    using Kind=PlayerGesture;
    struct Pin {
        Id id{}, body{}, anchor{};
        Pin()=default;
        explicit Pin(const Target* t) : id(t->id()), body(t->row->bodyGeneration), anchor(t->row->anchorGeneration) {}
        bool matches(const Target* t) const {
            return t && t->id()==id && t->row->bodyGeneration==body && t->row->anchorGeneration==anchor;
        }
    };
    Id epoch_{}, frame_{}, revision_{};
    Pin near_{}, armed_{}, tap_{};
    double time_{};
    unsigned device_{}, dropFrames_{};
    StockGrabIdentity drop_{};
    InputItem item_{};
    ButtonSequence sequence_;
    PlayerInputEvent edge_{};
    bool moving_{}, gripNearby_{}, triggerNearby_{};

    PlayerInputEvent event(Kind kind, const Target& t, const StockGrabFrame& frame,
                           unsigned side, double now) const noexcept {
        const auto& h=frame.hands[side-1];
        PlayerInputEvent e{sizeof(PlayerInputEvent),side,sequence_.button(),kind};
        e.instance=t.id();
        e.epoch=frame.epoch;
        e.frame=frame.frame;
        e.device=h.device;
        e.equipped=item_.equipped;
        e.radius=t.row->radius;
        e.inside=(t.row->insideHands & side)!=0;
        std::copy_n(h.position,3,e.position);
        std::copy_n(t.row->regionCenter,3,e.center);
        sequence_.stamp(e,now);
        return e;
    }
    void observe(Kind kind, const Target& target, const StockGrabFrame& frame, unsigned side, double now) noexcept {
        if (target.bindings && target.bindings->observe)
            edge_=event(kind,target,frame,side,now);
    }
    // Every gesture has exactly one route. Action-only zones cannot issue
    // inventory commands, and no binding can redirect an in-flight action.
    Intent resolve(Kind kind, const Target& target, std::span<const Target> slots,
                   const StockGrabFrame& frame, unsigned side, double now) noexcept {
        if (kind==Kind::None) return {};
        const auto button=sequence_.button();
        const auto route=target.command(button,kind);
        if (route==Command::Handler || route==Command::Inspect)
            return {PlayerAction::None,side,target.id(),{},item_.equipped,event(kind,target,frame,side,now),route};
        if (route==Command::Stow) {
            auto* stow=findTarget(slots,tap_.id);
            if (tap_.matches(stow) && (stow->row->insideHands & side) &&
                (stow->row->configured.instance.effective.handMask & side))
                return {PlayerAction::Stow,side,tap_.id,{0,0,item_.base},item_.equipped};
        } else if (route==Command::Draw || route==Command::Equip) {
            return {PlayerAction::Draw,side,target.id(),{},item_.equipped,{},route};
        } else if (route==Command::Edit) {
            moving_=true;
            return {PlayerAction::Moving,side,target.id()};
        }
        return {};
    }

    Intent worldDrop(const StockGrabFrame& frame, unsigned side, bool same) noexcept {
        const auto& h=frame.hands[side-1];
        const auto& old=frame.before[side-1];
        sequence_.clear();
        moving_=false;
        if (same && old.gripDown && !h.gripDown && old.holding && old.held.referenceHandle &&
            old.held.referenceFormId && old.held.baseFormId) {
            drop_=old.held;
            dropFrames_=4;
        }
        if (!same || h.gripDown || (h.holding && h.held!=drop_) ||
            (frame.hands[2-side].holding && frame.hands[2-side].held==drop_)) dropFrames_=0;
        if (dropFrames_) {
            --dropFrames_;
            if (!h.holding) {
                dropFrames_=0;
                if (matches(frame,side,StockGrabEventKind::Dropped,drop_) &&
                    !matches(frame,Left,StockGrabEventKind::Grabbed,drop_) &&
                    !matches(frame,Right,StockGrabEventKind::Grabbed,drop_))
                    return {PlayerAction::StoreWorld,side,near_.id,drop_};
            }
        }
        return {};
    }
public:
    Id near() const noexcept { return near_.id; }
    bool gripNearby() const noexcept { return gripNearby_; }
    bool triggerNearby() const noexcept { return triggerNearby_; }
    bool started(Button button) const noexcept {
        return sequence_.active() && sequence_.button()==button && !sequence_.waiting();
    }
    const PlayerInputEvent& edge() const noexcept { return edge_; }
    void reset() noexcept { *this={}; }

    Intent sample(const StockGrabFrame& frame, unsigned side, std::span<const Target> slots,
                  double now, Id viewRevision, bool busy, InputItem item={},
                  const StockGrabFrame* physical=nullptr) noexcept {
        edge_={};
        if (side!=Left && side!=Right) return {};
        const auto& h=frame.hands[side-1];
        const auto& old=frame.before[side-1];
        if (busy || !frame.eventsComplete || frame.eventCount>kMaxStockGrabEvents ||
            !h.device || !h.poseValid || !std::isfinite(now)) {
            reset();
            return {};
        }
        const bool continuous=frame.epoch && frame.epoch==epoch_ && frame.frame==frame_+1 &&
            device_==h.device && old.device==h.device && old.poseValid && now>=time_ &&
            now-time_<.25 && viewRevision==revision_;
        if (!continuous) reset();
        epoch_=frame.epoch;
        frame_=frame.frame;
        device_=h.device;
        time_=now;
        revision_=viewRevision;

        const bool world=h.holding || old.holding || dropFrames_;
        auto* grip=winner(slots,side,h.position,0,Button::Grip,world);
        if (world) grip=storageTarget(slots,side,h.position,grip,item.category);
        auto* trigger=physical && !world ? winner(slots,side,h.position,0,Button::Trigger) : nullptr;
        const bool onTrigger=sequence_.active() && sequence_.button()==Button::Trigger;
        const bool readRaw=physical && (trigger || onTrigger);
        const bool triggerNow=readRaw ? physical->hands[side-1].triggerDown : h.triggerDown;
        const bool triggerOld=readRaw ? physical->before[side-1].triggerDown : old.triggerDown;
        // Keep stock trigger cancellation outside opted-in zones. No chords,
        // no inherited press across a device, UI or hand-owner change.
        if (((triggerNow || triggerOld) && ((!trigger && !onTrigger) || h.gripDown || old.gripDown)) ||
            (onTrigger && !physical)) {
            reset();
            return {};
        }
        gripNearby_=grip!=nullptr;
        triggerNearby_=trigger!=nullptr;
        auto* hover=trigger && (triggerNow || !grip) ? trigger : grip;
        const bool same=near_.matches(hover);
        near_=hover ? Pin(hover) : Pin{};
        if (!continuous) return {};
        if (world) return worldDrop(frame,side,same);
        for (unsigned i=0;i<frame.eventCount;++i) {
            if (frame.events[i].physicalHand==side) { reset(); return {}; }
        }

        const bool gripDown=h.gripDown && !old.gripDown;
        const bool triggerDown=triggerNow && !triggerOld;
        const Button button=triggerDown ? Button::Trigger : Button::Grip;
        const auto* candidate=triggerDown ? trigger : grip;
        Intent due{};
        if (sequence_.active()) {
            auto* target=findTarget(slots,armed_.id);
            const bool pressed=onTrigger ? triggerNow : h.gripDown;
            const bool before=onTrigger ? triggerOld : old.gripDown;
            if (!armed_.matches(target) || sequence_.timedOut(now) ||
                !(target->row->configured.instance.effective.handMask & side)) {
                reset();
                return {};
            }
            const bool inside=(target->row->insideHands & side)!=0;
            if (sequence_.waiting()) {
                // Never transfer a deferred tap to a different zone or button.
                if (!inside || ((gripDown || triggerDown) && (button!=sequence_.button() ||
                    !armed_.matches(candidate) || item.equipped!=item_.equipped))) {
                    sequence_.clear();
                } else if (sequence_.expired(now)) {
                    due=resolve(Kind::Tap,*target,slots,frame,side,now);
                    sequence_.clear();
                } else if (pressed && !before) {
                    sequence_.second(now);
                    observe(Kind::Press,*target,frame,side,now);
                    return {};
                } else return {};
            } else {
                if (!before) { reset(); return {}; }
                if (!pressed) observe(Kind::Release,*target,frame,side,now);
                const auto kind=sequence_.sample(now,pressed,inside);
                if (moving_ && !pressed) {
                    moving_=false;
                    return {inside && now-sequence_.start()>=3. ? PlayerAction::Clear : PlayerAction::Move,
                            side,armed_.id};
                }
                return resolve(kind,*target,slots,frame,side,now);
            }
        }
        if ((gripDown || triggerDown) && candidate) {
            // Capture the possible storage and pull targets on press. A
            // later movement or contact cannot redirect the input.
            armed_=Pin(candidate);
            item_=item;
            tap_=candidate->inventory() && button==Button::Grip ?
                Pin(storageTarget(slots,side,h.position,candidate,item.category)) : armed_;
            moving_=false;
            sequence_.begin(button,frame.frame,now,candidate->timing(button));
            observe(Kind::Press,*candidate,frame,side,now);
        }
        return due;
    }
};
} // namespace body_slots::player
