#pragma once
#include "body_slots_player_input_api.h"
#include "body_slots_client.h"

namespace body_slots {
inline const PlayerInputApi* FindPlayerInput() noexcept {
    auto module = GetModuleHandleW(L"BodySlots.dll");
    if (!module) return nullptr;
    auto query = reinterpret_cast<QueryPlayerInputInterface>(GetProcAddress(module, "BodySlots_QueryPlayerInputInterface"));
    const auto* api = query ? query(kPlayerInputApiVersion, sizeof(PlayerInputApi)) : nullptr;
    return api && api->version == kPlayerInputApiVersion && api->structSize == sizeof(*api) && api->RegisterSlot ?
        api : nullptr;
}
} // namespace body_slots
