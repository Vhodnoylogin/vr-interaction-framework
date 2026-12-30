#pragma once
#include "body_slots_player_input_api.h"

namespace body_slots::player {
// Pure routing policy. The recognizer knows only about times and edges.
// Handler is assigned only by the native API, never by a settings file.
enum class Command : std::uint8_t { None, Stow, Draw, Equip, Edit, Inspect, Handler };
struct ButtonMap {
    Command tap{}, hold{}, doubleTap{}, pull{};
    bool enabled() const noexcept {
        return tap!=Command::None || hold!=Command::None || doubleTap!=Command::None || pull!=Command::None;
    }
    Command get(PlayerGesture kind) const noexcept {
        switch(kind) {
        case PlayerGesture::Tap: return tap;
        case PlayerGesture::Hold: return hold;
        case PlayerGesture::DoubleTap: return doubleTap;
        case PlayerGesture::Pull: return pull;
        default: return Command::None;
        }
    }
};
struct ControlMap {
    ButtonMap grip{Command::Stow,Command::Edit,Command::None,Command::Draw}, trigger{};
    std::uint32_t holdMs{600}, doubleTapMs{300};
    const ButtonMap& get(PlayerButton button) const noexcept {
        return button==PlayerButton::Trigger ? trigger : grip;
    }
};
inline constexpr ControlMap stockControls{};
struct ButtonTiming {
    std::uint32_t holdMs{}, doubleTapMs{};
};
inline bool bound(const PlayerButtonActions& b) noexcept {
    return b.tap || b.hold || b.doubleTap || b.pull;
}
inline const PlayerButtonActions& actions(const PlayerBindings& b, PlayerButton button) noexcept {
    return button==PlayerButton::Trigger ? b.trigger : b.grip;
}
inline PlayerInputCallback callback(const PlayerButtonActions& b, PlayerGesture kind) noexcept {
    switch(kind) {
    case PlayerGesture::Tap:       return b.tap;
    case PlayerGesture::Hold:      return b.hold;
    case PlayerGesture::DoubleTap: return b.doubleTap;
    case PlayerGesture::Pull:      return b.pull;
    default:                      return nullptr;
    }
}
} // namespace body_slots::player
