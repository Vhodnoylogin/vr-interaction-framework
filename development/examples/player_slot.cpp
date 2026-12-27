// Minimal consumer of the published Player Slots ABI, x64 C++20.
// Call RegisterFoodSlot at SKSE DataLoaded. Keep the DLL and the context alive.
// The host owns the inventory. The consumer only remembers an accepted base.
#include "body_slots_client.h"
#include <cstring>

namespace food_slot_example {
struct Selection {
    std::uint32_t base{};
};

// Persistent for this process. The consuming mod should reset it at revert
// and resolve its own saved ID through SKSE before assigning it on load.
static Selection selected;

body_slots::Status RegisterFoodSlot() {
    using namespace body_slots;
    const auto* service = FindPlayerService();
    if (!service) return Status::Unavailable;

    PlayerSlot slot{};
    slot.structSize = sizeof(slot);
    std::memcpy(slot.label, "Rations", sizeof("Rations"));
    auto& d = slot.definition;
    d.structSize = sizeof(d);
    d.flags = kEnabled;
    std::memcpy(d.provider, "example.rations", sizeof("example.rations"));
    std::memcpy(d.key, "left", sizeof("left"));
    std::memcpy(d.kind, "pouch", sizeof("pouch"));
    std::memcpy(d.referenceRig, "skyrimvr-humanoid-v1", sizeof("skyrimvr-humanoid-v1"));
    std::memcpy(d.anchor, "NPC Pelvis [Pelv]", sizeof("NPC Pelvis [Pelv]"));
    d.position[0] = -19;
    d.position[1] = -2;
    const auto rotation = PlayerRotationXYZ(0, 0, 15);
    std::memcpy(d.rotation, rotation.data(), sizeof(d.rotation));
    d.radius = 7;
    d.handMask = Both;
    d.contentMask = Food;

    slot.context = &selected;
    slot.Accept = [](void*, std::uint32_t id) noexcept { return id != 0; };
    slot.Choose = [](void* context, const PlayerStock* stock, std::uint32_t length) noexcept {
        const auto selectedBase = static_cast<Selection*>(context)->base;
        for (std::uint32_t i = 0; i < length; ++i)
            if (stock[i].base == selectedBase) return selectedBase;
        return 0u;
    };
    slot.DidStore = [](void* context, std::uint32_t id) noexcept { static_cast<Selection*>(context)->base = id; };
    slot.Clear = [](void* context) noexcept { static_cast<Selection*>(context)->base = 0; };
    return service->RegisterSlot(&slot);
}
} // namespace food_slot_example
