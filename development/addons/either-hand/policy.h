#pragma once
#include <cstdint>
#include <string_view>
namespace either_hand {
enum class Kind { Native, Greatsword, HeavyAxe, Shield, Ranged };
enum class Plan { Reject, Native, Sword, Axe, Shield };
// Local Y rotation. The native shield normal has equal positive X but
// opposite Z in the two physical WEAPON bases. Reversing only the sign
// of 30 degrees would still point the left-hand shield inward.
constexpr float shieldGripAngle(bool primaryLeft) noexcept {
    return primaryLeft ? 150.f : 30.f;
}
// Private WEAP/STAT forms last for the whole process, while original
// bindings are saved per world. Also rebuild on the first (cold) load.
constexpr bool rebuildOnLoad(std::uint32_t configured, Plan current, std::uint32_t source, Plan desired) {
    return source && desired != Plan::Native && desired != Plan::Reject &&
           (configured != source || current != desired);
}
// Only correct known stock sheath or shield parents for a drawn private
// representation. Already mounted parts and custom sockets are left alone.
constexpr const char* drawnSocket(Plan mode, bool offhand, std::string_view parent) noexcept {
    if (mode==Plan::Shield && !offhand && parent=="SHIELD") return "WEAPON";
    if ((mode==Plan::Sword || mode==Plan::Axe) && parent=="WeaponBack")
        return offhand ? "SHIELD" : "WEAPON";
    return nullptr;
}
constexpr Plan plan(Kind kind, bool offhand, int owned, unsigned otherUses, bool special) {
    if (owned <= 0 || static_cast<unsigned>(owned) <= otherUses) return Plan::Reject;
    if (kind == Kind::Native || (kind == Kind::Shield && offhand)) return Plan::Native;
    if (kind == Kind::Ranged) return offhand ? Plan::Reject : Plan::Native;
    if (special) return Plan::Reject;
    if (kind == Kind::Greatsword) return Plan::Sword;
    if (kind == Kind::HeavyAxe) return Plan::Axe;
    return Plan::Shield;
}
} // namespace either_hand
