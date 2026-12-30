#pragma once
#include <cstdint>

namespace body_slots::player {
// Engine counts include all explicit ExtraDataLists. An unlisted unit can
// be removed by base. An individual bottle can instead be passed by its
// exact extra list. Never select part of a decorated stack by guessing.
template<class Extra>
class Withdrawal {
    std::int32_t loose_{};
    std::int32_t singles_{};
    Extra* first_{};
    bool valid_{};
public:
    explicit Withdrawal(std::int32_t total) : loose_(total), valid_(total > 0) {}
    void include(Extra* entry, std::int32_t count, bool safeSingle) noexcept {
        if (!valid_ || !entry || count <= 0 || count > loose_) {
            valid_ = false;
            return;
        }
        loose_ -= count;
        if (safeSingle && count == 1) {
            ++singles_;
            if (!first_) first_ = entry;
        }
    }
    std::int32_t available() const noexcept { return valid_ ? loose_ + singles_ : 0; }
    Extra* target() const noexcept { return (valid_ && !loose_) ? first_ : nullptr; }
};
} // namespace body_slots::player
