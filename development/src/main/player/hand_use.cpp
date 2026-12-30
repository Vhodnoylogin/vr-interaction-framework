// The stock callbacks own these interfaces. Never claim or release a hand
// merely because it is inside a slot.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>
#include "higgsinterface001.h"
#include "backend.h"
#if defined(BODY_SLOTS_PCVR)
#include "PcvrInterface.h"
#include <atomic>
#include <cstring>
#endif

namespace body_slots::player::backend {
namespace {
HiggsPluginAPI::IHiggsInterface001* hands{};
#if defined(BODY_SLOTS_PCVR)
std::atomic<PcvrAPI::IPcvrInterface002*> pcvr{};

void offer(SKSE::MessagingInterface::Message* message) {
    if (!message || message->type!=PcvrAPI::kMessage_Interface || !message->sender ||
        std::strcmp(message->sender,"PhysicalCollisionVR")) return;
    // PCVR broadcasts twice at startup. The published helper validates
    // the envelope and asks for 002 first, falling back to 001.
    if (PcvrAPI::AcceptInterfaceOffer(message) && PcvrAPI::g_pcvr2)
        pcvr.store(PcvrAPI::g_pcvr2);
}
#endif
}

void listenForClaims() {
#if defined(BODY_SLOTS_PCVR)
    auto* bus=SKSE::GetMessagingInterface();
    if (!bus || !bus->RegisterListener(nullptr,offer)) log("PCVR claim listener unavailable");
#endif
}

void bindHands(HiggsPluginAPI::IHiggsInterface001& provider) {
    hands=&provider; // Bound once before installing the first frame callback.
}

Id reservedHands() {
    if (!hands || hands->IsTwoHanding()) return Both;
#if defined(BODY_SLOTS_PCVR)
    if (auto* api=pcvr.load()) {
        const auto mask=(api->IsHandClaimed(true) ? Id(Left) : 0u) |
                        (api->IsHandClaimed(false) ? Id(Right) : 0u);
        // The API offers no physical-hand mapping in left-handed mode.
        // An outstanding claim could refer to either side.
        return mask && offhand(Right) ? Id(Both) : mask;
    }
#endif
    return 0;
}
} // namespace body_slots::player::backend
