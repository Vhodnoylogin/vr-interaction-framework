#include "service.h"
#include "gestures.h"
#include "native_grip.h"
#include "backend.h"
#include "config.h"
#include "runtime.h"
#include "instances.h"
#include "runtime_saved.h"
#include "validation.h"
#include "higgs_stock_grab.h"
#include <chrono>
#include <fstream>
#include <mutex>
#include <string>
#include <stdexcept>
#include <utility>

extern "C" const body_slots::Api* BS_CALL BodySlots_QueryInterface(std::uint32_t, std::uint32_t) noexcept;
extern "C" const body_slots::ConfigurationApi* BS_CALL BodySlots_QueryConfigurationInterface(std::uint32_t, std::uint32_t) noexcept;
extern "C" const body_slots::InstanceApi* BS_CALL BodySlots_QueryInstanceInterface(std::uint32_t, std::uint32_t) noexcept;
extern "C" const body_slots::InstanceConfigurationApi* BS_CALL BodySlots_QueryInstanceConfigurationInterface(std::uint32_t, std::uint32_t) noexcept;

namespace body_slots::player {
namespace {
using Action = PlayerAction;
using Result = PlayerOutcome;
using Reason = PlayerReason;
using Id = std::uint32_t;
using Handle = std::uint64_t;
using Clock = std::chrono::steady_clock;
const Api& registry() { return *BodySlots_QueryInterface(1, sizeof(Api)); }
const InstanceApi& instances() { return *BodySlots_QueryInstanceInterface(1, sizeof(InstanceApi)); }
const InstanceConfigurationApi& editor() { return *BodySlots_QueryInstanceConfigurationInterface(1, sizeof(InstanceConfigurationApi)); }
const StockGrabApi3& grab() {
    return *reinterpret_cast<const StockGrabApi3*>(game::QueryStockGrabApi(kStockGrabConfiguredApiVersion, sizeof(StockGrabApi3)));
}
struct Entry {
    PlayerSlot slot{};
    Handle writer{}, revision{}, instance{};
    Id assigned{};
    PlayerBindings bindings{};
    ControlMap controls{};
    bool managed() const { return !slot.Choose && !bindings.structSize; }
};
struct Pending {
    Handle instance{}, epoch{}, frame{}, anchor{}, body{}, revision{};
    Id side{}, device{}, armor{};
    StockGrabIdentity object{};
    StockGrabRequest request{};
    Handle operation{};
    bool submitted{};
};
struct Snapshot {
    PlayerView header{sizeof(PlayerView), kPlayerApiVersion};
    PlayerReceipts receipts{sizeof(PlayerReceipts), kPlayerReceiptsVersion};
    std::array<PlayerSlotState, kMaxPlayerSlots> rows{};
};
struct State {
    std::mutex publication;
    Snapshot published;
    std::vector<Entry> entries;
    PlayerEquipment adapter{};
    Handle generation{}, reader{}, customizer{}, sequence{};
    PlayerEvent latest{};
    std::array<PlayerReceipt,2> last{};
    Clock::time_point refresh{};
    std::array<Gesture, 2> gestures{};
    std::array<RuntimeRecord, kMaxInstances> records{};
    std::array<Pending,2> pending{};
    bool started{}, closed{}, leftHanded{}, readsTrigger{}, russian{};
    void record(Handle epoch, Handle frame, const Intent& intent, Result result, Reason reason=Reason::None,
                Handle operation=0, Id heldBy=0) {
        latest = {++sequence, generation, epoch, frame, intent.instance, intent.side,
                  intent.object.baseFormId, intent.object.referenceFormId, intent.action, result};
        last[intent.side-1] = {latest, operation ? operation : sequence, intent.object.referenceHandle, heldBy, reason};
    }
    void cancel() {
        gestures = {};
        for (auto& grip : nativeGrip) grip.reset();
        for (auto& trigger : nativeTrigger) trigger.reset();
        for (const auto& p : pending) if (p.instance)
            record(p.epoch, 0, {Action::Cancel,p.side,p.instance,p.object},
                   Result::Unconfirmed, Reason::Interrupted, p.operation);
        pending = {};
        refresh = {};
    }
    void invalidate() {
        cancel();
        std::lock_guard guard(publication);
        published.header = {sizeof(PlayerView), kPlayerApiVersion};
        published.receipts = {sizeof(PlayerReceipts), kPlayerReceiptsVersion};
    }
};
State& state() { static State data; return data; }
bool available(const Target& target, const StockGrabFrame& frame) {
    const auto armor = target.slot->requiredArmor;
    if (target.row->epoch != frame.epoch || target.row->frame != frame.frame ||
        target.row->availability || !target.row->anchorGeneration ||
        target.row->binding.requiredEquipmentFormId != armor) return false;
    return !armor || grab().ValidateEquipment(frame.epoch, frame.frame, armor) == Status::Ok;
}
Status add(const PlayerSlot& slot, bool external, const PlayerBindings* input=nullptr,
           const ControlMap& controls=stockControls) {
    auto& data = state();
    const auto& d = slot.definition;
    if (data.closed) return Status::Unavailable;
    if (data.entries.size() == kMaxPlayerSlots) return Status::LimitExceeded;
    if (slot.structSize != sizeof(slot) || slot.flags > 1 || slot.priority < -100 || slot.priority > 100 ||
        detail::ValidateDefinition(d) != Status::Ok || !slot.label[0] || !std::memchr(slot.label, 0, sizeof(slot.label)))
        return Status::InvalidArgument;
    if (external) {
        if (!std::strcmp(d.provider, kOwner)) return Status::InvalidArgument;
        const bool noStorage=input && !slot.Accept && !slot.Choose && !slot.DidStore && !slot.Clear;
        if (!noStorage && (!slot.Accept || !slot.Choose || !slot.DidStore || !slot.Clear)) return Status::InvalidArgument;
    }
    SlotVisualSpec visual{sizeof(SlotVisualSpec)};
    std::memcpy(visual.holderModel, slot.holder, sizeof(slot.holder));
    if (detail::ValidateRuntimeVisual(visual) != Status::Ok) return Status::InvalidArgument;
    Handle writer{};
    for (auto& other : data.entries) {
        if (std::strcmp(d.provider, other.slot.definition.provider)) continue;
        if (!std::strcmp(d.key, other.slot.definition.key)) return Status::Conflict;
        writer = other.writer;
    }
    data.entries.reserve(kMaxPlayerSlots);
    const bool first = !writer;
    if (first) {
        const auto status = registry().RegisterClient(d.provider, &writer);
        if (status != Status::Ok) return status;
    }
    SlotRecord committed{};
    const auto result = registry().UpsertDefinition(writer, &d, 0, &committed);
    if (result != Status::Ok) {
        if (first) registry().ReleaseClient(writer);
        return result;
    }
    data.entries.push_back({slot, writer, committed.definitionRevision});
    if (!external) {
        data.entries.back().controls=controls;
        data.readsTrigger|=controls.trigger.enabled();
    }
    if (input) {
        data.entries.back().bindings=*input;
        data.readsTrigger|=bound(input->trigger);
    }
    return Status::Ok;
}
Status BS_CALL registerInput(const PlayerSlot* spec, const PlayerBindings* bindings) noexcept {
    if (!spec || spec->structSize!=sizeof(*spec) || !bindings || bindings->structSize!=sizeof(*bindings) ||
        bindings->reserved || bindings->holdMs>15000 || bindings->doubleTapMs>15000 ||
        (!bound(bindings->grip) && !bound(bindings->trigger)) ||
        (bindings->holdMs && !bindings->grip.hold && !bindings->trigger.hold) ||
        (bindings->doubleTapMs && !bindings->grip.doubleTap && !bindings->trigger.doubleTap))
        return Status::InvalidArgument;
    try {
        auto slot=*spec;
        // The generic definition registry requires a valid mask even for
        // action zones. The player route never puts content into these.
        if (!slot.Choose && !slot.definition.contentMask) slot.definition.contentMask=AllContent;
        return add(slot,true,bindings);
    } catch (...) { return Status::InternalError; }
}
const PlayerInputApi inputApi{sizeof(PlayerInputApi),kPlayerInputApiVersion,registerInput};
Status BS_CALL registerSlot(const PlayerSlot* spec) noexcept {
    try { return spec ? add(*spec, true) : Status::InvalidArgument; }
    catch (...) { return Status::InternalError; }
}
Status BS_CALL registerEquipment(const PlayerEquipment* spec) noexcept {
    if (!spec || spec->structSize != sizeof(*spec) || spec->reserved ||
        !spec->Prepare || !spec->Original || !spec->Update) return Status::InvalidArgument;
    auto& data = state();
    if (data.closed) return Status::Unavailable;
    if (data.adapter.Prepare) return Status::Conflict;
    data.adapter = *spec;
    return Status::Ok;
}
Status BS_CALL copyState(PlayerSlotState* rows, Id capacity, PlayerView* view) noexcept {
    if (!view || view->structSize != sizeof(*view) || view->version != kPlayerApiVersion ||
        view->reserved || (capacity && !rows)) return Status::InvalidArgument;
    auto& data = state();
    std::lock_guard guard(data.publication);
    const auto& snapshot = data.published;
    *view = snapshot.header;
    if (!view->epoch || !view->frame) return Status::Unavailable;
    if (view->count > capacity) return Status::BufferTooSmall;
    if (view->count) std::copy_n(snapshot.rows.begin(), view->count, rows);
    return Status::Ok;
}
const PlayerApi api{sizeof(PlayerApi), kPlayerApiVersion, registerSlot, registerEquipment, copyState};

bool bind(Entry& e, Handle generation) {
    const auto& d = e.slot.definition;
    InstanceSpec spec{sizeof(InstanceSpec), kInstanceActive};
    std::memcpy(spec.equipmentKey, "wearer", 7);
    std::memcpy(spec.slotKey, d.key, sizeof(d.key));
    std::memcpy(spec.definitionKey, d.key, sizeof(d.key));
    std::memcpy(spec.definitionProvider, d.provider, sizeof(d.provider));
    spec.definitionRevision = e.revision;
    spec.binding = static_cast<Id>(InstanceBinding::BodyAnchor);
    InstanceRecord installed{sizeof(InstanceRecord)};
    if (instances().UpsertInstance(e.writer, &spec, generation, 0, &installed) != Status::Ok) return false;
    const auto handle = installed.instanceHandle;
    const auto& rt = detail::GetRuntimeApi();
    if (e.slot.requiredArmor) {
        RuntimeBindingSpec binding{sizeof(RuntimeBindingSpec), static_cast<Id>(RuntimeBindingKind::BodyNode), e.slot.requiredArmor};
        if (rt.SetBinding(e.writer, handle, &binding) != Status::Ok) {
            instances().RemoveInstance(e.writer, handle, generation, installed.instanceRevision);
            return false;
        }
    }
    if (e.slot.holder[0]) {
        SlotVisualSpec visual{sizeof(SlotVisualSpec)};
        std::memcpy(visual.holderModel, e.slot.holder, sizeof(visual.holderModel));
        if (rt.SetVisual(e.writer, handle, &visual) != Status::Ok) backend::log("Could not attach holder");
    }
    e.instance = handle;
    return true;
}
bool edit(const RuntimeView& view, const RuntimeRecord& row, const float* hand, bool clear) {
    const auto& instance = row.configured.instance;
    const auto& d = instance.effective;
    InstanceCustomization spec{sizeof(InstanceCustomization)};
    spec.key.instance = instance.key;
    std::memcpy(spec.key.definitionKey, instance.definitionKey, sizeof(instance.definitionKey));
    std::memcpy(spec.key.definitionProvider, instance.definitionProvider, sizeof(instance.definitionProvider));
    auto& data = state();
    if (clear && !(row.configured.instanceCustomizationMask & CustomizePosition)) return true;
    spec.fieldMask = clear ? row.configured.instanceCustomizationMask & ~CustomizePosition :
                            row.configured.instanceCustomizationMask | CustomizePosition;
    if (!spec.fieldMask)
        return editor().ClearCustomization(data.customizer, &spec.key, view.saveGeneration, view.viewRevision) == Status::Ok;
    if (!clear && !relocate(row, hand, spec.position)) return false;
    if (spec.fieldMask & CustomizeRotation) std::copy_n(d.rotation, 9, spec.rotation);
    if (spec.fieldMask & CustomizeAccessRegion) {
        spec.radius = d.radius;
        std::copy_n(d.regionCenter, 3, spec.regionCenter);
    }
    if (spec.fieldMask & CustomizeEnabled) spec.enabled = d.flags & kEnabled;
    ConfiguredInstanceRecord committed{};
    committed.instance.structSize = sizeof(InstanceRecord);
    return editor().ApplyCustomization(data.customizer, &spec, view.saveGeneration, view.viewRevision, &committed) == Status::Ok;
}
bool equippedCategory(Id bit) { return bit == Weapon || bit == Shield || bit == Torch; }
InputItem inputItem(const StockGrabFrame& frame, Id side, const PlayerEquipment& adapter, bool triggerEdge) {
    const auto& hand=frame.hands[side-1];
    const auto& before=frame.before[side-1];
    if (hand.holding || before.holding) {
        const auto base=(hand.holding ? hand.held : before.held).baseFormId;
        return {0,base,base ? backend::category(base) : 0};
    }
    if (!triggerEdge && (!hand.gripDown || before.gripDown)) return {};
    const auto raw=backend::equipped(side);
    const auto base=raw && adapter.Original ? adapter.Original(adapter.context,raw) : raw;
    return {raw,base,base ? backend::category(base) : 0};
}
// Commands are serialized on the player update. A command can occupy both
// equipment channels, but an unrelated inventory transfer stays independent.
struct FrameUse {
    Intent first{};
    Id busy{};
    bool bothChannels{};
};
void execute(Entry& entry, Intent intent, const RuntimeView& view, const Target& target,
             const StockGrabFrame& frame, FrameUse& used) {
    auto& data = state();
    const auto& s = entry.slot;
    const auto& adapter = data.adapter;
    const auto& hand = frame.hands[intent.side-1];
    const Id other = intent.side==Left ? Right : Left;
    auto& pending = data.pending[intent.side-1];
    const auto& d = target.row->configured.instance.effective;
    auto finish = [&](Result status, messages::Text text, Reason reason=Reason::None) {
        data.record(frame.epoch,frame.frame,intent,status,reason);
        backend::pulse(hand.device, status == Result::Confirmed ? 1500 : 500);
        backend::notice(s.label,text.get(data.russian),intent.object.baseFormId);
    };
    auto reject = [&] { finish(Result::Rejected, messages::unavailable); };
    auto acceptable = [&](Id base) {
        return base && (backend::category(base) & d.contentMask) && (!s.Accept || s.Accept(s.context, base));
    };
    auto assign = [&](Id base) {
        if (s.DidStore) s.DidStore(s.context, base);
        else entry.assigned = base;
        finish(Result::Confirmed, messages::stored);
    };
    const bool custom=intent.input.kind!=PlayerGesture::None;
    auto conflict = [&](Reason reason) {if (!custom) finish(Result::Rejected,messages::conflict,reason);};
    if (!available(target, frame)) return conflict(Reason::StaleEvidence);
    const auto& otherPending = data.pending[other-1];
    if (otherPending.instance==intent.instance || used.first.instance==intent.instance)
        return conflict(Reason::SlotConflict);
    if (intent.object.referenceHandle && (intent.object.referenceHandle==otherPending.object.referenceHandle ||
        intent.object.referenceHandle==used.first.object.referenceHandle)) return conflict(Reason::ObjectConflict);
    if (used.bothChannels) return conflict(Reason::EquipmentConflict);
    const bool second=used.first.instance!=0;
    if (custom) {
        if (hand.holding || backend::equipped(intent.side)!=intent.equipped) return;
        if (intent.route==Command::Inspect && entry.managed()) {
            used.first=intent;
            backend::notice(s.label,(entry.assigned ? messages::assigned : messages::empty).get(data.russian),entry.assigned);
            return;
        }
        auto fn=callback(actions(entry.bindings,intent.input.button),intent.input.kind);
        if (!fn || intent.route!=Command::Handler) return;
        used.first=intent;
        intent.input.generation=view.saveGeneration;
        // Dispatch only. A consumer callback is not a stock transfer receipt.
        try { fn(s.context,&intent.input); }
        catch (...) { backend::log("Player input handler threw"); }
        return;
    }
    used.first=intent;
    if (intent.action == Action::Moving) return finish(Result::Ready, messages::move);
    if (intent.action == Action::Move || intent.action == Action::Clear) {
        const bool clear = intent.action == Action::Clear;
        if (!edit(view, *target.row, hand.position, clear)) return reject();
        if (clear) {
            if (s.Clear) s.Clear(s.context);
            else entry.assigned = 0;
        }
        data.gestures = {};
        return finish(Result::Confirmed, clear ? messages::cleared : messages::moved);
    }
    if (intent.action == Action::StoreWorld) {
        if (!acceptable(intent.object.baseFormId)) return reject();
        if (!backend::take(intent.object, hand.position)) return finish(Result::Unconfirmed, messages::pickup);
        return assign(intent.object.baseFormId);
    }
    const auto current = backend::equipped(intent.side);
    if (intent.action == Action::Stow) {
        if (current!=intent.equipped) return reject();
        if (!current) return finish(Result::Ready, entry.assigned ? messages::assigned : messages::empty);
        const auto base = adapter.Original ? adapter.Original(adapter.context, current) : current;
        if (base!=intent.object.baseFormId) return reject();
        if (!acceptable(base) || !equippedCategory(backend::category(base)) || !backend::copies(base)) return reject();
        if (backend::usesBoth(current)) {
            if (second || (used.busy & other) || frame.hands[other-1].holding) return conflict(Reason::EquipmentConflict);
            used.bothChannels=true;
        }
        if (!backend::stow(intent.side, current)) return finish(Result::Unconfirmed, messages::stillEquipped);
        return assign(base);
    }
    if (intent.action != Action::Draw) return;
    if (intent.route==Command::Equip && current!=intent.equipped) return reject();
    Id base = entry.assigned;
    if (s.Choose) {
        const auto offers = backend::choices(d.contentMask);
        base = offers.empty() ? 0 : s.Choose(s.context, offers.data(), static_cast<Id>(offers.size()));
        if (base && std::none_of(offers.begin(), offers.end(), [base](auto& v) { return v.base == base; }))
            return reject();
    }
    intent.object.baseFormId = base;
    const auto stock=base ? backend::copies(base) : 0u;
    if (!stock) return finish(Result::Rejected, messages::missing,Reason::StockUnavailable);
    if (!acceptable(base)) return reject();
    const auto category = backend::category(base);
    if (equippedCategory(category)) {
        // A drawn weapon remains in the inventory. Count the other hand's
        // native item or mapped proxy before using the last copy.
        const Id opposite=backend::equipped(other);
        const Id original=opposite && adapter.Original ? adapter.Original(adapter.context,opposite) : opposite;
        if (original==base && stock<2) return conflict(Reason::StockUnavailable);
        if (backend::usesBoth(opposite)) return conflict(Reason::EquipmentConflict);
        const auto id = adapter.Prepare ? adapter.Prepare(adapter.context, base, backend::offhand(intent.side)) : base;
        if (!id) return reject();
        if (backend::usesBoth(id)) {
            if (second || opposite || (used.busy & other) || frame.hands[other-1].holding)
                return conflict(Reason::EquipmentConflict);
            used.bothChannels=true;
        }
        return backend::equip(intent.side, id) ? finish(Result::Confirmed, messages::equipped) :
                                               finish(Result::Unconfirmed, messages::equip);
    }
    if (intent.route==Command::Equip || !hand.gripDown || !hand.canGrab || hand.holding || pending.instance)
        return reject();
    intent.object = backend::drop(base, hand.position);
    if (!intent.object.referenceHandle) {
        intent.object.baseFormId = base;
        return finish(Result::Unconfirmed, messages::drop);
    }
    pending = {intent.instance, frame.epoch, frame.frame, target.row->anchorGeneration, target.row->bodyGeneration,
               view.viewRevision, intent.side, hand.device, s.requiredArmor, intent.object};
    data.record(frame.epoch,frame.frame,intent,Result::Waiting);
    pending.operation=data.sequence;
}
// Never remove a second item. Only an explicit not-submitted receipt permits
// another request for the SAME reference.
void advance(Pending& p, std::span<const Target> targets, const RuntimeView& view, const StockGrabFrame& frame, bool reserved) {
    const auto* target = findTarget(targets, p.instance);
    const auto& hand = frame.hands[p.side-1];
    auto end = [&](Result result, Reason reason=Reason::None, Id heldBy=0) {
        state().record(p.epoch, p.epoch==frame.epoch ? frame.frame : 0,
                       {Action::Grab,p.side,p.instance,p.object},result,reason,p.operation,heldBy);
        if (target) backend::notice(target->slot->label, (result == Result::Confirmed ? messages::caught :
            reason == Reason::OtherHand ? messages::other :
            result == Result::ReleasedToWorld ? messages::nearby : messages::grab).get(state().russian),p.object.baseFormId);
        p = {};
    };
    if (!target || !available(*target, frame) || p.epoch != frame.epoch || frame.frame <= p.frame ||
        !frame.eventsComplete || frame.eventCount>kMaxStockGrabEvents ||
        hand.device != p.device || !hand.poseValid || p.revision != view.viewRevision ||
        p.anchor != target->row->anchorGeneration || p.body != target->row->bodyGeneration)
        return end(Result::Unconfirmed,Reason::StaleEvidence);
    const Id other = p.side==Left ? Right : Left;
    const auto& opposite = frame.hands[other-1];
    // A queued grab, a missing object and a grip release are all weaker
    // observations than a HIGGS event plus a matching live reference.
    const auto grabbed = [&](Id side) {return matches(frame,side,StockGrabEventKind::Grabbed,p.object);};
    if (opposite.held==p.object) {
        if (opposite.holding && hand.held!=p.object && grabbed(other))
            return end(Result::Unconfirmed,Reason::OtherHand,other);
        return end(Result::Unconfirmed,Reason::UnverifiedGrip);
    }
    if (hand.holding && hand.held==p.object && grabbed(p.side))
        return end(Result::Confirmed,Reason::None,p.side);
    if (hand.holding || hand.held.referenceHandle || grabbed(other) || grabbed(p.side))
        return end(Result::Unconfirmed,Reason::UnverifiedGrip);
    if (frame.frame-p.frame>15) return end(Result::Unconfirmed,Reason::Timeout);
    if (p.request.frame) {
        StockGrabDispatch receipt{};
        if (grab().base.CopyDispatch(&p.request, &receipt) != Status::Ok ||
            (receipt!=StockGrabDispatch::Submitted && receipt!=StockGrabDispatch::NotSubmitted))
            return end(Result::Unconfirmed,Reason::StaleEvidence);
        p.submitted = receipt == StockGrabDispatch::Submitted;
        p.request = {};
    }
    if (!hand.gripDown || hand.triggerDown) {
        if (!hand.gripDown && !p.submitted && !opposite.holding && !opposite.held.referenceHandle &&
            backend::ready(p.object,hand.position)) return end(Result::ReleasedToWorld);
        return end(Result::Unconfirmed,Reason::Interrupted);
    }
    if (!p.submitted && reserved) return end(Result::Unconfirmed,Reason::Busy);
    if (!p.submitted && hand.canGrab && backend::ready(p.object, hand.position)) {
        StockGrabRequest request{sizeof(StockGrabRequest), p.side, p.object, 0, frame.epoch, frame.frame};
        if (grab().RequestConfiguredGrab(&request, p.armor) == Status::Ok) p.request = request;
    }
}
void updatePreviews(std::span<const Target> targets, bool changed, Clock::time_point now) {
    auto& data = state();
    if (!changed && now < data.refresh) return;
    data.refresh = now + std::chrono::milliseconds(250);
    std::array<backend::Preview,kMaxPlayerSlots> items{};
    std::size_t n{};
    for (auto& entry : data.entries) {
        if (!entry.assigned || !entry.managed()) continue;
        if (std::none_of(items.begin(), items.begin()+n, [&](auto& p) { return p.form == entry.assigned; }))
            items[n++].form = entry.assigned;
    }
    if (n) {
        backend::stock(std::span(items.data(), n));
        for (auto hand : {Left, Right}) {
            auto equipped = backend::equipped(hand);
            if (equipped && data.adapter.Original) equipped = data.adapter.Original(data.adapter.context, equipped);
            for (auto& item : items) if (item.form == equipped && item.count) --item.count;
        }
    }
    for (const auto& entry : data.entries) {
        if (!entry.managed()) continue;
        auto* t = findTarget(targets, entry.instance);
        if (!t) continue;
        const auto& row = *t->row;
        ContentObservation obs{sizeof(ContentObservation),0,row.epoch,data.generation,entry.instance,row.contentVersion};
        SlotVisualSpec visual{sizeof(SlotVisualSpec)};
        for (std::size_t i=0; i<n; ++i) if (items[i].form == entry.assigned && items[i].count) {
            --items[i].count;
            obs.quantity = 1;
            obs.contentIdentity = entry.assigned;
            std::memcpy(visual.previewModel, items[i].model, sizeof(visual.previewModel));
            if (detail::ValidateRuntimeVisual(visual) != Status::Ok)
                std::memset(visual.previewModel,0,sizeof(visual.previewModel));
            break;
        }
        if (obs.contentIdentity != row.contentIdentity || obs.quantity != row.quantity ||
            std::strcmp(visual.previewModel, row.visual.previewModel) || row.visual.contentVersion != row.contentVersion)
            detail::PublishPlayerPreview(entry.writer, obs, visual);
    }
}
void run(Clock::time_point time) {
    auto& data = state();
    if (!data.started) return;
    const auto generation = detail::CurrentSaveGeneration();
    if (!generation) return data.invalidate();
    if (data.generation != generation) {
        data.invalidate();
        data.closed = true;
        data.generation = generation;
        data.latest = {};
        data.last = {};
        backend::log("Binding " + std::to_string(data.entries.size()) + " player slots in save " + std::to_string(generation));
        for (auto& entry : data.entries) {
            entry.instance = 0;
            if (!bind(entry, generation)) backend::log(std::string("Unable to bind ") + entry.slot.definition.key);
        }
        return;
    }
    StockGrabFrame frame{sizeof(StockGrabFrame), kStockGrabApiVersion};
    RuntimeView view{sizeof(RuntimeView), kRuntimeApiVersion};
    const auto reason = grab().CopyConfiguredFrame(&frame) != Status::Ok ? 1 : !backend::active() ? 2 :
        detail::GetRuntimeApi().CopyRuntime(data.reader, data.records.data(), kMaxInstances, &view) != Status::Ok ? 3 :
        frame.epoch != view.epoch || frame.frame != view.frame || view.saveGeneration != generation ? 4 : 0;
    static int previous = -1, remaining = 24;
    if (reason != previous && remaining) {
        --remaining;
        previous = reason;
        const char* messages[] = {"Playable frame", "Waiting for HIGGS", "Gameplay blocked", "Runtime unavailable", "Frame mismatch"};
        backend::log(messages[reason]);
    }
    if (reason) return data.invalidate();
    if (data.leftHanded != backend::offhand(Right)) {
        data.cancel();
        data.leftHanded = backend::offhand(Right);
    }
    if (data.adapter.Update) data.adapter.Update(data.adapter.context, generation);
    std::array<Target, kMaxPlayerSlots> storage;
    std::size_t count{};
    for (auto& entry : data.entries) {
        if (!entry.instance) continue;
        for (Id j = 0; j < view.count; ++j) {
            auto& row = data.records[j];
            if (row.configured.instance.instanceHandle != entry.instance) continue;
            storage[count++] = {&entry.slot, &row, entry.bindings.structSize ? &entry.bindings : nullptr, &entry.controls};
            break;
        }
    }
    std::span<const Target> targets(storage.data(), count);
    // HIGGS EnableTrigger affects grab eligibility only. Opted-in trigger
    // bindings use the physical bit from this exact same published frame.
    StockGrabFrame physical{sizeof(StockGrabFrame), kStockGrabApiVersion};
    const bool raw=data.readsTrigger && grab().base.base.CopyFrame(&physical)==Status::Ok &&
                   physical.eventsComplete && physical.epoch==frame.epoch && physical.frame==frame.frame;
    const auto external = backend::reservedHands();
    bool reserved[2] = {backend::nativeAction(Left) || (external & Left),
                        backend::nativeAction(Right) || (external & Right)};
    for (auto& pending : data.pending) if (pending.instance) {
        const bool taken = reserved[pending.side-1];
        reserved[pending.side-1] = true;
        advance(pending,targets,view,frame,taken);
    }
    const auto now = std::chrono::duration<double>(time.time_since_epoch()).count();
    const auto gripTime = std::chrono::duration_cast<std::chrono::milliseconds>(time.time_since_epoch()).count();
    std::array<Intent,2> actions{};
    for (Id side : {Left, Right}) {
        auto& gesture = data.gestures[side-1];
        auto prior = gesture.near();
        const auto& control=raw ? physical : frame;
        const auto& trigger=control.hands[side-1];
        const auto& oldTrigger=control.before[side-1];
        const bool down=raw && trigger.triggerDown && !oldTrigger.triggerDown;
        const auto item=reserved[side-1] ? InputItem{} : inputItem(frame,side,data.adapter,down);
        const auto intent=gesture.sample(frame,side,targets,now,view.viewRevision,reserved[side-1],
                                         item,raw ? &physical : nullptr);
        const auto& h = frame.hands[side-1];
        const auto& old = frame.before[side-1];
        const bool idle=h.poseValid && !h.holding && !old.holding && !old.gripDown;
        nativeGrip[side-1].update(gripTime,h.poseValid ? h.device : 0,idle && gesture.gripNearby(),h.gripDown,
                                  h.gripDown && !old.gripDown,gesture.started(PlayerButton::Grip));
        if (data.readsTrigger) nativeTrigger[side-1].update(gripTime,raw && h.poseValid ? h.device : 0,
            idle && !oldTrigger.triggerDown && !h.gripDown && gesture.triggerNearby(),
            trigger.triggerDown,down,gesture.started(PlayerButton::Trigger));
        auto edge=gesture.edge();
        if (edge.instance) {
            const auto* owner=findTarget(targets,edge.instance);
            if (!owner || !available(*owner,frame) || (backend::reservedHands() & side) || backend::nativeAction(side)) {
                gesture.reset();
                continue;
            }
            edge.generation=generation;
            try { owner->bindings->observe(owner->slot->context,&edge); }
            catch (...) { gesture.reset(); backend::log("Player input observer threw"); continue; }
        }
        if (gesture.near() && gesture.near() != prior) {
            auto* near = findTarget(targets, gesture.near());
            if (near && !near->slot->flags) backend::pulse(frame.hands[side-1].device, 700);
        }
        actions[side-1]=intent;
    }
    // Resolve exact physical drops before taps. A layout edit changes the
    // shared view revision, so run it last and reject a second concurrent edit.
    auto order=[](Action a) {
        return a==Action::StoreWorld ? 0 : (a==Action::Move || a==Action::Clear) ? 2 : 1;
    };
    if (order(actions[1].action)<order(actions[0].action)) std::swap(actions[0],actions[1]);
    FrameUse used{};
    used.busy=(reserved[0] ? Id(Left) : 0u) | (reserved[1] ? Id(Right) : 0u);
    for (const auto& action : actions) {
        if (!action.instance) continue;
        used.busy |= backend::reservedHands();
        if ((used.busy & action.side) || backend::nativeAction(action.side)) {
            if (!action.input.instance) data.record(frame.epoch,frame.frame,action,Result::Rejected,Reason::Busy);
            continue;
        }
        if (order(used.first.action)==2) {
            if (!action.input.instance) data.record(frame.epoch,frame.frame,action,Result::Rejected,Reason::SlotConflict);
            continue;
        }
        if (const auto* chosen = findTarget(targets, action.instance)) {
            for (auto& entry : data.entries) if (entry.instance == action.instance) {
                execute(entry,action,view,*chosen,frame,used);
                break;
            }
        }
    }
    updatePreviews(targets,used.first.instance!=0,time);
    std::lock_guard guard(data.publication);
    auto& out = data.published;
    out.header = {sizeof(PlayerView), kPlayerApiVersion, static_cast<Id>(data.entries.size()), 0,
                  generation, frame.epoch, frame.frame, data.latest};
    out.receipts = {sizeof(PlayerReceipts), kPlayerReceiptsVersion, generation, frame.epoch, frame.frame,
                    {data.last[0],data.last[1]}};
    unsigned i{};
    for (const auto& entry : data.entries) {
        auto& dest = out.rows[i++];
        dest = {};
        std::memcpy(dest.provider, entry.slot.definition.provider, sizeof(dest.provider));
        std::memcpy(dest.key, entry.slot.definition.key, sizeof(dest.key));
        dest.instance = entry.instance;
        dest.assignment = entry.assigned;
        if (const auto* target = findTarget(targets, entry.instance)) {
            dest.available = 1;
            dest.insideHands = target->row->insideHands;
            dest.radius = target->row->radius;
            dest.presentation = static_cast<PresentationState>(target->row->presentationState);
            std::copy_n(target->row->regionCenter, 3, dest.center);
        }
    }
}
std::string readConfig(std::ifstream& stream) {
    std::string bytes(kConfigBytes+1, '\0');
    stream.read(bytes.data(), static_cast<std::streamsize>(bytes.size()));
    if (stream.bad()) throw std::runtime_error("Cannot read player settings");
    bytes.resize(static_cast<std::size_t>(stream.gcount()));
    return bytes;
}
ControlSettings controlsFromDisk() {
    std::ifstream source("Data/SKSE/Plugins/BodySlots/player-controls.json", std::ios::binary);
    if (source) {
        try { return ParseControls(readConfig(source)); }
        catch (const std::exception& e) {
            backend::log(std::string("Ignoring invalid player-controls.json, using stock controls: ")+e.what());
        }
    }
    return {};
}
} // namespace
void start() noexcept {
    try {
        auto& data = state();
        if (data.started) return;
        if (!backend::connect()) { backend::log("VRIK 001 build >= 80700 unavailable"); return; }
        if (registry().RegisterObserver(&data.reader) != Status::Ok ||
            BodySlots_QueryConfigurationInterface(1, sizeof(ConfigurationApi))->RegisterCustomizer("vrif.player.editor", &data.customizer) != Status::Ok) {
            backend::log("Player service registration failed");
            return;
        }
        data.started = true;
        std::ifstream stream("Data/SKSE/Plugins/BodySlots/player-slots.json", std::ios::binary);
        if (!stream) { backend::log("No player-slots.json, only external slots enabled"); return; }
        const auto controls=controlsFromDisk();
        data.russian=controls.language==Language::Russian || (controls.language==Language::Game && backend::russianGame());
        backend::log(data.russian ? "Player messages RU" : "Player messages EN");
        for (auto& slot : ParseSettings(readConfig(stream)).slots) {
            messages::localize(slot,data.russian);
            if (add(slot, false, nullptr, controls.forSlot(slot.definition.key)) != Status::Ok)
                backend::log(std::string("Could not register ") + slot.definition.key);
        }
        backend::log("Player service ready");
    } catch (const std::exception& e) { backend::log(e.what()); }
    catch (...) { backend::log("Player configuration failed"); }
}
void reset() noexcept {
    auto& data = state();
    data.invalidate();
    data.generation = 0;
    data.latest = {};
    data.last = {};
    for (auto& e : data.entries) { e.assigned = 0; e.instance = 0; }
}
std::vector<SavedBinding> save() {
    std::vector<SavedBinding> out;
    for (const auto& e : state().entries) if (e.assigned && e.managed()) {
        SavedBinding row{};
        std::memcpy(row.key, e.slot.definition.key, sizeof(row.key));
        row.base = e.assigned;
        out.push_back(row);
    }
    return out;
}
void restore(const std::vector<SavedBinding>& bindings) noexcept {
    for (const auto& row : bindings) for (auto& e : state().entries)
        if (e.managed() && std::memcmp(row.key, e.slot.definition.key, sizeof(row.key)) == 0) e.assigned = row.base;
}
void tick(std::chrono::steady_clock::time_point now) noexcept {
    try { run(now); } catch (...) { state().invalidate(); }
}
} // namespace body_slots::player
extern "C" __declspec(dllexport) const body_slots::PlayerInputApi* BS_CALL
BodySlots_QueryPlayerInputInterface(std::uint32_t version, std::uint32_t size) noexcept {
    return version==body_slots::kPlayerInputApiVersion && size==sizeof(body_slots::PlayerInputApi) ?
        &body_slots::player::inputApi : nullptr;
}
extern "C" __declspec(dllexport) const body_slots::PlayerApi* BS_CALL
BodySlots_QueryPlayerInterface(std::uint32_t version, std::uint32_t size) noexcept {
    return version == body_slots::kPlayerApiVersion && size == sizeof(body_slots::PlayerApi) ?
        &body_slots::player::api : nullptr;
}
extern "C" __declspec(dllexport) body_slots::Status BS_CALL
BodySlots_CopyPlayerReceipts(body_slots::PlayerReceipts* out) noexcept {
    using namespace body_slots;
    if (!out || out->structSize!=sizeof(*out) || out->version!=kPlayerReceiptsVersion)
        return Status::InvalidArgument;
    auto& data=player::state();
    std::lock_guard guard(data.publication);
    *out=data.published.receipts;
    return out->epoch && out->frame ? Status::Ok : Status::Unavailable;
}
