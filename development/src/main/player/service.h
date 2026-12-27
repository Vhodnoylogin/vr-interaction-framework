#pragma once
#include <cstdint>
#include <vector>

namespace body_slots::player {
struct SavedBinding {
    char key[64];
    std::uint32_t base;
};
static_assert(sizeof(SavedBinding) == 68);
void start() noexcept;
void reset() noexcept;
std::vector<SavedBinding> save();
void restore(const std::vector<SavedBinding>& bindings) noexcept;
void tick() noexcept;
} // namespace body_slots::player
