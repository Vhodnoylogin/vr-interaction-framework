#pragma once
// Header-only client for SKSE plugins. No import library or load order dependency.
#include "body_slots_player_api.h"
#include <Windows.h>

namespace body_slots {
inline const PlayerApi* FindPlayerService() noexcept {
    auto module = GetModuleHandleW(L"BodySlots.dll");
    if (!module) return nullptr;
    auto query = reinterpret_cast<QueryPlayerInterface>(GetProcAddress(module, "BodySlots_QueryPlayerInterface"));
    auto* api = query ? query(kPlayerApiVersion, sizeof(PlayerApi)) : nullptr;
    return IsCompletePlayerApi(api) ? api : nullptr;
}
inline CopyPlayerReceipts FindPlayerReceipts() noexcept {
    auto module = GetModuleHandleW(L"BodySlots.dll");
    return module ? reinterpret_cast<CopyPlayerReceipts>(GetProcAddress(module, "BodySlots_CopyPlayerReceipts")) : nullptr;
}
} // namespace body_slots
