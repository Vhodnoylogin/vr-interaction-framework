#pragma once
#include "body_slots_api.h"
#include <array>
#include <cmath>
#include <numbers>

// Player-facing slots, v1. Discover with GetProcAddress on BodySlots.dll.
// Register from SKSE DataLoaded on the game thread. Records are copied.
// Callback code and context must live until process exit. No exceptions,
// reentry, engine pointers, inventory mutations or input hooks in slot callbacks.
namespace body_slots {
constexpr std::uint32_t kPlayerApiVersion = 1;
constexpr std::uint32_t kMaxPlayerSlots = 64;
// Pure C++ convenience function. The exported ABI uses only the resulting
// nine floats. Angles match MorphBench and the player settings in degrees.
inline std::array<float,9> PlayerRotationXYZ(float xDegrees, float yDegrees, float zDegrees) noexcept {
    constexpr double scale = std::numbers::pi / 180;
    const auto x = scale*xDegrees, y = scale*yDegrees, z = scale*zDegrees;
    const auto cx = std::cos(x), cy = std::cos(y), cz = std::cos(z);
    const auto sx = std::sin(x), sy = std::sin(y), sz = std::sin(z);
    return {float(cz*cy), float(cz*sy*sx-sz*cx), float(cz*sy*cx+sz*sx),
            float(sz*cy), float(sz*sy*sx+cz*cx), float(sz*sy*cx-cz*sx),
            float(-sy), float(cy*sx), float(cy*cx)};
}
enum class PlayerAction : std::uint32_t {
    None, Enter, StoreWorld, Stow, Draw, Moving, Move, Clear, Grab, Cancel
};
enum class PlayerOutcome : std::uint32_t {
    None, Ready, Confirmed, Rejected, Waiting, ReleasedToWorld, Unconfirmed
};
// Copied eligible stock, grouped by runtime base FormID. Valid during
// Choose only. Equipment is checked again by the optional hand adapter.
struct PlayerStock {
    std::uint32_t base, category, count;
};
struct PlayerSlot {
    std::uint32_t structSize, requiredArmor; // 0 for permanently available
    Definition definition; // stable provider + key, independent of load order
    char label[96];        // UTF-8
    char holder[192];      // optional mesh relative to Meshes
    std::int32_t priority; // -100..100, then nearest center, then provider/key
    std::uint32_t flags;   // bit 0 disables entry haptics
    void* context;
    // Item identity is a runtime base FormID. Choose returns 0 for no stock.
    // DidStore receives only confirmed pickups or confirmed equipment stows.
    bool (BS_CALL *Accept)(void*, std::uint32_t base);
    std::uint32_t (BS_CALL *Choose)(void*, const PlayerStock* stock, std::uint32_t length);
    void (BS_CALL *DidStore)(void*, std::uint32_t base);
    void (BS_CALL *Clear)(void*);
};
// The optional equipment adapter never owns slot definitions. It can map
// equipment only to plugin-owned proxies. Return 0 to reject, original to
// delegate. Offhand is the logical game slot after the handedness conversion.
struct PlayerEquipment {
    std::uint32_t structSize, reserved;
    void* context;
    std::uint32_t (BS_CALL *Prepare)(void*, std::uint32_t base, bool offhand);
    std::uint32_t (BS_CALL *Original)(void*, std::uint32_t equipped);
    void (BS_CALL *Update)(void*, std::uint64_t generation);
};
struct PlayerSlotState {
    char provider[64], key[64];
    std::uint64_t instance;
    std::uint32_t available, insideHands, assignment; // external stock is private, returns 0
    float center[3], radius;
    PresentationState presentation; // last scene update, independent of assignment
};
struct PlayerEvent {
    std::uint64_t sequence, generation, epoch, frame, instance;
    std::uint32_t physicalHand, base, reference;
    PlayerAction action;
    PlayerOutcome outcome;
    std::uint32_t reserved;
};
struct PlayerView {
    std::uint32_t structSize, version, count, reserved;
    std::uint64_t generation, epoch, frame;
    PlayerEvent latest;
};
// Optional BodySlots_CopyPlayerReceipts export. PlayerApi v1 stays unchanged.
// One latest result for each physical hand, not a queue. An operation begins
// at event.sequence == operation. Waiting and its terminal result share it.
constexpr std::uint32_t kPlayerReceiptsVersion = 1;
enum class PlayerReason : std::uint32_t {
    None, Interrupted, StaleEvidence, OtherHand, UnverifiedGrip, Timeout,
    Busy, SlotConflict, ObjectConflict, EquipmentConflict, StockUnavailable
};
struct PlayerReceipt {
    PlayerEvent event;
    std::uint64_t operation;
    std::uint32_t referenceHandle, heldBy; // exact grab event + matching held object, or 0
    PlayerReason reason;
    std::uint32_t reserved;
};
struct PlayerReceipts {
    std::uint32_t structSize, version;
    std::uint64_t generation, epoch, frame;
    PlayerReceipt hands[2]; // left, right. Event frame 0 = cancelled without a valid frame.
};
using CopyPlayerReceipts = Status (BS_CALL *)(PlayerReceipts*);
static_assert(sizeof(PlayerReceipt)==88 && sizeof(PlayerReceipts)==208 && std::is_trivially_copyable_v<PlayerReceipts>);
struct PlayerApi {
    std::uint32_t structSize, version;
    Status (BS_CALL *RegisterSlot)(const PlayerSlot*);
    Status (BS_CALL *RegisterEquipment)(const PlayerEquipment*);
    // Thread-safe, all or none. Header is also returned on BufferTooSmall.
    // One last event for polling. No event replay or guarantee of continuity.
    Status (BS_CALL *CopyState)(PlayerSlotState*, std::uint32_t capacity, PlayerView*);
};
static_assert(sizeof(PlayerStock) == 12 && std::is_trivially_copyable_v<PlayerStock>);
static_assert(sizeof(PlayerApi) == 32 && sizeof(PlayerEquipment) == 40);
static_assert(sizeof(PlayerEvent) == 64 && sizeof(PlayerView) == 104);
static_assert(sizeof(PlayerSlotState) == 168 && sizeof(PlayerSlot) == 752 && std::is_trivially_copyable_v<PlayerSlot>);
using QueryPlayerInterface = const PlayerApi* (BS_CALL *)(std::uint32_t, std::uint32_t);

// All three callbacks are mandatory in v1. This checks the table only.
// A valid service may still have no current game frame.
inline bool IsCompletePlayerApi(const PlayerApi* api) noexcept {
    return api && api->structSize == sizeof(PlayerApi) && api->version == kPlayerApiVersion &&
        api->RegisterSlot && api->RegisterEquipment && api->CopyState;
}
} // namespace body_slots
// BodySlots_QueryPlayerInterface(1, sizeof(body_slots::PlayerApi))
