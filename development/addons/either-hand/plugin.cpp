#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>
#include <spdlog/sinks/basic_file_sink.h>
#include "body_slots_client.h"
#include "policy.h"
#include <algorithm>
#include <array>
#include <chrono>

namespace either_hand {
namespace {
using Id = std::uint32_t;
using Weapon = RE::TESObjectWEAP;
using Item = RE::TESBoundObject;
using Player = RE::PlayerCharacter;
using Clock = std::chrono::steady_clock;
constexpr char kPlugin[] = "EitherHand.esp";
constexpr Id kSave = 0x58485045;
struct Proxy {
    Weapon* item{};
    RE::TESObjectSTAT* model{};
    Id original{};
    Id configured{}; // actual model on the in-memory form, survives revert
    Plan mode{Plan::Reject};
};
std::array<Proxy, 4> proxies{};
std::uint64_t generation{};
Clock::time_point nextAudit{};
bool installed{};

Id original(Id id) {
    for (const auto& proxy : proxies) if (proxy.item && proxy.item->GetFormID() == id) return proxy.original;
    return id;
}
auto* base(Id id) {
    auto* obj = RE::TESForm::LookupByID(id);
    return obj ? obj->As<Item>() : nullptr;
}
Kind kind(Item* src) {
    if (auto* weapon = src->As<Weapon>()) {
        if (weapon->IsTwoHandedSword()) return Kind::Greatsword;
        if (weapon->IsTwoHandedAxe()) return Kind::HeavyAxe;
        if (weapon->IsBow() || weapon->IsCrossbow()) return Kind::Ranged;
    }
    if (auto* shield = src->As<RE::TESObjectARMO>(); shield && shield->IsShield()) return Kind::Shield;
    return Kind::Native;
}
int count(Player& player, Item* item) {
    auto counts = player.GetInventoryCounts([&](Item& v) { return &v == item; });
    auto it = counts.find(item);
    return it == counts.end() ? 0 : it->second;
}
bool special(const RE::InventoryEntryData* entry) {
    if (!entry || entry->IsQuestObject() || entry->IsPoisoned() || entry->IsEnchanted()) return true;
    if (entry->extraLists) for (auto* list : *entry->extraLists) {
        if (list && (list->HasType(RE::ExtraDataType::kHealth) ||
                     list->HasType(RE::ExtraDataType::kTextDisplayData))) return true;
    }
    return false;
}
Plan evaluate(Player& p, Item& item, bool left) {
    const auto type = kind(&item);
    // Ordinary one-handed equipment remains native, including its stack extras.
    if (type == Kind::Native) return Plan::Native;
    auto inventory = p.GetInventory([&](Item& v) { return &v == &item; });
    auto it = inventory.find(&item);
    if (it == inventory.end()) return Plan::Reject;
    auto* other = p.GetEquippedObject(!left);
    const unsigned used = other && original(other->GetFormID()) == item.GetFormID() ? 1u : 0u;
    return plan(type, left, it->second.first, used, special(it->second.second.get()));
}
// No changes to a source form, its inventory entry, VRIK, INIs or slots.
// Each hand alternates private records to avoid rewriting an equipped mesh.
bool configure(Proxy& dst, Item& item, Plan mode) {
    auto* source = item.As<Weapon>();
    auto* armor = item.As<RE::TESObjectARMO>();
    if ((!source && !armor) || (mode == Plan::Shield) != (armor != nullptr)) return false;
    const char* model = source ? source->GetModel() : armor->worldModels[0].GetModel();
    if ((!model || !*model) && armor) model = armor->worldModels[1].GetModel();
    if (!model || !*model || !dst.item || !dst.model) return false;
    Weapon& proxy = *dst.item;
    proxy.SetModel(model);
    dst.model->SetModel(model);
    proxy.firstPersonModelObject = source && source->firstPersonModelObject ? source->firstPersonModelObject : dst.model;
    proxy.fullName = source ? source->fullName : armor->fullName;
    proxy.attackDamage = source ? source->attackDamage : 1;
    proxy.criticalData = source ? source->criticalData : Weapon::CriticalData{};
    proxy.attackSound = source ? source->attackSound : nullptr;
    proxy.attackSound2D = source ? source->attackSound2D : nullptr;
    proxy.impactDataSet = source ? source->impactDataSet : nullptr;
    proxy.equipSound = source ? source->equipSound : nullptr;
    proxy.unequipSound = source ? source->unequipSound : nullptr;
    auto& d = proxy.weaponData;
    d.speed = source ? source->weaponData.speed : 0.9f;
    d.reach = source ? source->weaponData.reach : 0.8f;
    d.staggerValue = source ? source->weaponData.staggerValue : 0.0f;
    d.animationAttackMult = source ? source->weaponData.animationAttackMult : 1.0f;
    d.skill = source ? RE::ActorValue::kTwoHanded : RE::ActorValue::kBlock;
    d.animationType = mode == Plan::Sword ? RE::WEAPON_TYPE::kOneHandSword :
                       mode == Plan::Axe ? RE::WEAPON_TYPE::kOneHandAxe : RE::WEAPON_TYPE::kOneHandMace;
    d.flags.set(Weapon::Data::Flag::kCantDrop, Weapon::Data::Flag::kNonPlayable);
    d.flags2.set(Weapon::Data::Flag2::kPlayerOnly);
    dst.mode = mode;
    dst.configured = dst.original = item.GetFormID();
    return true;
}
// Skyrim can restore an already instantiated biped part before the first
// player update. Mutating its WEAP afterwards leaves the old model and
// slot on both skeletons. Remove that part using the OLD weapon type,
// then equip the same private record, only if its hand has stayed free.
bool restoreEquipped(Player& player, Proxy& proxy, Item& source, bool left, Plan desired) {
    if (!rebuildOnLoad(proxy.configured,proxy.mode,source.GetFormID(),desired)) return true;
    auto* manager = RE::ActorEquipManager::GetSingleton();
    auto* slot = proxy.item->GetEquipSlot();
    if (!manager || !slot || player.GetEquippedObject(left) != proxy.item ||
        player.GetEquippedObject(!left) == proxy.item) return false;
    manager->UnequipObject(&player,proxy.item,nullptr,1,slot,false,false,false,true);
    if (player.GetEquippedObject(left) || player.GetEquippedObject(!left) == proxy.item ||
        count(player,proxy.item) != 1 || evaluate(player,source,left) != desired ||
        !configure(proxy,source,desired)) return false;
    manager->EquipObject(&player,proxy.item,nullptr,1,slot,false,false,false,true);
    const bool ready = player.GetEquippedObject(left) == proxy.item;
    spdlog::info("Restored private model {:08X} for {:08X}, equipped={}",
                 proxy.item->GetFormID(),source.GetFormID(),ready);
    return ready;
}
Id BS_CALL prepare(void*, Id id, bool left) noexcept {
    try {
        auto* p = Player::GetSingleton();
        auto* item = base(id);
        if (!p || !item || !item->GetPlayable() || original(id) != id) return 0;
        const auto mode = evaluate(*p, *item, left);
        if (mode == Plan::Reject) return 0;
        if (mode == Plan::Native) return id;
        auto* current = p->GetEquippedObject(left);
        if (current && current != item && original(current->GetFormID()) == id) return current->GetFormID();
        if (current == item) return 0; // stow the real weapon before converting it
        for (std::size_t i = left ? 1 : 0; i < proxies.size(); i += 2) {
            auto& proxy = proxies[i];
            if (current == proxy.item || p->GetEquippedObject(!left) == proxy.item) continue;
            if (!configure(proxy, *item, mode)) return 0;
            if (count(*p, proxy.item) == 0) p->AddObjectToContainer(proxy.item, nullptr, 1, nullptr);
            nextAudit = {};
            return proxy.item->GetFormID();
        }
    } catch (...) {}
    return 0;
}
Id BS_CALL resolve(void*, Id id) noexcept { return original(id); }
// Original meshes carry Prn=SHIELD or Prn=WeaponBack, which can override
// the hand of an already drawn actor. Only move the current biped clone
// of an equipped private record. Do not touch the cache or skeleton.
void mountDrawn(Player& p) {
    if (p.AsActorState()->GetWeaponState() != RE::WEAPON_STATE::kDrawn) return;
    using Parts = RE::BIPED_OBJECTS;
    for (std::size_t index=0; index<proxies.size(); ++index) {
        const auto& proxy = proxies[index];
        const bool left = (index & 1) != 0;
        if (!proxy.original || !proxy.item || p.GetEquippedObject(left) != proxy.item) continue;
        const auto slot = left ? Parts::kShield : proxy.mode==Plan::Sword ? Parts::kOneHandSword :
                          proxy.mode==Plan::Axe ? Parts::kOneHandAxe : Parts::kOneHandMace;
        for (bool first : {false,true}) {
            const auto& biped = p.GetBiped(first);
            if (!biped || !biped->root) continue;
            const auto& part = biped->objects[slot];
            if (part.item != proxy.item || !part.partClone) continue;
            auto* from = part.partClone->parent;
            if (!from || from->name.empty()) continue;
            const char* target = drawnSocket(proxy.mode, left, from->name.c_str());
            if (!target) continue;
            auto* socket = biped->root->GetObjectByName(RE::BSFixedString(target));
            auto* to = socket ? socket->AsNode() : nullptr;
            if (!to || to == from || !std::isfinite(to->world.scale) || to->world.scale <= 0.f) continue;
            RE::NiTransform grip{};
            if (proxy.mode==Plan::Shield) {
                // Logical main hand can be the player's physical left.
                const auto* setting = RE::GetINISetting("bLeftHandedMode:VRInput");
                if (!setting) continue;
                const auto rotation = body_slots::PlayerRotationXYZ(0.f,shieldGripAngle(setting->GetBool()),0.f);
                for (unsigned i=0; i<3; ++i) std::copy_n(rotation.data()+3*i,3,grip.rotate.entry[i]);
                grip.translate.y = -1.5f / to->world.scale;
            }
            auto model = part.partClone;
            const auto prior = model->local;
            from->DetachChild(model.get());
            if (model->parent) continue;
            model->local = grip;
            to->AttachChild(model.get(), true);
            if (!model->parent) {
                model->local = prior;
                from->AttachChild(model.get(), true);
            }
            RE::NiUpdateData dirty{};
            dirty.flags = RE::NiUpdateData::Flag::kDirty;
            model->Update(dirty);
        }
    }
}
void retire(Player& p, Proxy& proxy) {
    if (auto* manager = RE::ActorEquipManager::GetSingleton()) {
        for (bool left : {true, false}) if (p.GetEquippedObject(left) == proxy.item)
            manager->UnequipObject(&p, proxy.item, nullptr, 1, proxy.item->GetEquipSlot(), false, false, false, true);
    }
    if (p.GetEquippedObject(true) == proxy.item || p.GetEquippedObject(false) == proxy.item) return;
    const auto quantity = count(p, proxy.item);
    if (quantity > 0) p.RemoveItem(proxy.item, quantity, RE::ITEM_REMOVE_REASON::kRemove, nullptr, nullptr);
    proxy.original = 0;
}
void BS_CALL update(void*, std::uint64_t scope) noexcept {
    try {
        auto* p = Player::GetSingleton();
        if (!p) return;
        const bool changed = scope != generation;
        const auto now = Clock::now();
        if (!changed && now < nextAudit) return mountDrawn(*p);
        nextAudit = now + std::chrono::milliseconds(250);
        for (std::size_t i = 0; i < proxies.size(); ++i) {
            auto& proxy = proxies[i];
            if (!proxy.item || (!changed && !proxy.original)) continue;
            const bool left = (i & 1) != 0;
            auto* item = proxy.original ? base(proxy.original) : nullptr;
            if (!item || p->GetEquippedObject(left) != proxy.item) {
                retire(*p, proxy);
                continue;
            }
            const auto mode = evaluate(*p, *item, left);
            if (mode == Plan::Native || mode == Plan::Reject ||
                (changed && !restoreEquipped(*p,proxy,*item,left,mode)))
                retire(*p, proxy);
        }
        generation = scope;
        mountDrawn(*p);
    } catch (...) { spdlog::error("Either Hand audit failed"); }
}
void revert(SKSE::SerializationInterface*) noexcept {
    generation = 0;
    for (auto& proxy : proxies) proxy.original = 0;
}
void save(SKSE::SerializationInterface* api) noexcept {
    std::array<Id, 4> ids{};
    for (std::size_t i = 0; i < ids.size(); ++i) ids[i] = proxies[i].original;
    if (api) api->WriteRecord(kSave, 1, ids.data(), sizeof(ids));
}
void load(SKSE::SerializationInterface* api) noexcept {
    revert(nullptr);
    if (!api) return;
    Id type{}, version{}, size{};
    bool seen{};
    std::array<Id, 4> ids{};
    while (api->GetNextRecordInfo(type, version, size)) {
        if (type != kSave) continue;
        if (seen || version != 1 || size != sizeof(ids) || api->ReadRecordData(ids.data(), size) != size) return;
        seen = true;
    }
    for (std::size_t i = 0; i < ids.size(); ++i) {
        Id mapped{};
        if (ids[i] && api->ResolveFormID(ids[i], mapped)) proxies[i].original = mapped;
    }
}
void message(SKSE::MessagingInterface::Message* m) noexcept {
    if (!m || m->type != SKSE::MessagingInterface::kDataLoaded) return;
    try {
        const auto* service = body_slots::FindPlayerService();
        auto* data = RE::TESDataHandler::GetSingleton();
        if (!service || !data) { spdlog::error("Missing VRIF player service"); return; }
        for (unsigned i = 0; i < proxies.size(); ++i) {
            auto& proxy = proxies[i];
            proxy.item = data->LookupForm<Weapon>(0x800+i, kPlugin);
            proxy.model = data->LookupForm<RE::TESObjectSTAT>(0x804+i, kPlugin);
            if (!proxy.item || !proxy.model || !proxy.item->GetEquipSlot() ||
                proxy.item->GetEquipSlot()->GetFormID() != (0x13F42 + (i & 1))) {
                spdlog::error("Missing or incompatible EitherHand.esp");
                return;
            }
        }
        body_slots::PlayerEquipment spec{sizeof(spec), 0, nullptr, prepare, resolve, update};
        installed = service->RegisterEquipment(&spec) == body_slots::Status::Ok;
        spdlog::info("Either Hand adapter enabled: {}", installed);
    } catch (...) { spdlog::error("Either Hand registration failed"); }
}
} // namespace
} // namespace either_hand

extern "C" __declspec(dllexport) std::uint32_t BS_CALL EitherHand_Original(std::uint32_t form) noexcept {
    return either_hand::installed ? either_hand::original(form) : 0;
}
extern "C" __declspec(dllexport) bool SKSEAPI SKSEPlugin_Query(const SKSE::QueryInterface* skse, SKSE::PluginInfo* info) {
    if (!info) return false;
    info->infoVersion = SKSE::PluginInfo::kVersion;
    info->name = "EitherHand";
    info->version = 100;
    // SKSEVR packs MAKE_EXE_VR_VERSION with sub=1, even on 1.4.15.0.
    return skse && !skse->IsEditor() && skse->RuntimeVersion() == REL::Version{1, 4, 15, 1};
}
extern "C" __declspec(dllexport) bool SKSEAPI SKSEPlugin_Load(const SKSE::LoadInterface* skse) {
    using namespace either_hand;
    if (!skse) return false;
    SKSE::Init(skse);
    if (auto path = SKSE::log::log_directory()) {
        *path /= "EitherHand.log";
        auto sink = std::make_shared<spdlog::sinks::basic_file_sink_mt>(path->string(), true);
        auto logger = std::make_shared<spdlog::logger>("EitherHand", std::move(sink));
        logger->flush_on(spdlog::level::info);
        spdlog::set_default_logger(std::move(logger));
    }
    auto* serialization = SKSE::GetSerializationInterface();
    const auto* messages = SKSE::GetMessagingInterface();
    if (!serialization || !messages) return false;
    serialization->SetUniqueID(0x444E4845);
    serialization->SetSaveCallback(save);
    serialization->SetLoadCallback(load);
    serialization->SetRevertCallback(revert);
    return messages->RegisterListener("SKSE", message);
}
