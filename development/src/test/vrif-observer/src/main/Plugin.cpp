#include "AutotestPlugin.h"
#include "../../../../../include/body_slots_client.h"
#include "../../../../../include/body_slots_stock_grab_api.h"
#include <array>
#include <cstring>
#include <string>
#include <string_view>

namespace {
using namespace body_slots;
using namespace autotest::plugin;
using Id = std::uint32_t;
template<class T> T lookup(const wchar_t* module, const char* symbol) {
    const auto handle = GetModuleHandleW(module);
    return handle ? reinterpret_cast<T>(GetProcAddress(handle, symbol)) : nullptr;
}
Json identity(StockGrabIdentity object) {
    if (!object.referenceHandle) return nullptr;
    return {{"handle",object.referenceHandle},{"refFormId",object.referenceFormId},{"baseFormId",object.baseFormId}};
}
Json point(const RE::NiPoint3& p) {
    return {p.x,p.y,p.z};
}
Json inspectNode(RE::NiAVObject* node) {
    if (!node) return nullptr;
    auto describe = [](const RE::NiAVObject* object) {
        return object && object->name.c_str() ? object->name.c_str() : "";
    };
    const auto& m=node->world.rotate.entry;
    return {{"name",describe(node)},{"parent",describe(node->parent)},
            {"position",point(node->world.translate)},{"scale",node->world.scale},
            {"matrix",{m[0][0],m[0][1],m[0][2],m[1][0],m[1][1],m[1][2],m[2][0],m[2][1],m[2][2]}},
            {"hidden",node->GetAppCulled()},{"radius",node->worldBound.radius},
            {"center",point(node->worldBound.center)}};
}
void inspectEquipment(Json& out, RE::PlayerCharacter& player) {
    // A correct equip form does not establish which hand the engine drew.
    // Inspect only current biped attachments and the two hand sockets.
    out["drawn"] = player.AsActorState()->IsWeaponDrawn();
    for (bool first : {false,true}) {
        const auto& biped = player.GetBiped(first);
        if (!biped || !biped->root) continue;
        auto& model = out["bipeds"][first?"first":"third"];
        model["parts"] = Json::array();
        for (Id i=0;i<RE::BIPED_OBJECTS::kTotal;++i) {
            const auto& part = biped->objects[i];
            if (!part.item || !(part.item->Is(RE::FormType::Weapon) ||
                (part.item->Is(RE::FormType::Armor) && part.item->As<RE::TESObjectARMO>()->IsShield()))) continue;
            model["parts"].push_back({{"slot",i},{"form",part.item->GetFormID()},
                                     {"node",inspectNode(part.partClone.get())}});
        }
        for (const char* key : {"WEAPON","SHIELD","NPC R Hand [RHnd]","NPC L Hand [LHnd]"}) {
            auto* node=biped->root->GetObjectByName(RE::BSFixedString(key));
            model[key]=inspectNode(node);
            // Retired equipment must leave the hand even when the actor has
            // stopped reporting it. Keep direct attachment names as evidence.
            if (!node || !node->AsNode() || std::string_view(key).starts_with("NPC ")) continue;
            auto& attached=model["attachments"][key]=Json::array();
            for (const auto& child : node->AsNode()->GetChildren()) {
                if (!child || child->name.empty()) continue;
                attached.push_back(child->name.c_str());
            }
        }
    }
}
void inspectScene(Json& out) {
    auto* player = RE::PlayerCharacter::GetSingleton();
    if (player && (player->GetEquippedObject(false) || player->GetEquippedObject(true) ||
                   GetModuleHandleW(L"EitherHand.dll")))
        inspectEquipment(out,*player);
    // Independent scene transform for the two default belt slots. The slots
    // move with this bone even if the character stays in the same cell.
    auto* body = player ? player->Get3D(false) : nullptr;
    out["pelvis"] = inspectNode(body ? body->GetObjectByName(RE::BSFixedString("NPC Pelvis [Pelv]")) : nullptr);
    auto* tracking = player ? player->GetVRNodeData() : nullptr;
    if (tracking && tracking->HmdNode) {
        const auto& head = tracking->HmdNode->world;
        out["head"] = point(head.translate);
        out["forward"] = {head.rotate.entry[0][1],head.rotate.entry[1][1],head.rotate.entry[2][1]};
    }
    auto* cell = player ? player->GetParentCell() : nullptr;
    auto* loaded = cell && cell->IsAttached() ? cell->GetRuntimeData().loadedData : nullptr;
    auto* root = loaded ? loaded->cell3D.get() : nullptr;
    out["sceneLoaded"] = root != nullptr;
    auto& rows = out["presentations"] = Json::array();
    if (!root) return;
    constexpr std::string_view prefix{"VRIF.Player."};
    for (const auto& node : root->GetChildren()) {
        if (!node || !node->name.c_str()) continue;
        std::string_view name(node->name.c_str());
        if (!name.starts_with(prefix)) continue;
        rows.push_back({{"instance",std::string(name.substr(prefix.size()))},
            {"position",point(node->world.translate)},{"center",point(node->worldBound.center)},
            {"radius",node->worldBound.radius},{"hidden",node->GetAppCulled()}});
        auto& roots=rows.back()["models"]=Json::array();
        if (auto* wrapper=node->AsNode()) for (const auto& child : wrapper->GetChildren()) {
            if (!child) continue;
            roots.push_back({{"local",point(child->local.translate)},{"world",point(child->world.translate)},
                             {"hidden",child->GetAppCulled()},{"physics",bool(child->collisionObject)}});
        }
    }
}
void inspectReceipts(Json& out, const PlayerView& frame) {
    auto copy = FindPlayerReceipts();
    PlayerReceipts receipts{sizeof(PlayerReceipts),kPlayerReceiptsVersion};
    const bool coherent = copy && copy(&receipts)==Status::Ok && receipts.generation==frame.generation &&
                          receipts.epoch==frame.epoch && receipts.frame==frame.frame;
    out["receiptsCoherent"]=coherent;
    if (!coherent) return;
    for (unsigned i=0;i<2;++i) {
        const auto& r=receipts.hands[i];
        const auto& e=r.event;
        out["receipts"][i ? "right" : "left"]={
            {"sequence",e.sequence},{"operation",r.operation},{"action",static_cast<Id>(e.action)},
            {"outcome",static_cast<Id>(e.outcome)},{"reason",static_cast<Id>(r.reason)},{"heldBy",r.heldBy},
            {"physicalHand",e.physicalHand},{"instance",e.instance},{"base",e.base},{"reference",e.reference},
            {"handle",r.referenceHandle},{"frame",e.frame},{"epoch",e.epoch},{"generation",e.generation}};
    }
}
struct VRIFObserver {
    static const char* Read(Json& out, const ActorView& view) {
        if (view.actor.GetFormID() != 0x14) return "player_required";
        const auto* api = FindPlayerService();
        if (!api) return "player_service_missing";
        PlayerView current{sizeof(PlayerView),1};
        std::array<PlayerSlotState,kMaxPlayerSlots> slots{};
        const auto status = api->CopyState(slots.data(),kMaxPlayerSlots,&current);
        out["serviceStatus"] = static_cast<Id>(status);
        out["slotCount"] = current.count;
        out["vrifEpoch"] = current.epoch;
        out["vrifFrame"] = current.frame;
        out["vrifGeneration"] = current.generation;
        out["eventSequence"] = current.latest.sequence;
        inspectReceipts(out,current);
        auto& e = current.latest;
        out["lastAction"] = {{"action",static_cast<Id>(e.action)},{"outcome",static_cast<Id>(e.outcome)},
            {"physicalHand",e.physicalHand},{"instance",e.instance},{"base",e.base},{"reference",e.reference},
            {"frame",e.frame},{"epoch",e.epoch},{"generation",e.generation}};
        if (e.action==PlayerAction::StoreWorld && e.outcome==PlayerOutcome::Rejected && e.reference) {
            // No inventory gain alone cannot establish that the rejected bottle survived.
            auto* ref=RE::TESForm::LookupByID<RE::TESObjectREFR>(e.reference);
            if (ref && ref->GetBaseObject()) {
                out["rejectedWorld"]={{"refFormId",ref->GetFormID()},{"handle",ref->GetHandle().native_handle()},
                    {"baseFormId",ref->GetBaseObject()->GetFormID()},{"loaded",ref->Is3DLoaded()},
                    {"disabled",ref->IsDisabled()},{"deleted",ref->IsDeleted()}};
            }
        }
        Id available{};
        // These fixtures use a single unambiguous zone per hand. Slot order
        // changes when a consumer is enabled. Never infer contact by index.
        std::array<std::string, 2> contact{};
        auto& rows = out["slots"] = Json::array();
        for (Id i=0; status == Status::Ok && i<current.count && i<slots.size(); ++i) {
            auto& s = slots[i];
            available += s.available;
            if (s.available) for (Id h=0; h<2; ++h) {
                if (!(s.insideHands & (1u << h))) continue;
                contact[h] = contact[h].empty() ? std::string(s.provider) + "/" + s.key : "multiple";
            }
            rows.push_back({{"provider",s.provider},{"id",s.key},{"instance",s.instance},{"available",bool(s.available)},
                {"insideHands",s.insideHands},{"assignment",s.assignment},{"radius",s.radius},
                {"presentation",static_cast<Id>(s.presentation)},
                {"center",{s.center[0],s.center[1],s.center[2]}}});
        }
        out["availableSlots"] = available;
        out["contact"] = {{"left",contact[0]}, {"right",contact[1]}};
        const auto bp = lookup<Id (BS_CALL*)()>(L"BodyPouches.dll","BodyPouches2_GetFlags");
        const auto original = lookup<Id (BS_CALL*)(Id)>(L"EitherHand.dll","EitherHand_Original");
        out["pouchFlags"] = bp ? bp() : 0;
        out["eitherHand"] = original && original(0x14)==0x14;
        auto* data = RE::TESDataHandler::GetSingleton();
        auto* armor = data ? data->LookupForm<RE::TESObjectARMO>(0x803,"BodyPouches.esp") : nullptr;
        out["pouchForm"] = armor ? armor->GetFormID() : 0;
        if (armor) {
            // Check the resolved COBJ in the running load order. This does
            // not open a workbench or grant the created item.
            auto* recipe=data->LookupForm<RE::BGSConstructibleObject>(0x804,"BodyPouches.esp");
            auto& observed=out["pouchRecipe"]=nullptr;
            if (recipe && recipe->createdItem && recipe->benchKeyword) {
                const auto& items=recipe->requiredItems;
                observed={{"output",recipe->createdItem->GetFormID()},{"quantity",recipe->data.numConstructed},
                    {"workbench",recipe->benchKeyword->GetFormID()},{"slotMask",armor->GetSlotMask().underlying()},
                    {"conditions",recipe->conditions.head!=nullptr},{"required",items.numContainerObjects}};
                auto& inputs=observed["ingredients"]=Json::array();
                if (items.containerObjects && items.numContainerObjects==2) for (Id i=0; i<2; ++i) {
                    const auto* entry=items.containerObjects[i];
                    if (entry && entry->obj)
                        inputs.push_back({{"id",entry->obj->GetFormID()},{"quantity",entry->count}});
                }
            }
        }
        out["pouchWorn"] = armor && view.actor.GetWornArmor(armor->GetFormID(),true);
        std::array<RE::TESObjectWEAP*,4> gear{};
        if (data && original) for (Id i=0; i<gear.size(); ++i)
            gear[i] = data->LookupForm<RE::TESObjectWEAP>(0x800+i,"EitherHand.esp");
        for (bool left : {true,false}) {
            auto* equipped = view.actor.GetEquippedObject(left);
            Id form = equipped ? equipped->GetFormID() : 0;
            const auto* hand = left?"left":"right";
            const auto source = original ? original(form) : form;
            out["equipment"][hand] = form;
            out["sourceEquipment"][hand] = source;
            auto& proof = out["privateEquipment"][hand] = nullptr;
            if (!equipped) continue;
            for (Id i=0; i<gear.size(); ++i) if (equipped==gear[i]) {
                auto* item = source ? RE::TESForm::LookupByID(source) : nullptr;
                auto* weapon = item ? item->As<RE::TESObjectWEAP>() : nullptr;
                auto* shield = item ? item->As<RE::TESObjectARMO>() : nullptr;
                auto* actual = gear[i]->GetModel();
                auto* expected = weapon ? weapon->GetModel() : shield ? shield->worldModels[0].GetModel() : nullptr;
                if ((!expected || !*expected) && shield) expected = shield->worldModels[1].GetModel();
                proof = {{"localId",0x800+i},{"modelMatches",actual && expected && *actual && !_stricmp(actual,expected)},
                         {"damageMatches",gear[i]->attackDamage==(weapon?weapon->attackDamage:1)},
                         {"handSlot",gear[i]->GetEquipSlot()?gear[i]->GetEquipSlot()->GetFormID():0},
                         {"hidden",!gear[i]->GetPlayable()}};
            }
        }
        auto* setting = RE::GetINISetting("bLeftHandedMode:VRInput");
        out["leftHanded"] = setting ? Json(setting->GetBool()) : Json(nullptr);
        out["sneaking"] = view.actor.AsActorState()->IsSneaking();
        out["actorZ"] = view.actor.GetPosition().z;
        inspectScene(out);
        const auto query = lookup<QueryStockGrabInterface>(L"BodySlots.dll","BodySlots_QueryStockGrabInterface");
        const auto* grab = query ? query(1,sizeof(StockGrabApi)) : nullptr;
        StockGrabFrame frame{sizeof(StockGrabFrame),1};
        const auto copied = grab ? grab->CopyFrame(&frame) : Status::Unavailable;
        out["grabStatus"] = static_cast<Id>(copied);
        if (copied == Status::Ok) {
            out["sameFrame"] = current.frame == frame.frame && current.epoch == frame.epoch;
            out["eventsComplete"] = bool(frame.eventsComplete);
            out["events"] = Json::array();
            for (Id hand=0; hand<2; ++hand) {
                const auto& h=frame.hands[hand];
                out["hands"][hand?"right":"left"]={{"device",h.device},{"poseValid",bool(h.poseValid)},
                    {"grip",bool(h.gripDown)},{"trigger",bool(h.triggerDown)},{"holding",bool(h.holding)},
                    {"canGrab",bool(h.canGrab)},{"held",identity(h.held)},{"position",{h.position[0],h.position[1],h.position[2]}}};
            }
            for (Id i=0; i<frame.eventCount && i<kMaxStockGrabEvents; ++i) {
                const auto& event=frame.events[i];
                out["events"].push_back({{"kind",static_cast<Id>(event.kind)},{"physicalHand",event.physicalHand},
                    {"object",identity(event.object)}});
            }
        }
        // Independent engine inventory counts for fixed vanilla fixtures and the last interaction.
        auto inventory=view.actor.GetInventoryCounts([&](RE::TESBoundObject& entry) {
            auto form=entry.GetFormID();
            return form==e.base || form==0x12eb7 || form==0x1359d || form==0x13980 || form==0x13981 || form==0x12eb6 ||
                (armor && &entry==armor) || entry.Is(RE::FormType::AlchemyItem) ||
                std::any_of(gear.begin(),gear.end(),[&](auto* proxy){return &entry==proxy;});
        });
        out["counts"]=Json::object();
        int privateCount{};
        for (auto& [base,count]:inventory) if (base && count>0) {
            out["counts"][std::to_string(base->GetFormID())]=count;
            for (auto* proxy:gear) if (base==proxy) privateCount+=count;
        }
        out["privateCount"]=privateCount;
        return nullptr;
    }
};
}
AUTOTEST_PLUGIN(VRIFObserver)
