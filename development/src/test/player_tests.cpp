#include "player/backend.h"
#include "player/service.h"
#include "player/gestures.h"
#include "player/native_grip.h"
#include "player/withdraw.h"
#include "player/config.h"
#include "instances.h"
#include "runtime.h"
#include "higgs_stock_grab.h"
#include <cstdio>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

using namespace body_slots;
using namespace body_slots::player;
using namespace body_slots::detail;
extern "C" const PlayerApi* BS_CALL BodySlots_QueryPlayerInterface(std::uint32_t, std::uint32_t) noexcept;
extern "C" const PlayerInputApi* BS_CALL BodySlots_QueryPlayerInputInterface(std::uint32_t, std::uint32_t) noexcept;
extern "C" Status BS_CALL BodySlots_CopyPlayerReceipts(PlayerReceipts*) noexcept;
extern "C" const Api* BS_CALL BodySlots_QueryInterface(std::uint32_t, std::uint32_t) noexcept;
static int checks{};
#define CHECK(x) do { ++checks; if (!(x)) throw std::runtime_error("line " + std::to_string(__LINE__) + " " #x); } while(false)

namespace fixture {
StockGrabFrame frame{sizeof(StockGrabFrame), 1, 0, 1, 1};
StockGrabIdentity potion{13, 51, 22};
StockGrabIdentity dispensed{41, 61, 22};
StockGrabIdentity second{42, 62, 22};
int potions=-1;
unsigned weaponCopies=1, lastNotice{};
std::chrono::steady_clock::time_point stamp{};
unsigned equipped[2]{}, selected{}, calls{}, requests{}, removals{}, stores{};
bool native{}, worn{true}, consent{true}, active{true};
bool defaultBag{}, worldReady{true}, leftHanded{};
unsigned blocked{}, lateClaim{};
StockGrabDispatch receipt{StockGrabDispatch::Submitted};
std::array<PlayerSlotState, kMaxPlayerSlots> output{};
PlayerView view{sizeof(PlayerView), 1};
const PlayerApi* api{};
std::uint64_t reader{};
std::vector<RuntimeRecord> runtime(kMaxInstances);
std::vector<AnchorSample> anchors;
Status BS_CALL copy(StockGrabFrame* out) { *out = frame; return Status::Ok; }
Status BS_CALL request(const StockGrabRequest* r, unsigned armor) {
    if ((r->object != dispensed && r->object != second) || !r->physicalHand || (armor && !worn)) return Status::InvalidArgument;
    requests++;
    return Status::Ok;
}
Status BS_CALL dispatch(const StockGrabRequest*, StockGrabDispatch* out) { *out = receipt; return Status::Ok; }
Status BS_CALL validate(std::uint64_t, std::uint64_t, unsigned form) { return form && worn ? Status::Ok : Status::Conflict; }
void rest() {
    frame.eventCount = 0;
    for (unsigned i = 0; i < 2; ++i) {
        frame.before[i] = frame.hands[i];
        frame.hands[i] = {};
        auto& h = frame.hands[i];
        h.device = i+5; h.canGrab = h.poseValid = 1;
        h.position[0] = i == 0 ? -13.f : 60.f;
        h.position[1] = 14.f;
    }
}
void push(bool inspect=true, unsigned ms=10) {
    RuntimeFrame f{};
    f.epoch = frame.epoch; f.frame = ++frame.frame; f.bodyGeneration = 1; f.timeSeconds = f.frame * 0.01;
    RuntimeView snapshot{sizeof(snapshot),1};
    CHECK(GetRuntimeApi().CopyRuntime(reader, runtime.data(), kMaxInstances, &snapshot) == Status::Ok);
    anchors.resize(snapshot.count);
    for (unsigned i=0; i<snapshot.count; ++i) {
        auto& a = anchors[i];
        a = {};
        a.instanceHandle = runtime[i].configured.instance.instanceHandle;
        a.valid = !runtime[i].binding.requiredEquipmentFormId || worn;
        a.anchorGeneration = 1;
        a.world.rotation[0] = a.world.rotation[4] = a.world.rotation[8] = a.world.scale = 1;
        // Normally position the bag over the left belt. For the stock
        // overlap case use the same pelvis transform for belt and BP2.
        if (!defaultBag && runtime[i].binding.requiredEquipmentFormId) {
            a.world.position[0]=-31; a.world.position[1]=14; a.world.position[2]=4;
        }
        if (!std::strcmp(runtime[i].configured.instance.effective.anchor, "NPC Spine2 [Spn2]")) a.world.position[2] = 40;
    }
    f.anchors = anchors.data(); f.anchorCount = snapshot.count;
    for (unsigned i=0; i<2; ++i) {
        auto& h = frame.hands[i];
        f.hands[i] = {i+1,h.poseValid,f.frame,{h.position[0],h.position[1],h.position[2]}};
    }
    CHECK(UpdateRuntime(f) == Status::Ok);
    stamp+=std::chrono::milliseconds(ms);
    tick(stamp);
    if (inspect) CHECK(api->CopyState(output.data(), kMaxPlayerSlots, &view) == Status::Ok);
}
void idle() { rest(); push(); }
void press() { rest(); frame.hands[0].gripDown = 1; push(); }
void exit() { rest(); frame.hands[0].gripDown = 1; frame.hands[0].position[0] = -30; push(); }
void world(bool release, bool event=true, bool wrong=false) {
    rest();
    auto& h = frame.hands[0];
    if (!release) {
        h.gripDown=1; h.holding=1; h.held=potion;
    } else if (event) {
        frame.events[0] = {StockGrabEventKind::Dropped, Left, potion};
        if (wrong) frame.events[0].object.referenceHandle++;
        frame.eventCount = 1;
    }
    push();
}
PlayerSlotState row(const char* key) {
    for (unsigned j=0; j<view.count; ++j) if (!std::strcmp(output[j].key,key)) return output[j];
    throw std::runtime_error("slot not found");
}
PlayerReceipts receipts() {
    PlayerReceipts result{sizeof(PlayerReceipts),kPlayerReceiptsVersion};
    CHECK(BodySlots_CopyPlayerReceipts(&result)==Status::Ok);
    CHECK(result.frame==view.frame && result.generation==view.generation && result.epoch==view.epoch);
    return result;
}
} // namespace fixture
namespace body_slots::game {
const StockGrabApi* QueryStockGrabApi(std::uint32_t version, std::uint32_t size) noexcept {
    static const StockGrabApi3 fake{{{sizeof(fake),3,fixture::copy,nullptr},fixture::dispatch},fixture::copy,fixture::request,fixture::validate};
    return version == 3 && size == sizeof(fake) ? &fake.base.base : nullptr;
}
}
namespace body_slots::player::backend {
bool connect() { return true; }
bool russianGame() { return false; }
bool active() { return fixture::active; }
bool nativeAction(Id side) { return side == Left && fixture::native; }
Id reservedHands() {
    if (fixture::lateClaim && !--fixture::lateClaim) fixture::blocked=Left;
    return fixture::blocked;
}
void pulse(Id,unsigned) {}
void notice(const char*,std::string_view,Id base) {fixture::lastNotice=base;}
void log(std::string_view m) { std::fprintf(stderr,"%.*s\n",int(m.size()),m.data()); }
Id category(Id id) { return (id == 22 || id == 23) ? Potion : (id == 10 || id == 11 || id==12) ? Weapon : 0u; }
bool usesBoth(Id id) { return id==12; }
Id copies(Id id) {
    if (id==22) return fixture::potions<0 ? 1u : static_cast<Id>(fixture::potions);
    return id ? fixture::weaponCopies : 0;
}
Id equipped(Id side) { return fixture::equipped[side-1]; }
bool offhand(Id side) { return side == (fixture::leftHanded ? Right : Left); }
std::vector<PlayerStock> choices(Id mask) {
    CHECK(mask==Potion);
    return {{22,Potion,1}};
}
void stock(std::span<Preview> items) {
    for (auto& item : items) {
        item.count = 1;
        std::strcpy(item.model, "Weapons/test.nif");
    }
}
bool take(const StockGrabIdentity& obj,const float*) {
    fixture::calls++;
    return fixture::consent && (obj==fixture::potion || obj==StockGrabIdentity{14,52,10});
}
bool stow(Id side,Id id) { if (equipped(side)!=id) return false; fixture::equipped[side-1]=0; return true; }
bool equip(Id side,Id id) { fixture::equipped[side-1]=id; return true; }
StockGrabIdentity drop(Id,const float*) {
    fixture::removals++;
    if (!fixture::potions) return {};
    if (fixture::potions>0 && --fixture::potions==1) return fixture::second;
    return fixture::dispensed;
}
bool ready(const StockGrabIdentity&,const float*) { return fixture::worldReady; }
}
void configTests() {
    const auto slot = R"({"id":"a","position":[1,2,3],"rotation":[0,0,90],"anchor":"Pelvis","radius":3})";
    auto parse = [](std::string spec) {return ParseSettings("{\"version\":1,\"slots\":[" + spec + "]}");};
    auto a=parse(slot);
    CHECK(a.slots.size()==1);
    CHECK(std::abs(a.slots[0].definition.rotation[1]+1.f)<0.0001f);
    CHECK(a.slots[0].definition.contentMask==AllContent && a.slots[0].definition.handMask==Both);
    CHECK(parse("").slots.empty());
    for (auto invalid : std::vector<std::string>{
        std::string(slot)+","+slot,
        R"({"id":"a","id":"b","position":[1,2,3],"anchor":"P","radius":3})",
        R"({"id":"a","position":[1,2,3],"anchor":"P","radius":0})",
        R"({"id":"a","position":[1,2,301],"anchor":"P","radius":3})",
        R"({"id":"a","position":[1,2,3],"anchor":"P","radius":3,"hand":"either"})",
        R"({"id":"a","position":[1,2,3],"anchor":"P","radius":3,"accepts":["potion","potion"]})",
        R"({"id":"a","position":[1,2,3],"anchor":"P","radius":3,"accepts":[]})",
        R"({"id":"a:b","position":[1,2,3],"anchor":"P","radius":3})",
        R"({"id":"a","position":[1,2,3],"anchor":"P","radius":3,"label":"\u0000"})"}) {
        bool rejected{};
        try { (void)parse(invalid); } catch (...) {rejected=true;}
        CHECK(rejected);
    }
}
void gestureTests() {
    using A = PlayerAction;
    auto s=ParseSettings(R"({"version":1,"slots":[{"id":"a","position":[0,0,0],"anchor":"P","radius":3}]})").slots.at(0);
    RuntimeRecord r{};
    r.configured.instance.effective=s.definition;
    r.bodyGeneration=r.anchorGeneration=r.configured.instance.instanceHandle=1;
    r.insideHands=Left;
    std::array<Target,1> targets{{{&s,&r}}};
    StockGrabFrame f{sizeof(f),1,0,1,1};
    auto& h=f.hands[0];
    h.poseValid=h.device=1;
    Gesture g;
    auto sample=[&](double t,bool held, bool busy=false) {
        ++f.frame;
        f.before[0]=h; h.gripDown=held;
        return g.sample(f,Left,targets,t,5,busy).action;
    };
    CHECK(sample(0,false)==A::None);
    CHECK(sample(.01,true)==A::None);
    for(int i=1;i<15;++i) CHECK(sample(.01+i*.1,true)==A::None);
    CHECK(sample(1.54,true)==A::Moving);
    r.insideHands=0;
    CHECK(sample(1.6,false)==A::Move);
    r.insideHands=Left;
    sample(1.7,true);
    for(int i=1;i<=31;++i) sample(1.7+i*.1,true);
    CHECK(sample(4.9,false)==A::Clear);
    sample(5,true);
    ++r.anchorGeneration;
    r.insideHands=0;
    CHECK(sample(5.1,true)==A::None);
    r.insideHands=Left;
    sample(5.2,false); sample(5.3,true);
    CHECK(sample(5.4,false,true)==A::None);
    sample(5.5,false); sample(5.6,true);
    r.insideHands=0;
    CHECK(sample(6.5,true)==A::None);
    r.insideHands=Left;
    sample(6.6,false); sample(6.7,true);
    ++h.device;
    r.insideHands=0;
    CHECK(sample(6.8,true)==A::None);
    r.world.scale=2;
    r.world.rotation[1]=-1; r.world.rotation[3]=r.world.rotation[8]=1;
    float p[3]={0,14,0}, result[3]{};
    CHECK(relocate(r,p,result) && result[0]==7 && result[1]==0);
    r.world.scale=0;
    CHECK(!relocate(r,p,result));
}
void controllerTests() {
    NativeButton gate;
    CHECK(!gate.consumes(1,0));
    gate.update(1000,2,true,false,false,false);
    CHECK(gate.consumes(1,1000) && !gate.consumes(0,1001) && !gate.consumes(2,1001));
    CHECK(!gate.consumes(1,1100));
    gate.update(1200,2,true,true,true,true);
    CHECK(gate.consumes(1,1200));
    gate.update(1260,2,false,true,false,false);
    CHECK(gate.consumes(1,1270));
    gate.update(1290,2,false,false,false,false);
    CHECK(gate.consumes(1,1320) && !gate.consumes(1,1360));
    gate.update(1330,2,false,true,true,false);
    CHECK(!gate.consumes(1,1330));
    gate.update(1340,2,true,true,false,false);
    CHECK(!gate.consumes(1,1340));
    gate.update(1400,2,true,false,false,false);
    gate.update(1410,3,false,true,false,false);
    CHECK(!gate.consumes(1,1410) && !gate.consumes(2,1410));
    gate.update(1440,3,true,true,true,true);
    gate.reset();
    CHECK(!gate.consumes(2,1440));
    for (unsigned id : {0u,65u,0xFFFFFFFFu}) {
        gate.update(1500,id,true,true,true,true);
        CHECK(!gate.consumes(id-1,1500));
    }
}
void serviceDiscoveryTests() {
    const auto* service = BodySlots_QueryPlayerInterface(kPlayerApiVersion, sizeof(PlayerApi));
    CHECK(!IsCompletePlayerApi(nullptr));
    CHECK(IsCompletePlayerApi(service));
    for (unsigned mask = 1; mask < 32; ++mask) {
        auto partial = *service;
        if (mask & 1) partial.RegisterSlot = nullptr;
        if (mask & 2) partial.RegisterEquipment = nullptr;
        if (mask & 4) partial.CopyState = nullptr;
        if (mask & 8) ++partial.version;
        if (mask & 16) --partial.structSize;
        CHECK(!IsCompletePlayerApi(&partial));
    }
}
void serviceTests() {
    using namespace fixture;
    api=BodySlots_QueryPlayerInterface(1,sizeof(PlayerApi));
    CHECK(api && !BodySlots_QueryPlayerInterface(2,sizeof(PlayerApi)) && !BodySlots_QueryPlayerInterface(1,sizeof(PlayerApi)-1));
    CHECK(api->RegisterEquipment(nullptr)==Status::InvalidArgument);
    CHECK(api->CopyState(nullptr,0,&view)==Status::Unavailable);
    CHECK(BodySlots_QueryInterface(1,sizeof(Api))->RegisterObserver(&reader)==Status::Ok);
    PlayerSlot pouch=ParseSettings(R"({"version":1,"slots":[{"id":"bag","position":[18,0,-20],"regionCenter":[0,0,16],"anchor":"NPC Pelvis [Pelv]","radius":9,"accepts":["potion"]}]})").slots.at(0);
    pouch.requiredArmor=7;
    pouch.priority=10;
    pouch.Accept=[](void*,unsigned form){return form==22;};
    pouch.Choose=[](void*, const PlayerStock* r, unsigned n){
        CHECK(n==1 && r[0].base==22 && r[0].count==1 && r[0].category==Potion);
        return selected;
    };
    pouch.Clear=[](void*){selected=0;};
    pouch.DidStore=[](void*,unsigned form){++stores;selected=form;};
    CHECK(api->RegisterSlot(&pouch)==Status::InvalidArgument);
    std::memset(pouch.definition.provider,0,64);
    std::strcpy(pouch.definition.provider,"test");
    std::strcpy(pouch.holder,"Plants\\CoinBagLarge.nif");
    CHECK(api->RegisterSlot(&pouch)==Status::Ok);
    CHECK(api->RegisterSlot(&pouch)==Status::Conflict);
    start();
    tick();
    CHECK(api->RegisterSlot(&pouch)==Status::Unavailable);
    idle(); idle();
    CHECK(view.count==5);
    CHECK(api->CopyState(nullptr,0,&view)==Status::BufferTooSmall && view.count==5);
    CHECK(row("bag").available && row("waist.left").insideHands==Left);
    CHECK(row("waist.left").presentation == PresentationState::None);
    const auto bag = std::find_if(runtime.begin(),runtime.end(),[](const auto& r) {
        return r.configured.instance.instanceHandle == row("bag").instance;
    });
    CHECK(bag != runtime.end() && bag->visual.holderModel[0]);
    const auto visual = bag->visualRevision, content = bag->contentVersion;
    for (auto status : {PresentationState::Failed, PresentationState::Ready}) {
        CHECK(ReportPresentation(row("bag").instance, visual, content, status) == Status::Ok);
        idle();
        CHECK(row("bag").presentation == status);
    }
    world(false); world(true,false);
    CHECK(calls==0);
    world(false); world(true,true,true);
    CHECK(calls==0);
    consent=false;
    world(false); world(true);
    CHECK(calls==1 && !selected && !stores && view.latest.outcome==PlayerOutcome::Unconfirmed);
    consent=true;
    // A different arm is busy. The exact held item and subsequent drop
    // on this arm are still eligible for potion storage.
    blocked=Right;
    world(false); world(true);
    blocked=0;
    CHECK(calls==2 && selected==22 && stores==1 && !row("waist.left").assignment);
    selected=99;
    press(); fixture::exit();
    CHECK(view.latest.outcome==PlayerOutcome::Rejected && removals==0);
    selected=22;
    blocked=Both;
    press(); fixture::exit(); idle();
    CHECK(removals==0 && requests==0);
    blocked=0;
    idle(); idle();
    press(); fixture::exit();
    CHECK(view.latest.outcome==PlayerOutcome::Waiting && removals==1);
    fixture::exit();
    CHECK(requests==1);
    fixture::exit(); fixture::exit();
    CHECK(requests==1 && removals==1);
    rest(); frame.hands[0].holding=frame.hands[0].gripDown=1;
    frame.hands[0].held=dispensed;
    frame.events[0]={StockGrabEventKind::Grabbed,Left,dispensed}; frame.eventCount=1;
    push();
    CHECK(view.latest.action==PlayerAction::Grab && view.latest.outcome==PlayerOutcome::Confirmed);
    idle(); idle(); press(); fixture::exit(); fixture::exit();
    receipt=StockGrabDispatch::NotSubmitted;
    fixture::exit();
    CHECK(removals==2 && requests==3);
    receipt=StockGrabDispatch::Submitted;
    idle();
    // An in-flight request and a button release cannot prove a world drop.
    CHECK(view.latest.outcome==PlayerOutcome::Unconfirmed);
    // A different mod takes the hand after the item is in the world but
    // before a first physical grab can be sent. Do not submit or re-drop it.
    idle(); idle(); press(); fixture::exit();
    CHECK(view.latest.outcome==PlayerOutcome::Waiting && removals==3);
    blocked=Left; fixture::exit();
    CHECK(view.latest.outcome==PlayerOutcome::Unconfirmed && requests==3);
    blocked=0; fixture::exit(); idle();
    CHECK(removals==3 && requests==3);
    worn=false;
    idle(); idle();
    CHECK(!row("bag").available);
    CHECK(row("bag").presentation == PresentationState::None);
    equipped[0]=10;
    const auto beforeClaim=view.latest.sequence;
    blocked=Left;
    press(); idle();
    CHECK(equipped[0]==10 && view.latest.sequence==beforeClaim && row("waist.left").insideHands==Left);
    blocked=0;
    idle(); press();
    blocked=Both;
    idle();
    CHECK(equipped[0]==10 && view.latest.sequence==beforeClaim);
    blocked=0;
    idle(); press();
    lateClaim=2; // clear at sampling, claimed on the final dispatch check
    idle();
    CHECK(equipped[0]==10 && view.latest.sequence==beforeClaim+1 && receipts().hands[0].reason==PlayerReason::Busy);
    blocked=Right; idle();
    press(); idle();
    CHECK(equipped[0]==0 && row("waist.left").assignment==10);
    const auto stowed=view.latest.sequence;
    blocked=Left;
    press(); fixture::exit();
    blocked=0;
    fixture::exit(); idle(); idle();
    CHECK(equipped[0]==0 && view.latest.sequence==stowed);
    press(); blocked=Left;
    fixture::exit(); blocked=0;
    fixture::exit(); idle(); idle();
    CHECK(equipped[0]==0 && view.latest.sequence==stowed);
    press();
    CHECK(std::any_of(runtime.begin(),runtime.end(),[](auto& r){ return r.contentIdentity==10 && MayDisplayPreview(r); }));
    CHECK(row("waist.left").presentation == PresentationState::Pending);
    fixture::exit();
    CHECK(equipped[0]==10);
    idle();
    CHECK(std::none_of(runtime.begin(),runtime.end(),[](auto& r){ return r.contentIdentity==10 && MayDisplayPreview(r); }));
    CHECK(row("waist.left").presentation == PresentationState::None);
    native=true;
    press(); idle();
    CHECK(equipped[0]==10);
    native=false;
    idle(); press();
    active=false;
    rest(); push(false);
    CHECK(api->CopyState(nullptr,0,&view)==Status::Unavailable);
    active=true;
    idle();
    CHECK(equipped[0]==10);
    const auto saved=save();
    CHECK(saved.size()==1 && saved[0].base==10);
    reset(); CHECK(ResetSaveScope()==Status::Ok);
    CHECK(save().empty());
    restore(saved);
    tick(); idle(); idle();
    CHECK(row("waist.left").assignment==10 && row("waist.left").available);
}
namespace fixture {
void overlap(bool pressed, const StockGrabIdentity& held={}, const StockGrabIdentity& released={}) {
    rest();
    auto& h=frame.hands[1];
    h.position[0]=15.5f; h.position[1]=7; h.position[2]=-2;
    h.gripDown=pressed;
    if (held.referenceHandle) {h.holding=1; h.held=held;}
    if (released.referenceHandle) {
        frame.events[0]={StockGrabEventKind::Dropped,Right,released};
        frame.eventCount=1;
    }
    push();
}
}
void overlapTests() {
    using namespace fixture;
    defaultBag=true; worn=true; blocked=0;
    equipped[0]=0; equipped[1]=11; selected=22;
    overlap(false); overlap(false);
    CHECK(row("bag").insideHands==Right && row("waist.right").insideHands==Right);
    const auto before=stores;
    overlap(true); overlap(false);
    CHECK(equipped[1]==0 && row("waist.right").assignment==11);
    CHECK(view.latest.instance==row("waist.right").instance && view.latest.outcome==PlayerOutcome::Confirmed);
    CHECK(selected==22 && stores==before);
    // Item changed after press. Never stow the replacement into the armed slot.
    equipped[1]=11; overlap(true); equipped[1]=10; overlap(false);
    CHECK(equipped[1]==10 && row("waist.right").assignment==11);
    equipped[1]=0;
    const StockGrabIdentity sword{14,52,10};
    overlap(true,sword); overlap(false,{},sword);
    CHECK(row("waist.right").assignment==10 && stores==before);
    overlap(true,potion); overlap(false,{},potion);
    CHECK(view.latest.instance==row("bag").instance && stores==before+1);
    CHECK(row("waist.right").assignment==10);
    // Both masks admit potions, but this effect fails the bag's own filter.
    // A veto must not turn into a pickup through the second overlapping zone.
    const auto priorPickups=calls;
    const StockGrabIdentity wrongEffect{15,53,23};
    overlap(true,wrongEffect); overlap(false,{},wrongEffect);
    CHECK(view.latest.outcome==PlayerOutcome::Rejected && view.latest.instance==row("bag").instance);
    CHECK(calls==priorPickups && stores==before+1 && selected==22 && row("waist.right").assignment==10);
    // A pull or an edit is still aimed at the original high priority slot.
    equipped[1]=11; overlap(true);
    rest(); frame.hands[1].gripDown=1; push();
    CHECK(view.latest.instance==row("bag").instance && view.latest.outcome==PlayerOutcome::Waiting);
    CHECK(equipped[1]==11);
    idle(); idle(); worn=false; defaultBag=false;
}
void handoffTests() {
    using namespace fixture;
    worn=true; defaultBag=false; selected=22; blocked=0;
    PlayerReceipts invalid{};
    CHECK(BodySlots_CopyPlayerReceipts(&invalid)==Status::InvalidArgument);
    invalid.structSize=sizeof(invalid);
    CHECK(BodySlots_CopyPlayerReceipts(&invalid)==Status::InvalidArgument);
    invalid.version=kPlayerReceiptsVersion;
    auto startDraw=[] {
        const auto prior=removals;
        idle(); idle(); press(); fixture::exit();
        CHECK(view.latest.outcome==PlayerOutcome::Waiting && removals==prior+1);
        CHECK(receipts().hands[0].operation==view.latest.sequence);
        return view.latest.sequence;
    };
    auto otherGrab=[](bool event) {
        rest();
        frame.hands[0].gripDown=1;
        auto& other=frame.hands[1];
        other.held=dispensed;
        other.gripDown=other.holding=1;
        if (event) {
            frame.events[0]={StockGrabEventKind::Grabbed,Right,dispensed};
            frame.eventCount=1;
        }
        push();
    };
    const auto before=removals, sent=requests;
    const auto operation=startDraw(); fixture::exit(); otherGrab(true);
    CHECK(view.latest.physicalHand==Left && view.latest.outcome==PlayerOutcome::Unconfirmed);
    const auto result=receipts().hands[0];
    CHECK(result.operation==operation && result.event.sequence>operation && result.heldBy==Right);
    CHECK(result.reason==PlayerReason::OtherHand && result.referenceHandle==dispensed.referenceHandle);
    startDraw(); fixture::exit(); otherGrab(false);
    CHECK(view.latest.outcome==PlayerOutcome::Unconfirmed);
    CHECK(receipts().hands[0].heldBy==0);
    startDraw();
    for (int i=0;i<17;++i) fixture::exit();
    CHECK(view.latest.outcome==PlayerOutcome::Unconfirmed && requests==sent+3);
    CHECK(receipts().hands[0].reason==PlayerReason::Timeout);
    const auto pending=startDraw(); fixture::exit();
    active=false; rest(); push(false);
    CHECK(api->CopyState(nullptr,0,&view)==Status::Unavailable);
    CHECK(BodySlots_CopyPlayerReceipts(&invalid)==Status::Unavailable && !invalid.hands[0].operation);
    active=true; idle();
    CHECK(view.latest.action==PlayerAction::Cancel && view.latest.outcome==PlayerOutcome::Unconfirmed);
    const auto stop=receipts().hands[0];
    CHECK(stop.reason==PlayerReason::Interrupted && stop.operation==pending && stop.event.frame==0);
    const auto cancelled=view.latest.sequence;
    idle(); CHECK(view.latest.sequence==cancelled && requests==sent+4);
    startDraw(); worldReady=false; idle();
    CHECK(view.latest.outcome==PlayerOutcome::Unconfirmed);
    startDraw(); worldReady=true; idle();
    CHECK(view.latest.outcome==PlayerOutcome::ReleasedToWorld);
    CHECK(removals==before+6 && requests==sent+4);
    startDraw(); fixture::exit();
    receipt=static_cast<StockGrabDispatch>(9);
    fixture::exit();
    CHECK(receipts().hands[0].reason==PlayerReason::StaleEvidence && requests==sent+5);
    receipt=StockGrabDispatch::Submitted;
    startDraw(); fixture::exit();
    rest(); frame.hands[0].holding=frame.hands[0].gripDown=1;
    frame.hands[0].held=dispensed;
    frame.events[0]={StockGrabEventKind::Grabbed,Left,dispensed}; frame.eventCount=1;
    push();
    CHECK(receipts().hands[0].heldBy==Left && view.latest.outcome==PlayerOutcome::Confirmed);
    CHECK(removals==before+8 && requests==sent+6);
    // A changed controller mapping invalidates the pending operation even
    // when a later observation would otherwise match the original reference.
    const auto switchOperation=startDraw();
    leftHanded=true; fixture::exit();
    const auto switched=receipts().hands[0];
    CHECK(switched.operation==switchOperation && switched.reason==PlayerReason::Interrupted);
    CHECK(switched.event.action==PlayerAction::Cancel && switched.event.outcome==PlayerOutcome::Unconfirmed);
    otherGrab(true);
    CHECK(receipts().hands[0].event.sequence==switched.event.sequence && !receipts().hands[0].heldBy);
    leftHanded=false;
    const auto lostPose=startDraw();
    rest(); frame.hands[0].poseValid=0; push();
    const auto lost=receipts().hands[0];
    CHECK(lost.operation==lostPose && lost.event.outcome==PlayerOutcome::Unconfirmed);
    CHECK(lost.reason==PlayerReason::StaleEvidence && !lost.heldBy);
    CHECK(removals==before+10 && requests==sent+6);
    worn=false;
}
namespace fixture {
void pairFrame(unsigned grips, float xLeft=-13, float xRight=13) {
    rest();
    frame.hands[0].position[0]=xLeft;
    frame.hands[1].position[0]=xRight;
    frame.hands[0].gripDown=(grips & Left)!=0;
    frame.hands[1].gripDown=(grips & Right)!=0;
    push();
}
}
void twoHandTests() {
    using namespace fixture;
    worn=false; equipped[0]=10; equipped[1]=11;
    pairFrame(0); pairFrame(0); pairFrame(Both); pairFrame(0);
    CHECK(!equipped[0] && !equipped[1]);
    CHECK(row("waist.left").assignment==10 && row("waist.right").assignment==11);
    auto both=receipts();
    CHECK(both.hands[0].event.frame==view.frame && both.hands[1].event.frame==view.frame);
    CHECK(both.hands[0].event.outcome==PlayerOutcome::Confirmed && both.hands[1].event.outcome==PlayerOutcome::Confirmed);
    CHECK(both.hands[0].operation!=both.hands[1].operation);
    // A device can report one grip edge a frame later than its counterpart.
    // Neither order may swallow the second gesture.
    for(unsigned first:{Left,Right}) {
        equipped[0]=10; equipped[1]=11;
        pairFrame(Both);
        pairFrame(first);
        CHECK(equipped[first-1] && !equipped[2-first]);
        const auto earlier=receipts().hands[2-first];
        pairFrame(0);
        const auto later=receipts().hands[first-1];
        CHECK(!equipped[0] && !equipped[1]);
        CHECK(earlier.event.outcome==PlayerOutcome::Confirmed && later.event.outcome==PlayerOutcome::Confirmed);
        CHECK(earlier.event.frame+1==later.event.frame && earlier.operation!=later.operation);
    }
    pairFrame(Both); pairFrame(Both,-30,30);
    CHECK(equipped[0]==10 && equipped[1]==11);
    pairFrame(0); pairFrame(Both); lateClaim=2; pairFrame(0);
    CHECK(equipped[0]==10 && !equipped[1]);
    both=receipts();
    CHECK(both.hands[0].reason==PlayerReason::Busy && both.hands[1].event.outcome==PlayerOutcome::Confirmed);
    blocked=0; equipped[1]=11;
    pairFrame(0,-13,-13); pairFrame(Both,-13,-13); pairFrame(0,-13,-13);
    CHECK(!equipped[0] && equipped[1]==11 && row("waist.left").assignment==10);
    CHECK(receipts().hands[1].reason==PlayerReason::SlotConflict);
    // A single native two-handed weapon must not become two assignments.
    equipped[0]=equipped[1]=12;
    pairFrame(0); pairFrame(Both); pairFrame(0);
    CHECK(row("waist.left").assignment==12 && row("waist.right").assignment==11);
    CHECK(receipts().hands[1].reason==PlayerReason::EquipmentConflict);
    // The same base can represent one item or two independent copies.
    equipped[0]=equipped[1]=10;
    weaponCopies=2;
    pairFrame(Both); pairFrame(0);
    CHECK(!equipped[0] && !equipped[1] && row("waist.right").assignment==10);
    weaponCopies=1;
    pairFrame(Both); pairFrame(Both,-30,30);
    CHECK(equipped[0]==10 && !equipped[1] && receipts().hands[1].reason==PlayerReason::StockUnavailable);
    equipped[0]=0; weaponCopies=2;
    pairFrame(0); pairFrame(Both); pairFrame(Both,-30,30);
    CHECK(equipped[0]==10 && equipped[1]==10);
    weaponCopies=1; equipped[1]=0;
    // One drop in the right hand and one equipment tap in the left.
    pairFrame(0); rest();
    frame.hands[0].gripDown=1;
    frame.hands[1].position[0]=13;
    frame.hands[1].gripDown=frame.hands[1].holding=1;
    frame.hands[1].held=potion; push();
    rest(); frame.hands[1].position[0]=13;
    frame.events[0]={StockGrabEventKind::Dropped,Right,potion};
    frame.eventCount=1; push();
    CHECK(!equipped[0] && row("waist.left").assignment==10 && row("waist.right").assignment==22);
    both=receipts();
    CHECK(both.hands[0].event.frame==both.hands[1].event.frame && both.hands[1].event.action==PlayerAction::StoreWorld);
    world(false); world(true);
    CHECK(row("waist.left").assignment==22);
    const auto before=removals, sent=requests;
    potions=1; pairFrame(0); pairFrame(Both); pairFrame(Both,-30,30);
    CHECK(removals==before+1 && potions==0);
    both=receipts();
    CHECK(both.hands[0].event.outcome==PlayerOutcome::Waiting && both.hands[1].reason==PlayerReason::StockUnavailable);
    pairFrame(0); pairFrame(0);
    potions=2; pairFrame(Both); pairFrame(Both,-30,30);
    both=receipts();
    CHECK(removals==before+3 && potions==0 && both.hands[0].event.outcome==PlayerOutcome::Waiting);
    CHECK(both.hands[1].event.outcome==PlayerOutcome::Waiting && both.hands[0].referenceHandle!=both.hands[1].referenceHandle);
    pairFrame(Both,-30,30);
    CHECK(requests==sent+2);
    rest();
    for (unsigned i=0;i<2;i++) {
        auto& h=frame.hands[i];
        h.holding=h.gripDown=1; h.held=i ? dispensed : second;
        frame.events[i]={StockGrabEventKind::Grabbed,i+1,h.held};
    }
    frame.eventCount=2; push();
    const auto completed=receipts();
    for (unsigned i=0;i<2;i++) {
        CHECK(completed.hands[i].operation==both.hands[i].operation);
        CHECK(completed.hands[i].event.outcome==PlayerOutcome::Confirmed && completed.hands[i].heldBy==i+1);
    }
    potions=-1;
}
void withdrawalTests() {
    int locked{}, bottle{}, spare{};
    Withdrawal<int> none(0);
    CHECK(!none.available() && !none.target());
    Withdrawal<int> one(1);
    one.include(&bottle,1,true);
    CHECK(one.available()==1 && one.target()==&bottle);
    Withdrawal<int> mixed(5);
    mixed.include(&locked,2,false);
    mixed.include(&bottle,1,true);
    CHECK(mixed.available()==3 && !mixed.target());
    mixed.include(&spare,2,true);
    CHECK(mixed.available()==1 && mixed.target()==&bottle);
    mixed.include(&locked,1,true);
    CHECK(!mixed.available() && !mixed.target());
    Withdrawal<int> protectedOnly(1);
    protectedOnly.include(&locked,1,false);
    CHECK(!protectedOnly.available() && !protectedOnly.target());
    Withdrawal<int> invalid(3);
    invalid.include(&bottle,-1,true);
    CHECK(!invalid.available());
    Withdrawal<int> decorated(2);
    decorated.include(&bottle,1,true);
    decorated.include(&spare,1,true);
    CHECK(decorated.available()==2 && decorated.target()==&bottle);
}
void offsetRegionTests() {
    RuntimeRecord bag{};
    auto& def=bag.configured.instance.effective;
    def=ParseSettings(R"({"version":1,"slots":[{"id":"bag","position":[0,0,0],"anchor":"NPC Pelvis [Pelv]","radius":9,"accepts":["potion"]}]})").slots.at(0).definition;
    // The interaction point can be offset from a holder's model origin.
    def.position[0]=18;
    def.position[2]=-20;
    def.regionCenter[2]=16;
    RuntimeTransform anchor{};
    anchor.scale=anchor.rotation[0]=anchor.rotation[4]=anchor.rotation[8]=1;
    CHECK(ComposeSlotTransform(def,anchor,bag.world,bag.regionCenter,bag.radius));
    CHECK(bag.world.position[2]==-20 && bag.regionCenter[2]==-4 && bag.regionCenter[0]==18);
    const float palm[]{24,12,3};
    float moved[3]{};
    CHECK(relocate(bag,palm,moved) && moved[2]==-13);
    std::copy_n(moved,3,def.position);
    CHECK(ComposeSlotTransform(def,anchor,bag.world,bag.regionCenter,bag.radius));
    CHECK(distance2(palm,bag.regionCenter)==0);
}
// Fresh process, same publication/stock/runtime code as the legacy fixture.
void inputServiceTests() {
    using namespace fixture;
    using G=PlayerGesture;
    using B=PlayerButton;
    api=BodySlots_QueryPlayerInterface(1,sizeof(PlayerApi));
    auto query=BodySlots_QueryPlayerInputInterface;
    CHECK(api && !query(2,sizeof(PlayerInputApi)) && !query(1,sizeof(PlayerInputApi)-1));
    auto* input=query(kPlayerInputApiVersion,sizeof(PlayerInputApi));
    CHECK(input && input->version==1 && input->structSize==sizeof(PlayerInputApi));
    CHECK(BodySlots_QueryInterface(1,sizeof(Api))->RegisterObserver(&reader)==Status::Ok);
    struct Trace {
        std::vector<PlayerInputEvent> edges, events;
        bool reserveAfterRelease{};
    };
    static Trace left,right;
    auto slot=ParseSettings(R"({"version":1,"slots":[{"id":"command","position":[-13,14,0],"anchor":"NPC Pelvis [Pelv]","radius":8}]})").slots.at(0);
    slot.context=&left;
    slot.definition.contentMask=0;
    slot.priority=30;
    PlayerBindings b{sizeof(PlayerBindings)};
    b.observe=[](void* ctx,const PlayerInputEvent* e) {
        auto& log=*static_cast<Trace*>(ctx);
        log.edges.push_back(*e);
        if (e->kind==G::Release && log.reserveAfterRelease) fixture::blocked=e->physicalHand;
    };
    b.trigger.tap=[](void* ctx,const PlayerInputEvent* e) { static_cast<Trace*>(ctx)->events.push_back(*e); };
    auto invalid=[&](const PlayerSlot& s,const PlayerBindings& options) {
        CHECK(input->RegisterSlot(&s,&options)==Status::InvalidArgument);
    };
    invalid(slot,b); // reserved provider
    std::memset(slot.definition.provider,0,sizeof(slot.definition.provider));
    std::strcpy(slot.definition.provider,"external.input");
    CHECK(input->RegisterSlot(nullptr,&b)==Status::InvalidArgument);
    CHECK(input->RegisterSlot(&slot,nullptr)==Status::InvalidArgument);
    auto bad=slot;
    --bad.structSize; invalid(bad,b);
    bad=slot; bad.Choose=[](void*,const PlayerStock*,unsigned){return 0u;}; invalid(bad,b);
    CHECK(api->RegisterSlot(&slot)==Status::InvalidArgument);
    auto opts=b;
    opts.structSize--; invalid(slot,opts);
    opts=b; opts.trigger={}; invalid(slot,opts); // observing alone cannot take a button
    opts=b; opts.reserved=1; invalid(slot,opts);
    opts=b; opts.holdMs=100; invalid(slot,opts);
    opts=b; opts.doubleTapMs=100; invalid(slot,opts);
    opts=b; opts.trigger.hold=b.trigger.tap; opts.holdMs=15001; invalid(slot,opts);
    opts=b; opts.grip.doubleTap=b.trigger.tap; opts.doubleTapMs=15001; invalid(slot,opts);
    CHECK(input->RegisterSlot(&slot,&b)==Status::Ok);
    CHECK(input->RegisterSlot(&slot,&b)==Status::Conflict);

    // The same owner registers an inventory slot, overrides only its Grip Tap.
    auto hybrid=slot;
    hybrid.definition.contentMask=AllContent;
    hybrid.definition.position[0]=13;
    hybrid.context=&right;
    std::strcpy(hybrid.definition.key,"hybrid");
    hybrid.Accept=[](void*,unsigned){return true;};
    hybrid.Choose=[](void*,const PlayerStock*,unsigned){return 0u;};
    hybrid.DidStore=[](void*,unsigned form){selected=form; ++stores;};
    hybrid.Clear=[](void*){selected=0;};
    opts=b; opts.grip.tap=b.trigger.tap; opts.trigger={};
    CHECK(input->RegisterSlot(&hybrid,&opts)==Status::Ok);
    CHECK(api->RegisterSlot(&hybrid)==Status::Conflict);
    const auto validOptions=b;
    slot.context=hybrid.context=nullptr; opts={}; b={}; // registration copied the tables
    start(); tick(); idle(); idle();
    CHECK(view.count==6 && row("command").insideHands==Left && row("hybrid").available);
    CHECK(input->RegisterSlot(&slot,&validOptions)==Status::Unavailable);
    auto trigger=[]() {rest(); frame.hands[0].triggerDown=1; push();};
    const auto baseline=receipts().hands[0].event.sequence;
    equipped[0]=10;
    trigger(); idle();
    CHECK(left.events.size()==1 && left.edges.size()==2 && right.events.empty());
    const auto event=left.events[0];
    CHECK(event.kind==G::Tap && event.button==B::Trigger && event.inside && event.equipped==10);
    CHECK(event.generation==view.generation && event.epoch==view.epoch && event.frame==view.frame);
    CHECK(event.firstFrame==event.frame-1 && event.instance==row("command").instance && event.physicalHand==Left);
    CHECK(left.edges[0].kind==G::Press && left.edges[1].kind==G::Release && left.edges[0].generation==view.generation);
    CHECK(equipped[0]==10 && save().empty() && receipts().hands[0].event.sequence==baseline);
    CHECK(!calls && !requests && !stores && !removals);
    // Trigger-only command overlaps the stock belt. Grip remains stock.
    press(); idle();
    CHECK(!equipped[0] && row("waist.left").assignment==10 && !row("command").assignment);
    CHECK(left.events.size()==1 && left.edges.size()==2 && save().size()==1);
    CHECK(receipts().hands[0].event.action==PlayerAction::Stow);
    const auto afterStow=receipts().hands[0].event.sequence;
    SavedBinding fake{"command",11};
    restore({fake}); idle();
    CHECK(!row("command").assignment && save().size()==1);
    blocked=Left; trigger(); idle(); blocked=0; idle();
    native=true; trigger(); idle(); native=false; idle();
    CHECK(left.events.size()==1 && left.edges.size()==2);
    trigger(); equipped[0]=11; idle(); // button release was real, equipment changed
    CHECK(left.edges.size()==4 && left.events.size()==1);
    left.reserveAfterRelease=true;
    trigger(); idle();
    CHECK(blocked==Left && left.edges.size()==6 && left.events.size()==1);
    left.reserveAfterRelease=false; blocked=0; idle();
    trigger(); active=false; push(false); active=true; idle(); idle();
    CHECK(left.edges.size()==7 && left.events.size()==1);
    CHECK(receipts().hands[0].event.sequence==afterStow);
    // Independent actions on distinct zones on the same update.
    equipped[1]=10;
    auto both=[](bool down) {
        rest();
        frame.hands[1].position[0]=13;
        frame.hands[0].triggerDown=frame.hands[1].gripDown=down;
        push();
    };
    both(false); both(true); both(false);
    CHECK(left.events.size()==2 && right.events.size()==1 && right.edges.size()==2);
    CHECK(right.events.back().physicalHand==Right && right.events.back().button==B::Grip);
    CHECK(right.events.back().instance==row("hybrid").instance && equipped[1]==10 && !stores);
    CHECK(right.events.back().frame==left.events.back().frame);
    CHECK(!receipts().hands[1].event.sequence && receipts().hands[0].event.sequence==afterStow);
    // A competing hand can observe its own edge. One action wins per slot/frame.
    auto shared=[](bool down) {
        rest();
        frame.hands[1].position[0]=-13;
        for (auto& hand : frame.hands) hand.triggerDown=down;
        push();
    };
    shared(false); shared(true); shared(false);
    CHECK(left.events.size()==3 && left.events.back().physicalHand==Left && left.edges.size()==13);
    CHECK(!receipts().hands[1].event.sequence && receipts().hands[0].event.sequence==afterStow);
    // HIGGS world drop does not route to the action-only zone.
    idle(); world(false); world(false); world(true);
    CHECK(calls==1 && row("waist.left").assignment==22 && !row("command").assignment);
    CHECK(left.events.size()==3 && left.edges.size()==13 && !stores);
    auto hybridWorld=[](bool release) {
        rest();
        auto& hand=frame.hands[1];
        hand.position[0]=13;
        if (release) {
            frame.eventCount=1;
            frame.events[0]={StockGrabEventKind::Dropped,Right,potion};
        } else {
            hand.gripDown=hand.holding=1;
            hand.held=potion;
        }
        push();
    };
    hybridWorld(false); hybridWorld(false); hybridWorld(true);
    CHECK(stores==1 && selected==22 && calls==2 && right.events.size()==1);
    CHECK(save().size()==1 && !row("hybrid").assignment);
}
void controlTests() {
    using namespace fixture;
    using A=PlayerAction;
    using R=PlayerOutcome;
    CHECK(ParseControls(R"({"version":1,"language":"ru"})").language==Language::Russian);
    CHECK(ParseControls(R"({"version":1,"language":"en"})").language==Language::English);
    CHECK(ParseControls(R"({"version":1})").language==Language::Game);
    PlayerSlot labels{};
    std::strcpy(labels.definition.key,"waist.left");
    std::strcpy(labels.label,"Левый пояс");
    messages::localize(labels,true);
    CHECK(!std::strcmp(labels.label,"Левый пояс"));
    messages::localize(labels,false);
    CHECK(!std::strcmp(labels.label,"Left hip"));
    std::strcpy(labels.label,"My satchel");
    messages::localize(labels,false);
    CHECK(!std::strcmp(labels.label,"My satchel"));
    const auto parsed=ParseControls(R"({"version":1,"defaults":{"trigger":{"tap":"inspect"},"holdMs":222},
        "slots":{"a":{"grip":{"tap":"none","doubleTap":"stow"},"trigger":{"hold":"equip"}}}})");
    CHECK(parsed.forSlot("a").trigger.tap==Command::Inspect && parsed.forSlot("a").grip.tap==Command::None);
    CHECK(parsed.forSlot("a").grip.doubleTap==Command::Stow && parsed.forSlot("a").holdMs==222);
    CHECK(parsed.forSlot("b").trigger.hold==Command::None && parsed.forSlot("b").grip.tap==Command::Stow);
    CHECK(!ParseControls(R"({"version":1})").defaults.trigger.enabled());
    for (const auto* bad : {
        R"({"version":1,"language":"none"})", R"({"version":1.0})", R"({"version":2})", R"({"version":1,"version":1})",
        R"({"version":1,"extra":7})", R"({"version":1,"defaults":[]})",
        R"({"version":1,"slots":[{}]})",R"({"version":1,"slots":{"a:b":{}}})",
        R"({"version":1,"slots":{"":{}}})",R"({"version":1,"slots":{"a":3}})",
        R"({"version":1,"defaults":{"other":{}}})",R"({"version":1,"defaults":{"holdMs":0}})",
        R"({"version":1,"defaults":{"doubleTapMs":-2}})",R"({"version":1,"defaults":{"doubleTapMs":12.2}})",
        R"({"version":1,"defaults":{"holdMs":15001}})",R"({"version":1,"defaults":{"trigger":false}})",
        R"({"version":1,"defaults":{"grip":{"tap":"edit"}}})",R"({"version":1,"defaults":{"grip":{"pull":"stow"}}})",
        R"({"version":1,"defaults":{"grip":{"doubleTap":"draw"}}})",R"({"version":1,"defaults":{"grip":{"tap":0}}})",
        R"({"version":1,"defaults":{"trigger":{"pull":"draw"}}})",R"({"version":1,"defaults":{"trigger":{"hold":"draw"}}})",
        R"({"version":1,"defaults":{"trigger":{"tap":"callback"}}})", R"({"version":1,"defaults":{"grip":{"press":"equip"}}})",
        R"({"version":1,"defaults":{"trigger":{"tap":"stow","tap":"equip"}}})"}) {
        bool rejected=false;
        try { (void)ParseControls(bad); } catch (const std::exception&) { rejected=true; }
        CHECK(rejected);
    }
    api=BodySlots_QueryPlayerInterface(1,sizeof(PlayerApi));
    CHECK(BodySlots_QueryInterface(1,sizeof(Api))->RegisterObserver(&reader)==Status::Ok);
    start(); tick(); idle(); idle();
    CHECK(view.count==4);
    auto sample=[](bool grip, bool trigger, float x=-13, unsigned advance=50) {
        rest(); frame.hands[0].gripDown=grip; frame.hands[0].triggerDown=trigger;
        frame.hands[0].position[0]=x;
        push(true,advance);
    };
    auto tap=[&](bool trigger=false,float x=-13) {sample(!trigger,trigger,x); sample(false,false,x);};
    equipped[0]=10;
    tap();
    CHECK(equipped[0]==10 && !view.latest.sequence);
    sample(false,false,-13,200); sample(false,false,-13,160);
    CHECK(equipped[0]==0 && row("waist.left").assignment==10 && view.latest.action==A::Stow);
    const auto serial=view.latest.sequence;
    tap(true);
    sample(false,false,-13,200); sample(false,false,-13,160);
    CHECK(equipped[0]==0 && view.latest.sequence==serial && lastNotice==10);
    tap(); tap();
    CHECK(equipped[0]==10 && view.latest.action==A::Draw && view.latest.sequence==serial+1);
    tap(true); tap(true);
    CHECK(equipped[0]==0 && view.latest.action==A::Stow && view.latest.sequence==serial+2);
    sample(false,true); sample(false,true,-30);
    CHECK(equipped[0]==10 && view.latest.action==A::Draw && !removals);
    idle();
    for(int i=0;i<17;++i) sample(false,true,-13,100);
    CHECK(view.latest.action==A::Moving);
    sample(false,false);
    CHECK(view.latest.action==A::Move && view.latest.outcome==R::Confirmed);
    // Slot-specific mappings do not leak between the two belt positions.
    sample(false,false,13);
    tap(false,13);
    CHECK(equipped[0]==0 && row("waist.right").assignment==10 && view.latest.action==A::Stow);
    tap(true,13);
    CHECK(equipped[0]==10 && view.latest.action==A::Draw);
    lastNotice=0;
    for(int i=0;i<9;++i) sample(false,true,13,100);
    CHECK(lastNotice==10 && equipped[0]==10);
    sample(false,false,13);
    equipped[0]=0;
    idle(); world(false); world(false); world(true);
    CHECK(calls==1 && row("waist.left").assignment==22);
    tap(); tap();
    CHECK(view.latest.action==A::Draw && view.latest.outcome==R::Rejected);
    CHECK(!removals && !requests && !equipped[0] && row("waist.left").assignment==22);
    sample(false,true); sample(false,true,-30);
    CHECK(view.latest.outcome==R::Rejected && !removals && !requests);
    idle(); press(); fixture::exit();
    CHECK(removals==1 && view.latest.action==A::Draw && view.latest.outcome==R::Waiting);
}
// Give the editor parity test the real loader's resolved values. In particular,
// a missing gesture must inherit and an explicit None must override a default.
static void printControlRow(const char* id, const ControlMap& map) {
    std::printf("%s %u %u",id,map.holdMs,map.doubleTapMs);
    for (const auto& b : {map.grip, map.trigger}) {
        for (auto c : {b.tap, b.doubleTap, b.hold, b.pull}) {
            switch (c) {
            case Command::None: std::printf(" none"); break;
            case Command::Stow: std::printf(" stow"); break;
            case Command::Draw: std::printf(" draw"); break;
            case Command::Equip: std::printf(" equip"); break;
            case Command::Edit: std::printf(" edit"); break;
            case Command::Inspect: std::printf(" inspect"); break;
            default: throw std::runtime_error("unexpected native command in a JSON mapping");
            }
        }
    }
    std::putchar('\n');
}
int main(int argc, char** argv) {
    try {
        if (argc == 3 && !std::strcmp(argv[1],"--read-controls")) {
            std::ifstream stream(argv[2], std::ios::binary);
            CHECK(stream.good());
            const std::string text((std::istreambuf_iterator<char>(stream)), {});
            const auto controls=ParseControls(text);
            const auto lang=controls.language;
            std::puts(lang==Language::English ? "en" : lang==Language::Russian ? "ru" : "auto");
            printControlRow("*",controls.defaults);
            for (const auto& [key,value] : controls.slots) printControlRow(key.c_str(),value);
            return 0;
        }
        if (argc == 2 && !std::strcmp(argv[1],"--controls")) {
            controlTests();
            std::printf("PASS %d built-in player control checks\n",checks);
            return 0;
        }
        if (argc == 2 && !std::strcmp(argv[1],"--input")) {
            inputServiceTests();
            std::printf("PASS %d player input service checks\n",checks);
            return 0;
        }
        if (argc == 2) {
            std::ifstream stream(argv[1], std::ios::binary);
            CHECK(stream.good());
            const std::string text((std::istreambuf_iterator<char>(stream)), {});
            const auto settings=ParseSettings(text);
            RuntimeTransform anchor{};
            anchor.scale=anchor.rotation[0]=anchor.rotation[4]=anchor.rotation[8]=1;
            for (const auto& spec : settings.slots) {
                RuntimeTransform slot{};
                float center[3]{}, radius{};
                CHECK(ComposeSlotTransform(spec.definition,anchor,slot,center,radius));
                std::printf("%s center %.5f %.5f %.5f radius %.5f\n",spec.definition.key,center[0],center[1],center[2],radius);
            }
            std::printf("PASS %zu player definitions\n",settings.slots.size());
            return 0;
        }
        configTests(); gestureTests(); controllerTests(); serviceDiscoveryTests(); serviceTests(); overlapTests(); handoffTests(); twoHandTests(); withdrawalTests(); offsetRegionTests();
        std::printf("PASS %d checks covering player slots, real runtime, captured input and offset regions\n",checks);
        return 0;
    } catch (const std::exception& error) { std::fprintf(stderr,"FAIL %s\n",error.what()); return 1; }
}
