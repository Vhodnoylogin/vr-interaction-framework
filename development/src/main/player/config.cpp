#include "config.h"
#include "validation.h"
#include <nlohmann/json.hpp>
#include <cmath>
#include <cstring>
#include <set>
#include <stdexcept>

namespace body_slots::player {
namespace {
using json = nlohmann::json;
void require(bool valid, const char* why) {
    if (!valid) throw std::invalid_argument(why);
}
template<std::size_t N> void copy(char (&dest)[N], const std::string& value) {
    require(!value.empty() && value.size() < N && value.find('\0') == std::string::npos, "invalid string length");
    std::memcpy(dest, value.data(), value.size());
}
void vector3(const json& value, float* out, float limit) {
    require(value.is_array() && value.size() == 3, "expected a vector of three numbers");
    for (int i = 0; i < 3; ++i) {
        require(value[i].is_number(), "non-numeric coordinate");
        // Check the JSON value before narrowing to the engine's floats.
        const auto component = value[i].get<double>();
        require(std::isfinite(component) && std::abs(component) <= limit, "coordinate out of range");
        out[i] = static_cast<float>(component);
    }
}
std::uint32_t categories(const json& list) {
    require(list.is_array() && !list.empty(), "empty content list");
    std::uint32_t mask{};
    for (const auto& entry : list) {
        const auto bit = entry == "weapon" ? Weapon : entry == "shield" ? Shield : entry == "torch" ? Torch :
            entry == "potion" ? Potion : entry == "food" ? Food : entry == "tool" ? Tool : entry == "other" ? Other : 0u;
        require(bit && !(mask & bit), "invalid or repeated category");
        mask |= bit;
    }
    return mask;
}
json document(std::string_view bytes) {
    require(!bytes.empty() && bytes.size() <= kConfigBytes, "config size out of range");
    std::vector<std::set<std::string>> objects;
    const auto root = json::parse(bytes, [&](int depth, json::parse_event_t event, json& value) {
        require(depth <= 8, "excessive nesting");
        if (event == json::parse_event_t::object_start) objects.emplace_back();
        if (event == json::parse_event_t::key)
            require(objects.back().insert(value.get<std::string>()).second, "duplicate JSON member");
        if (event == json::parse_event_t::object_end) objects.pop_back();
        return true;
    });
    require(root.is_object() && root.at("version").is_number_integer() && root.at("version") == 1, "unknown schema");
    return root;
}
Command command(const json& token, PlayerButton button, PlayerGesture gesture) {
    using G=PlayerGesture;
    if (token=="none") return Command::None;
    if (token=="inspect") return Command::Inspect;
    if (token=="equip") return Command::Equip;
    if (token=="stow" && gesture!=G::Pull) return Command::Stow;
    // Only an active grip can submit a subsequent HIGGS pickup.
    if (token=="draw" && button==PlayerButton::Grip && (gesture==G::Hold || gesture==G::Pull))
        return Command::Draw;
    if (token=="edit" && gesture==G::Hold) return Command::Edit;
    throw std::invalid_argument("action unavailable for this button or gesture");
}
void overlay(ControlMap& map,const json& overrides) {
    require(overrides.is_object(),"expected a control map");
    for (const auto& [key,value] : overrides.items()) {
        if (key=="holdMs" || key=="doubleTapMs") {
            require(value.is_number_unsigned() && value>=1 && value<=15000,"expected 1..15000 milliseconds");
            (key=="holdMs" ? map.holdMs : map.doubleTapMs)=value.get<std::uint32_t>();
            continue;
        }
        require((key=="grip" || key=="trigger") && value.is_object(),"expected grip or trigger");
        auto button=key=="trigger" ? PlayerButton::Trigger : PlayerButton::Grip;
        auto& b=key=="trigger" ? map.trigger : map.grip;
        for (const auto& [event,action] : value.items()) {
            if (event=="tap") b.tap=command(action,button,PlayerGesture::Tap);
            else if (event=="doubleTap") b.doubleTap=command(action,button,PlayerGesture::DoubleTap);
            else if (event=="hold") b.hold=command(action,button,PlayerGesture::Hold);
            else if (event=="pull") b.pull=command(action,button,PlayerGesture::Pull);
            else throw std::invalid_argument("unknown player gesture");
        }
    }
}
} // namespace
ControlSettings ParseControls(std::string_view bytes) {
    const auto root=document(bytes);
    for (const auto& [name,_] : root.items())
        require(name=="version" || name=="language" || name=="defaults" || name=="slots","unknown control setting");
    ControlSettings settings;
    const auto language=root.value("language",std::string("auto"));
    if (language=="ru") settings.language=Language::Russian;
    else if (language=="en") settings.language=Language::English;
    else require(language=="auto","unknown notification language");
    if (root.contains("defaults")) overlay(settings.defaults,root.at("defaults"));
    if (root.contains("slots")) {
        const auto& rows=root.at("slots");
        require(rows.is_object() && rows.size()<=48,"expected up to 48 slot overrides");
        for (const auto& [key,bindings] : rows.items()) {
            char id[64]{};
            copy(id,key);
            require(detail::ValidString(id,sizeof(id),true),"invalid slot id");
            auto map=settings.defaults;
            overlay(map,bindings);
            settings.slots.emplace(key,map);
        }
    }
    return settings;
}
Settings ParseSettings(std::string_view bytes) {
    const auto root=document(bytes);
    require(root.size() == 2, "unknown root member");
    const auto& rows = root.at("slots");
    require(rows.is_array() && rows.size() <= 48, "expected 0..48 slots");
    std::set<std::string> keys;
    Settings result;
    for (const auto& row : rows) {
        static const std::set<std::string> fields{"id", "label", "anchor", "position", "rotation", "regionCenter",
                                                   "radius", "hand", "accepts", "enabled"};
        for (auto it = row.begin(); it != row.end(); ++it) require(fields.contains(it.key()), "unknown slot member");
        PlayerSlot slot{};
        slot.structSize = sizeof(slot);
        auto& d = slot.definition;
        d.structSize = sizeof(d);
        const auto id = row.at("id").get<std::string>();
        require(keys.insert(id).second, "duplicate slot id");
        copy(d.provider, kOwner);
        copy(d.key, id);
        copy(d.kind, "player");
        copy(d.referenceRig, "skyrimvr-humanoid-v1");
        copy(d.anchor, row.at("anchor").get<std::string>());
        auto label = row.value("label", id);
        for (unsigned char c : label) require(c >= 32 && c != 127, "control character in label");
        copy(slot.label, label);
        d.flags = row.value("enabled", true) ? kEnabled : 0;
        vector3(row.at("position"), d.position, 200);
        float angle[3]{};
        if (row.contains("rotation")) vector3(row.at("rotation"), angle, 360);
        const auto rotation = PlayerRotationXYZ(angle[0],angle[1],angle[2]);
        std::memcpy(d.rotation, rotation.data(), sizeof(d.rotation));
        if (row.contains("regionCenter")) vector3(row.at("regionCenter"), d.regionCenter, 100);
        require(row.at("radius").is_number(), "non-numeric radius");
        const auto radius = row.at("radius").get<double>();
        require(radius >= 1 && radius <= 50, "radius out of range");
        d.radius = static_cast<float>(radius);
        const auto hand = row.value("hand", std::string("both"));
        d.handMask = hand == "both" ? Both : hand == "left" ? Left : hand == "right" ? Right : 0u;
        d.contentMask = row.contains("accepts") ? categories(row.at("accepts")) : AllContent;
        require(detail::ValidateDefinition(d) == Status::Ok, "invalid slot, hand, anchor or id");
        result.slots.push_back(slot);
    }
    return result;
}
} // namespace body_slots::player
