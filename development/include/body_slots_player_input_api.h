#pragma once
#include "body_slots_player_api.h"

// Optional extension for owner-defined input on Player Slots. No changes to
// PlayerApi v1. Register a slot ONCE, through one of the two interfaces.
namespace body_slots {
constexpr std::uint32_t kPlayerInputApiVersion = 1;
enum class PlayerButton : std::uint32_t { Grip = 1, Trigger = 2 };
enum class PlayerGesture : std::uint32_t {
    None, Press, Release, Tap, Hold, DoubleTap, Pull
};

// The tuple generation, epoch, physicalHand, button, instance and firstFrame
// identifies a gesture, even if its tap has to wait for a second press.
// frame is the actual sample delivered. durationMs excludes waiting for a
// double tap. Positions are copied world coordinates in Skyrim units.
struct PlayerInputEvent {
    std::uint32_t structSize, physicalHand;
    PlayerButton button;
    PlayerGesture kind;
    std::uint64_t generation, epoch, frame, instance, firstFrame;
    std::uint32_t device, pressCount, durationMs, equipped;
    float position[3], center[3], radius;
    std::uint32_t inside;
};
using PlayerInputCallback = void (BS_CALL *)(void* slotContext, const PlayerInputEvent*);
struct PlayerButtonActions {
    PlayerInputCallback tap, hold, doubleTap, pull;
};
struct PlayerBindings {
    std::uint32_t structSize;
    // Zero selects the defaults. A nonzero holdMs applies only to an
    // explicitly bound Hold. doubleTapMs is the gap from first Up to second Down.
    std::uint32_t holdMs, doubleTapMs, reserved;
    PlayerButtonActions grip, trigger;
    // Optional, read-only Press/Release observations. A lost sample, menu
    // or change of world can end a sequence without a physical release.
    PlayerInputCallback observe;
};
struct PlayerInputApi {
    std::uint32_t structSize, version;
    // All four stock callbacks enable storage. Omit all four for a pure
    // action zone. An explicit gesture takes the place of its stock action.
    // The function copies both records. Context and code live until exit.
    Status (BS_CALL *RegisterSlot)(const PlayerSlot*, const PlayerBindings*);
};
using QueryPlayerInputInterface = const PlayerInputApi* (BS_CALL *)(std::uint32_t, std::uint32_t);
static_assert(sizeof(PlayerInputApi)==16 && sizeof(PlayerInputEvent)==104 && sizeof(PlayerBindings)==88);
static_assert(std::is_trivially_copyable_v<PlayerInputEvent> && std::is_trivially_copyable_v<PlayerBindings>);
} // namespace body_slots

// Export: BodySlots_QueryPlayerInputInterface(1, sizeof(body_slots::PlayerInputApi))
