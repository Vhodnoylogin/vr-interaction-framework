#pragma once
#include "body_slots_player_api.h"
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
    std::uint64_t id() const { return row->configured.instance.instanceHandle; }
};
struct Intent {
    PlayerAction action{};
    std::uint32_t side{};
    std::uint64_t instance{};
    StockGrabIdentity object{};
    std::uint32_t equipped{}; // exact equipment form at the start of a tap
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
                            unsigned category=0) noexcept {
    const Target* best{};
    float bestD{};
    for (auto& t : targets) {
        const auto& row = *t.row;
        if (row.availability || !(row.insideHands & side) || !(row.configured.instance.effective.handMask & side)) continue;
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
        if (auto* compatible=winner(slots,side,hand,category)) return compatible;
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
    std::uint64_t epoch_{}, frame_{}, near_{}, armed_{}, body_{}, anchor_{}, revision_{};
    double time_{}, start_{};
    unsigned device_{}, dropFrames_{};
    StockGrabIdentity drop_{};
    struct Tap {
        std::uint64_t id{}, body{}, anchor{};
        InputItem item;
    } tap_{};
    bool moving_{};
public:
    std::uint64_t near() const noexcept { return near_; }
    bool armed() const noexcept { return armed_ != 0; }
    void reset() noexcept { *this = {}; }

    Intent sample(const StockGrabFrame& frame, unsigned side, std::span<const Target> slots,
                  double now, std::uint64_t viewRevision, bool busy, InputItem item={}) noexcept {
        if (side != Left && side != Right) return {};
        const auto& h = frame.hands[side-1];
        const auto& old = frame.before[side-1];
        if (busy || !frame.eventsComplete || frame.eventCount > kMaxStockGrabEvents ||
            !h.device || !h.poseValid || h.triggerDown || old.triggerDown || !std::isfinite(now)) {
            reset();
            return {};
        }
        const bool continuous = frame.epoch && frame.epoch == epoch_ && frame.frame == frame_ + 1 &&
            device_ == h.device && old.device == h.device && old.poseValid && now >= time_ &&
            now-time_ < 0.25 && viewRevision == revision_;
        auto* candidate = winner(slots, side, h.position);
        if (h.holding || old.holding)
            candidate=storageTarget(slots,side,h.position,candidate,item.category);
        const auto id = candidate ? candidate->id() : 0;
        const bool same = candidate && id == near_ && candidate->row->bodyGeneration == body_ &&
            candidate->row->anchorGeneration == anchor_;
        if (!continuous) reset();
        epoch_ = frame.epoch;
        frame_ = frame.frame;
        device_ = h.device;
        time_ = now;
        revision_ = viewRevision;
        near_ = id;
        if (!armed_ && candidate) {
            body_ = candidate->row->bodyGeneration;
            anchor_ = candidate->row->anchorGeneration;
        }
        if (!continuous) return {};
        const bool up = old.gripDown && !h.gripDown;
        const bool down = !old.gripDown && h.gripDown;

        // World storage needs an observed button release AND the exact subsequent
        // HIGGS drop, never a free hand, a grab transfer or a synthetic event.
        if (old.holding || h.holding || dropFrames_) {
            armed_ = 0;
            moving_ = false;
            if (same && up && old.holding && old.held.referenceHandle && old.held.referenceFormId && old.held.baseFormId) {
                drop_ = old.held;
                dropFrames_ = 4;
            }
            if (!same || h.gripDown || (h.holding && h.held != drop_) ||
                (frame.hands[2-side].holding && frame.hands[2-side].held == drop_)) dropFrames_ = 0;
            if (dropFrames_) {
                --dropFrames_;
                if (!h.holding) {
                    dropFrames_ = 0;
                    if (matches(frame, side, StockGrabEventKind::Dropped, drop_) &&
                        !matches(frame, Left, StockGrabEventKind::Grabbed, drop_) &&
                        !matches(frame, Right, StockGrabEventKind::Grabbed, drop_))
                        return {PlayerAction::StoreWorld, side, id, drop_};
                }
            }
            return {};
        }
        for (unsigned i = 0; i < frame.eventCount; ++i) {
            if (frame.events[i].physicalHand == side) { reset(); return {}; }
        }
        if (!armed_ && down && id) {
            armed_ = id;
            // A short tap stores equipment, but pulling or editing addresses
            // the original zone. Resolve both targets once, before the gesture.
            const auto* stow=storageTarget(slots,side,h.position,candidate,item.category);
            tap_={stow->id(),stow->row->bodyGeneration,stow->row->anchorGeneration,item};
            start_ = now;
            moving_ = false;
            return {};
        }
        if (!armed_) return {};
        auto* target = findTarget(slots, armed_);
        if (!target || target->row->bodyGeneration != body_ || target->row->anchorGeneration != anchor_ ||
            now-start_ > 15 || !(target->row->configured.instance.effective.handMask & side)) {
            reset();
            return {};
        }
        const auto active = armed_;
        const bool inside = (target->row->insideHands & side) != 0;
        if (up || !h.gripDown) {
            armed_ = 0;
            if (!up) return {};
            if (moving_) {
                moving_ = false;
                return {inside && now-start_ >= 3.0 ? PlayerAction::Clear : PlayerAction::Move, side, active};
            }
            if (now-start_ <= 0.65) {
                const auto* stow=findTarget(slots,tap_.id);
                if (stow && (stow->row->insideHands & side) &&
                    (stow->row->configured.instance.effective.handMask & side) &&
                    stow->row->bodyGeneration==tap_.body && stow->row->anchorGeneration==tap_.anchor)
                    return {PlayerAction::Stow,side,tap_.id,{0,0,tap_.item.base},tap_.item.equipped};
            }
        } else if (!moving_) {
            if (!inside) {
                armed_ = 0;
                return {PlayerAction::Draw, side, active};
            }
            if (now-start_ >= 1.5) {
                moving_ = true;
                return {PlayerAction::Moving, side, active};
            }
        }
        return {};
    }
};
} // namespace body_slots::player
