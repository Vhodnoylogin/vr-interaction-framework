// The only engine boundary for the high-level player slot service.
// Stock pickup / removal checks adapted from the owner's MIT BP2 prototype 12.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>
#include "vrikinterface001.h"
#include "backend.h"
#include "withdraw.h"
#include "higgs_stock_grab.h"
#include <atomic>
#include <cmath>
#include <fstream>
#include <string>

namespace body_slots::player::backend {
namespace {
using Player = RE::PlayerCharacter;
using Object = RE::TESBoundObject;
std::atomic_bool nativeAttempts[2]{};
bool onHolster(int slot, bool secondary, bool) noexcept {
    if (slot > 0 && slot <= 14) nativeAttempts[secondary].store(true);
    return true; // VRIK keeps full authority over its own holsters.
}
Object* lookup(Id base) {
    auto* form = RE::TESForm::LookupByID(base);
    return form ? form->As<Object>() : nullptr;
}
int count(Player& player, Object& object) {
    auto inventory = player.GetInventoryCounts([&](Object& entry) { return &entry == &object; });
    auto it = inventory.find(&object);
    return it == inventory.end() ? 0 : it->second;
}
bool same(RE::TESObjectREFR& ref, const StockGrabIdentity& id) {
    return ref.GetFormID() == id.referenceFormId && ref.GetBaseObject() &&
        ref.GetBaseObject()->GetFormID() == id.baseFormId;
}
bool close(RE::TESObjectREFR& ref, const float* point) {
    const auto p = ref.GetPosition();
    const auto x = p.x - point[0], y = p.y - point[1], z = p.z - point[2];
    return x*x + y*y + z*z <= 80.f * 80.f;
}
auto* handSlot(Id side) {
    // CommonLib 3.7.0 reads the inline VR default-object initialized flags
    // as a bool pointer. Resolve Skyrim.esm's actual EQUP records instead.
    constexpr Id leftHand = 0x13F43, rightHand = 0x13F42;
    auto* data = RE::TESDataHandler::GetSingleton();
    return data ? data->LookupForm<RE::BGSEquipSlot>(offhand(side) ? leftHand : rightHand, "Skyrim.esm") : nullptr;
}
// The VR-only CommonLib 3.7.0 Actor declaration is one entry short here.
// Its generated virtual call for PickUpObject used 0xCD (not a pickup).
// Select the indices from CommonLib's cross-runtime Actor implementation
// explicitly while retaining the VR-only layout required for NiNode.
void pickup(Player& player, RE::TESObjectREFR* reference, std::int32_t units) {
    REL::RelocateVirtual<decltype(&RE::Actor::PickUpObject)>(
        0xCC, 0xCE, &player, reference, units, false, true);
}
void drawHands(Player& player) {
    REL::RelocateVirtual<decltype(&RE::Actor::DrawWeaponMagicHands)>(
        0xA6, 0xA8, &player, true);
}
using Stack = Withdrawal<RE::ExtraDataList>;
Stack transferable(RE::InventoryEntryData* entry, std::int32_t count, Id kind) {
    if (!entry || count <= 0 || entry->IsQuestObject() || entry->IsWorn()) return Stack(0);
    Stack units(count);
    if (entry->extraLists) for (auto* extra : *entry->extraLists) {
        if (!extra) continue;
        // A dropped potion can carry identity data even when freshly picked
        // up. Preserve that list. Leave favorited and aliased units alone.
        using T = RE::ExtraDataType;
        const bool safe = kind == Potion && !extra->HasType(T::kHotkey) &&
            !extra->HasType(T::kAliasInstanceArray) && !extra->HasType(T::kFromAlias) &&
            !extra->HasType(T::kEnchantment) && !extra->HasType(T::kPoison);
        units.include(extra, extra->GetCount(), safe);
    }
    return units;
}
} // namespace

void log(std::string_view message) {
    std::ofstream stream("Data/SKSE/Plugins/BodySlots/BodySlots.log", std::ios::app);
    if (stream) stream << "[Player] " << message << '\n';
}
bool connect() {
    struct Request { void* (*get)(unsigned){}; } request;
    auto* bus = SKSE::GetMessagingInterface();
    if (!bus || !bus->Dispatch(0xF2AFAEE6, &request, sizeof(request), "VRIK") || !request.get) return false;
    auto* vrik = static_cast<vrikPluginApi::IVrikInterface001*>(request.get(1));
    if (!vrik || vrik->getBuildNumber() < 80700) return false;
    vrik->AddHolsterAttemptCallback(onHolster);
    return true;
}
bool russianGame() {
    const auto* setting=RE::GetINISetting("sLanguage:General");
    const auto* name=setting && setting->GetType()==RE::Setting::Type::kString ? setting->GetString() : nullptr;
    return name && (_stricmp(name,"Russian")==0 || _stricmp(name,"ru")==0);
}
bool active() {
    auto* player = Player::GetSingleton();
    auto* ui = RE::UI::GetSingleton();
    if (!ui || !player || player->IsDead() || !RE::GetINISetting("bLeftHandedMode:VRInput") ||
        player->IsOnMount() || ui->GameIsPaused() || !player->GetParentCell()) return false;
    auto* state = player->AsActorState();
    if (!state || state->IsSwimming() || state->GetSitSleepState() != RE::SIT_SLEEP_STATE::kNormal) return false;
    for (auto* menu : {"InventoryMenu", "MagicMenu", "FavoritesMenu", "Console", "ContainerMenu",
                       "BarterMenu", "Crafting Menu", "Dialogue Menu", "MessageBoxMenu", "Journal Menu",
                       "Loading Menu", "Fader Menu", "Main Menu", "RaceSex Menu", "MapMenu"})
        if (ui->IsMenuOpen(menu)) return false;
    return true;
}
bool offhand(Id side) {
    auto* setting = RE::GetINISetting("bLeftHandedMode:VRInput");
    return setting && setting->GetBool() != (side == Left);
}
bool nativeAction(Id side) { return nativeAttempts[offhand(side)].exchange(false); }
void pulse(Id device, unsigned duration) { game::PulseHiggsController(device, duration); }
void notice(const char* label, std::string_view action, Id base) {
    std::string message(label);
    message.append(" — ").append(action);
    if (auto* form = base ? RE::TESForm::LookupByID(base) : nullptr) {
        const auto* name = form->GetName();
        if (name && *name) message.append(" · ").append(name);
    }
    RE::DebugNotification(message.c_str());
}
static Id classify(Object* form) {
    if (!form || !form->GetPlayable()) return 0;
    if (auto* weapon = form->As<RE::TESObjectWEAP>()) return weapon->IsHandToHandMelee() ? 0u : Weapon;
    if (auto* armor = form->As<RE::TESObjectARMO>()) return armor->IsShield() ? Shield : Other;
    if (auto* light = form->As<RE::TESObjectLIGH>()) return light->CanBeCarried() ? Torch : 0u;
    if (auto* alchemy = form->As<RE::AlchemyItem>())
        return alchemy->IsFood() ? Food : alchemy->IsPoison() ? Other : Potion;
    switch (form->GetFormType()) {
    case RE::FormType::Misc: case RE::FormType::Apparatus: return Tool;
    case RE::FormType::Book: case RE::FormType::Scroll: case RE::FormType::Ingredient:
    case RE::FormType::SoulGem: case RE::FormType::Ammo: case RE::FormType::KeyMaster: return Other;
    default: return 0;
    }
}
Id category(Id base) { return classify(lookup(base)); }
std::vector<PlayerStock> choices(Id mask) {
    std::vector<PlayerStock> rows;
    auto* p = Player::GetSingleton();
    if (!p) return rows;
    const auto inventory = p->GetInventory([mask](Object& item) { return (classify(&item) & mask) != 0; });
    rows.reserve(inventory.size());
    for (const auto& [item, row] : inventory) {
        if (!item || row.first <= 0 || !row.second) continue;
        const auto bit = classify(item);
        const auto units = (bit & (Weapon | Shield | Torch)) ? row.first :
            transferable(row.second.get(), row.first, bit).available();
        if (units > 0) rows.push_back({item->GetFormID(), bit, static_cast<Id>(units)});
    }
    return rows;
}
Id equipped(Id side) {
    auto* p = Player::GetSingleton();
    auto* form = p ? p->GetEquippedObject(offhand(side)) : nullptr;
    return form ? form->GetFormID() : 0;
}
bool usesBoth(Id id) {
    auto* item = id ? lookup(id) : nullptr;
    auto* weapon = item ? item->As<RE::TESObjectWEAP>() : nullptr;
    return weapon && (weapon->IsTwoHandedSword() || weapon->IsTwoHandedAxe() ||
                      weapon->IsBow() || weapon->IsCrossbow());
}
Id copies(Id id) {
    auto* p = Player::GetSingleton();
    auto* base = lookup(id);
    const int n = p && base ? count(*p,*base) : 0;
    return n>0 ? static_cast<Id>(n) : 0;
}
void stock(std::span<Preview> items) {
    auto* p = Player::GetSingleton();
    if (!p || items.empty()) return;
    const auto inventory = p->GetInventoryCounts([&](Object& v) {
        const auto id = v.GetFormID();
        return std::any_of(items.begin(), items.end(), [id](auto& row) { return row.form == id; });
    });
    for (const auto& [obj, count] : inventory) {
        if (!obj || count <= 0 || !obj->GetPlayable()) continue;
        const auto id = obj->GetFormID();
        auto it = std::find_if(items.begin(), items.end(), [id](auto& row) { return row.form == id; });
        if (it == items.end()) continue;
        it->count = static_cast<Id>(count);
        const char* model{};
        if (auto* armor = obj->As<RE::TESObjectARMO>()) {
            if (armor->IsShield()) model = armor->worldModels[0].GetModel();
        } else if (auto* source = obj->As<RE::TESModel>()) {
            model = source->GetModel();
        }
        if (model && *model && std::strlen(model) < sizeof(it->model))
            std::strcpy(it->model, model);
    }
}
bool take(const StockGrabIdentity& id, const float* where) {
    auto* p = Player::GetSingleton();
    auto object = RE::TESObjectREFR::LookupByHandle(id.referenceHandle);
    if (!p || !object || !same(*object, id) || object->IsDisabled() || object->IsDeleted() ||
        object->IsActivationBlocked() || object->IsOffLimits() || object->GetParentCell() != p->GetParentCell() ||
        !close(*object, where) || !category(id.baseFormId)) return false;
    auto* base = object->GetBaseObject();
    const auto units = object->extraList.GetCount();
    if (units <= 0) return false;
    const auto before = count(*p, *base);
    pickup(*p, object.get(), units);
    auto after = RE::TESObjectREFR::LookupByHandle(id.referenceHandle);
    const bool retired = !after || !same(*after, id) || after->IsDisabled() || after->IsDeleted() ||
        after->GetParentCell() != p->GetParentCell();
    return retired && static_cast<std::int64_t>(count(*p, *base)) - before == units;
}
bool stow(Id side, Id id) {
    auto* p = Player::GetSingleton();
    auto* manager = RE::ActorEquipManager::GetSingleton();
    auto* item = lookup(id);
    auto* slot = handSlot(side);
    if (!p || !manager || !item || !slot || equipped(side) != id) return false;
    manager->UnequipObject(p, item, nullptr, 1, slot, false, false, true, true);
    return equipped(side) != id;
}
bool equip(Id side, Id id) {
    auto* p = Player::GetSingleton();
    auto* manager = RE::ActorEquipManager::GetSingleton();
    auto* item = lookup(id);
    auto* slot = handSlot(side);
    if (!p || !item || !slot || !manager || !copies(id)) return false;
    if (equipped(side) != id) manager->EquipObject(p, item, nullptr, 1, slot, false, false, true, true);
    if (equipped(side) != id) return false;
    drawHands(*p);
    return true;
}
StockGrabIdentity drop(Id base, const float* position) {
    auto* p = Player::GetSingleton();
    auto* item = lookup(base);
    if (!p || !item || !category(base)) return {};
    const auto inventory = p->GetInventory([&](Object& entry) { return &entry == item; });
    const auto it = inventory.find(item);
    if (it == inventory.end() || it->second.first <= 0) return {};
    const auto& entry = it->second.second;
    const auto units = transferable(entry.get(), it->second.first, category(base));
    if (!units.available()) return {};
    RE::NiPoint3 where{position[0], position[1], position[2]}, rotation{};
    auto handle = p->RemoveItem(item, 1, RE::ITEM_REMOVE_REASON::kDropping, units.target(), nullptr, &where, &rotation);
    auto ref = handle.get();
    if (!ref || ref->GetBaseObject() != item || ref->extraList.GetCount() != 1 ||
        count(*p, *item) != it->second.first - 1) return {};
    return {handle.native_handle(), ref->GetFormID(), base};
}
bool ready(const StockGrabIdentity& id, const float* hand) {
    auto* p = Player::GetSingleton();
    auto object = RE::TESObjectREFR::LookupByHandle(id.referenceHandle);
    return p && object && same(*object, id) && object->Get3D() && !object->IsDeleted() && !object->IsDisabled() &&
        object->GetParentCell() == p->GetParentCell() && close(*object, hand);
}
} // namespace body_slots::player::backend
