// Private SDK consumer for a disposable test profile only. Its only effect
// is registration of its own action-only zone at DataLoaded. No inventory,
// hotkey, input driver, save, or scene modification. Read() only observes.
#include "AutotestPlugin.h"
#include "../../../../../include/body_slots_input_client.h"
#include <array>
#include <atomic>
#include <cstring>

namespace {
using namespace autotest::plugin;
using namespace body_slots;
using G=PlayerGesture;
using B=PlayerButton;
using Id=std::uint32_t;

struct Record {
    PlayerInputEvent event;
    bool action;
};
struct Trace {
    std::array<Record,64> rows{};
    std::atomic<Id> count{};
    std::atomic<bool> overflow{}, invalid{};
    std::atomic<Status> registered{Status::Unavailable};
};
Trace trace;

// VRIF serializes callbacks. Records are append-only for the entire process.
// A reader sees a committed prefix and filters it by generation and epoch.
void capture(void* ctx, const PlayerInputEvent* e, bool action, bool correct) noexcept {
    if (ctx!=&trace || !e || e->structSize!=sizeof(*e) || !correct) {
        trace.invalid.store(true);
        return;
    }
    const auto n=trace.count.load(std::memory_order_relaxed);
    if (n>=trace.rows.size()) { trace.overflow.store(true); return; }
    trace.rows[n]={*e,action};
    trace.count.store(n+1,std::memory_order_release);
}
template<B button,G kind>
void BS_CALL handle(void* ctx,const PlayerInputEvent* e) noexcept {
    capture(ctx,e,true,e && e->button==button && e->kind==kind);
}
template<B button>
constexpr PlayerButtonActions table() noexcept {
    return {handle<button,G::Tap>,handle<button,G::Hold>,handle<button,G::DoubleTap>,handle<button,G::Pull>};
}
Status install() {
    auto* input=FindPlayerInput();
    if (!input) return Status::Unavailable;
    PlayerSlot slot{sizeof(PlayerSlot)};
    slot.context=&trace;
    std::memcpy(slot.label,"Input test",sizeof("Input test"));
    auto& d=slot.definition;
    d.structSize=sizeof(d);
    d.flags=kEnabled;
    std::memcpy(d.provider,"vrif.test.input",sizeof("vrif.test.input"));
    std::memcpy(d.key,"signals",sizeof("signals"));
    std::memcpy(d.kind,"test",sizeof("test"));
    std::memcpy(d.referenceRig,"skyrimvr-humanoid-v1",sizeof("skyrimvr-humanoid-v1"));
    std::memcpy(d.anchor,"NPC Pelvis [Pelv]",sizeof("NPC Pelvis [Pelv]"));
    d.rotation[0]=d.rotation[4]=d.rotation[8]=1.f;
    d.position[0]=13; d.position[1]=14;
    d.radius=8; d.handMask=Both;
    slot.priority=30; // Deliberately overlaps the right belt.
    PlayerBindings b{sizeof(PlayerBindings)};
    b.grip=table<B::Grip>();
    b.trigger=table<B::Trigger>();
    b.observe=[](void* ctx,const PlayerInputEvent* e) noexcept {
        capture(ctx,e,false,e && (e->kind==G::Press || e->kind==G::Release));
    };
    return input->RegisterSlot(&slot,&b);
}
struct Consumer {
    static void OnMessage(const Message& message) {
        if (message.type==SKSE::MessagingInterface::kDataLoaded) trace.registered.store(install());
    }
    static const char* Read(Json& out, const ActorView&) {
        const auto* api=FindPlayerService();
        std::array<PlayerSlotState,kMaxPlayerSlots> rows{};
        PlayerView view{sizeof(view),kPlayerApiVersion};
        const auto ok=api && api->CopyState(rows.data(),kMaxPlayerSlots,&view)==Status::Ok;
        PlayerSlotState zone{};
        if (ok && view.count<=rows.size()) for (unsigned i=0;i<view.count;++i) {
            const auto& r=rows[i];
            if (!std::strcmp(r.provider,"vrif.test.input") && !std::strcmp(r.key,"signals")) zone=r;
        }
        auto& events=out["events"]=Json::array();
        Id count=0,actions=0,last=0;
        const auto n=trace.count.load(std::memory_order_acquire);
        for (Id i=0; i<n; ++i) {
            const auto& r=trace.rows[i];
            const auto& e=r.event;
            if (!ok || e.epoch!=view.epoch || e.generation!=view.generation || e.frame>view.frame) continue;
            events.push_back({{"button",Id(e.button)},{"kind",Id(e.kind)},{"action",r.action},
                {"generation",e.generation},{"epoch",e.epoch},{"frame",e.frame},{"first",e.firstFrame},
                {"instance",e.instance},{"side",e.physicalHand},{"presses",e.pressCount},
                {"ms",e.durationMs},{"inside",e.inside},{"device",e.device},{"equipped",e.equipped},
                {"point",{e.position[0],e.position[1],e.position[2]}},
                {"center",{e.center[0],e.center[1],e.center[2]}},{"radius",e.radius}});
            if (r.action) { ++actions; last=Id(e.kind); }
            ++count;
        }
        out["registration"]=Id(trace.registered.load());
        out["current"]=bool(ok && zone.instance && zone.available && !zone.assignment && !trace.invalid.load());
        out["overflow"]=trace.overflow.load();
        out["slot"]=zone.instance;
        out["inside"]=zone.insideHands;
        out["count"]=count;
        out["actions"]=actions;
        out["last"]=last;
        out["generation"]=view.generation;
        out["epoch"]=view.epoch;
        out["frame"]=view.frame;
        out["stockSequence"]=view.latest.sequence;
        return nullptr;
    }
};
}
AUTOTEST_PLUGIN(Consumer)
