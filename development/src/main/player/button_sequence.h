#pragma once
#include "body_slots_player_input_api.h"
#include <algorithm>

namespace body_slots::player {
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

// Pure, single-button recognizer. The caller owns target continuity, input
// edges and dispatch. No callbacks run here and no gameplay action is implied.
class ButtonSequence {
    enum class Phase { Idle, Down, Waiting, Resolved };
    Phase phase_{};
    PlayerButton button_{};
    std::uint64_t firstFrame_{};
    std::uint32_t presses_{};
    double started_{}, released_{}, hold_{}, gap_{};
public:
    bool active() const noexcept { return phase_!=Phase::Idle; }
    bool waiting() const noexcept { return phase_==Phase::Waiting; }
    bool expired(double now) const noexcept { return waiting() && now>released_+gap_; }
    bool timedOut(double now) const noexcept { return active() && !waiting() && now>started_+std::max(15.,hold_+.25); }
    PlayerButton button() const noexcept { return button_; }
    void clear() noexcept { phase_=Phase::Idle; }

    void begin(PlayerButton button, std::uint64_t frame, double now,
               const PlayerBindings* bindings, bool inventory) noexcept {
        phase_=Phase::Down;
        firstFrame_=frame;
        presses_=1;
        started_=now;
        button_=button;
        const auto& map=bindings ? actions(*bindings,button) : PlayerButtonActions{};
        // A stock hold enters layout editing after 1.5 seconds. A pull-only
        // binding can wait while the hand stays still inside the zone.
        hold_=map.hold ? (bindings->holdMs ? bindings->holdMs*.001 : .60) :
              (inventory && button==PlayerButton::Grip ? 1.5 : 0.);
        gap_=map.doubleTap ? (bindings->doubleTapMs ? bindings->doubleTapMs*.001 : .30) : 0.;
    }
    void second(double now) noexcept {
        phase_=Phase::Down;
        started_=now;
        presses_=2;
    }
    PlayerGesture sample(double now, bool pressed, bool inside) noexcept {
        using G=PlayerGesture;
        if (phase_==Phase::Resolved) {
            if (!pressed) clear();
            return G::None;
        }
        if (phase_!=Phase::Down) return G::None;
        if (!pressed) {
            clear();
            if (!inside || now>started_+.65 || (hold_ && now>=started_+hold_)) return G::None;
            if (presses_==2) return G::DoubleTap;
            if (!gap_) return G::Tap;
            released_=now;
            phase_=Phase::Waiting;
            return G::None;
        }
        if (!inside) {
            phase_=Phase::Resolved;
            return G::Pull;
        }
        if (hold_ && now>=started_+hold_) {
            phase_=Phase::Resolved;
            return G::Hold;
        }
        return G::None;
    }
    double start() const noexcept { return started_; }
    void stamp(PlayerInputEvent& e, double now) const noexcept {
        e.button=button_;
        e.firstFrame=firstFrame_;
        e.pressCount=presses_;
        const double end=waiting() ? released_ : now;
        e.durationMs=static_cast<std::uint32_t>(std::clamp((end-started_)*1000.+.5,0.,15000.));
    }
};
} // namespace body_slots::player
