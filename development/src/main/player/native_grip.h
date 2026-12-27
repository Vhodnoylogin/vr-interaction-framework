#pragma once
#include <atomic>
#include <chrono>
#include <cstdint>

namespace body_slots::player {
// Skyrim VR maps a Vive press to Shout or Sneak Or Jump. Only the final
// controller copy going to the game is filtered. HIGGS still owns object
// grabs and VRIF reads its input directly from OpenVR.
class NativeGrip {
    // Player update writes the hand state. The controller callback reads one
    // atomic word and never calls back into the game or takes a scene lock.
    std::atomic<std::uint64_t> window_{};
    std::uint32_t device_{};
    bool claimed_{};
    std::uint64_t tail_{};
public:
    static std::uint64_t now() noexcept {
        using namespace std::chrono;
        return static_cast<std::uint64_t>(duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count());
    }
    void reset() noexcept {
        window_.store(0, std::memory_order_relaxed);
        device_ = 0;
        claimed_ = false;
        tail_ = 0;
    }
    void update(std::uint64_t ms, std::uint32_t device, bool idleInside,
                bool pressed, bool downEdge, bool started) noexcept {
        if (!device || device > 64) return reset();
        if (device != device_) {
            reset();
            device_ = device;
        }
        if (downEdge) {
            // A held button that enters a zone from outside stays native.
            claimed_ = started;
            tail_ = 0;
        }
        if (claimed_ && !pressed) {
            claimed_ = false;
            // HIGGS 1.10.10 can replay a short press for ForceInputTime (50 ms).
            tail_ = ms + 70;
        }
        // One frame of look-ahead covers the first press before the next
        // player update. Stale scene input must not block controls.
        const auto until = (claimed_ || (idleInside && !pressed)) ? ms + 100 : tail_;
        window_.store(ms < until ? (until << 8) | device : 0, std::memory_order_relaxed);
    }
    bool consumes(std::uint32_t openvrIndex, std::uint64_t ms) const noexcept {
        const auto word = window_.load(std::memory_order_relaxed);
        return openvrIndex < 64 && (word & 255u) == openvrIndex+1 && ms < (word >> 8);
    }
};
inline NativeGrip nativeGrip[2];
} // namespace body_slots::player
