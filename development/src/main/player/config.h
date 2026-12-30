#pragma once
#include "control_map.h"
#include "messages.h"
#include <map>
#include <string>
#include <vector>
#include <string_view>

namespace body_slots::player {
constexpr char kOwner[] = "vrif.player";
constexpr std::size_t kConfigBytes = 131072;
struct Settings {
    std::vector<PlayerSlot> slots;
};
struct ControlSettings {
    Language language{Language::Game};
    ControlMap defaults;
    std::map<std::string,ControlMap,std::less<>> slots;
    const ControlMap& forSlot(std::string_view id) const {
        const auto it=slots.find(id);
        return it==slots.end() ? defaults : it->second;
    }
};
ControlSettings ParseControls(std::string_view bytes);
Settings ParseSettings(std::string_view bytes); // throws, never installs a valid prefix
} // namespace body_slots::player
