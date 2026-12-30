// x64 C++20. Call RegisterSignals during SKSE DataLoaded. The service copies
// the records. Both the context and the code must stay alive until shutdown.
#include "body_slots_input_client.h"
#include <atomic>
#include <cstring>

namespace signal_example {
using namespace body_slots;
struct Signals {
    std::atomic_uint observedPresses{}, selected{}, confirmed{}, cancelled{};
};
static Signals signals;

Status RegisterSignals() {
    const auto* service=FindPlayerInput();
    if (!service) return Status::Unavailable;
    PlayerSlot slot{};
    slot.structSize=sizeof(slot);
    slot.context=&signals;
    std::memcpy(slot.label,"Signals",sizeof("Signals"));
    auto& d=slot.definition;
    d.structSize=sizeof(d);
    d.flags=kEnabled;
    std::memcpy(d.provider,"example.signals",sizeof("example.signals"));
    std::memcpy(d.key,"shoulder",sizeof("shoulder"));
    std::memcpy(d.kind,"command",sizeof("command"));
    std::memcpy(d.referenceRig,"skyrimvr-humanoid-v1",sizeof("skyrimvr-humanoid-v1"));
    std::memcpy(d.anchor,"NPC Spine2 [Spn2]",sizeof("NPC Spine2 [Spn2]"));
    d.position[0]=-18; d.position[1]=5; d.position[2]=14;
    d.rotation[0]=d.rotation[4]=d.rotation[8]=1;
    d.radius=6;
    d.handMask=Both;

    // No inventory hooks. A single tap selects the next signal, two quick
    // taps confirm it. The trigger hold cancels. Consume the counters on a
    // later safe update. The observer never performs any of these actions.
    PlayerBindings b{};
    b.structSize=sizeof(b);
    b.holdMs=700;
    b.doubleTapMs=300;
    b.observe=[](void* ctx,const PlayerInputEvent* e) noexcept {
        if (e->kind==PlayerGesture::Press) ++static_cast<Signals*>(ctx)->observedPresses;
    };
    b.grip.tap=[](void* ctx,const PlayerInputEvent*) noexcept { ++static_cast<Signals*>(ctx)->selected; };
    b.grip.doubleTap=[](void* ctx,const PlayerInputEvent*) noexcept { ++static_cast<Signals*>(ctx)->confirmed; };
    b.trigger.hold=[](void* ctx,const PlayerInputEvent*) noexcept { ++static_cast<Signals*>(ctx)->cancelled; };
    return service->RegisterSlot(&slot,&b);
}
} // namespace signal_example
