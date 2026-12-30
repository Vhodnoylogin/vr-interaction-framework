#pragma once
#include "body_slots_player_api.h"
#include <string>
#include <vector>
#include <string_view>

namespace body_slots::player {
constexpr char kOwner[] = "vrif.player";
constexpr std::size_t kConfigBytes = 131072;
struct Settings {
    std::vector<PlayerSlot> slots;
};
Settings ParseSettings(std::string_view bytes); // throws, never installs a valid prefix
} // namespace body_slots::player
