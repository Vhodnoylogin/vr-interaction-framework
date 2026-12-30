// Consumer examples for the discussion draft, no SKSE or game process.
// These small stubs check the proposed contracts, not a vendor implementation.
#include "provider_api_draft.h"
#include <initializer_list>
#include <cstdio>
using namespace skyrim_vr_draft;
static_assert(sizeof(HolsterNotice)==40);
static_assert(sizeof(Table)==16 && sizeof(Ref)==16);
static_assert(std::is_trivially_copyable_v<Hands> && std::is_trivially_copyable_v<Body>);
static_assert(std::is_standard_layout_v<HiggsInput> && std::is_standard_layout_v<Ppb> && std::is_standard_layout_v<Pcvr>);
static_assert(std::is_same_v<decltype(Pcvr::CopyPlayerBody),decltype(Ppb::CopyActorBody)>);
static unsigned pass{};
static Id actorPose=77;
static Status shape(const Selection* select,Body* out,Part* shape,U capacity,U* needed) {
    if (!select || !select->actor.form || !out || !needed) return Status::invalid;
    if ((select->epoch && select->epoch!=1) || (select->incarnation && select->incarnation!=8) ||
        (select->topology && select->topology!=9)) return Status::stale;
    if (select->pose && select->pose!=actorPose) return Status::stale;
    *out={{1,2,3,Phase::postPhysics,50000},select->actor,8,9,actorPose};
    *needed=2;
    if (capacity<2) return Status::tooSmall;
    if(!shape) return Status::invalid;
    shape[0]={}; shape[0].key=4; shape[0].kind=Kind::capsule; shape[0].radius=7;
    shape[1]={}; shape[1].key=9; shape[1].kind=Kind::roundedBox; shape[1].radius=2;
    shape[1].half={1,2,3}; shape[1].box.xyzw[3]=1;
    return Status::ok;
}
static void check(bool ok) { if(!ok) throw "draft test failed"; ++pass; }

// The required buffer length alone cannot distinguish a replacement owner.
static Id claimRevision=11;
static Status readClaims(Id epoch,Side side,Id expected,ClaimView* out,Claim* rows,U capacity) {
    if (!out || (capacity && !rows) || (side!=Side::left && side!=Side::right)) return Status::invalid;
    if (epoch!=1 || (expected && expected!=claimRevision)) return Status::stale;
    *out={{epoch,8,112,Phase::postPhysics,10000},claimRevision,side,side==Side::left ? 1u : 0u};
    if (out->count>capacity) return Status::tooSmall;
    if (out->count) rows[0]={1,90+claimRevision,9000000,Channel::inertia,4};
    return Status::ok;
}

// One retained touch at serial 3. Later empty scans still advance the
// completed scan number. An old cursor cannot reconstruct missing entries.
static Id completedScan=72;
static Status readTouches(const Selection* s,Id after,Touch* rows,U capacity,U* count,Id* newest,Id* scan) {
    if (!s || !count || !newest || !scan || (capacity && !rows) || after>3) return Status::invalid;
    if (s->epoch!=1 || s->actor.handle!=31 || s->incarnation!=8 || s->topology!=9) return Status::stale;
    *newest=3; *scan=completedScan; *count=0;
    if (after<2) return Status::gap;
    if (after==3) return Status::ok;
    *count=1;
    if (!capacity) return Status::tooSmall;
    rows[0]={{1,22,99,Phase::postContact,10000},s->actor,8,9,47,72,3,4,100,
             ContactPhase::begin,0,{0,0,3},{0,0,1}};
    return Status::ok;
}
static void changeOfOwnerAndEmptyScans(Pcvr& pc,Ppb& npc) {
    pc.CopyClaims=readClaims;
    ClaimView v{};
    Claim claim{};
    check(pc.CopyClaims(1,Side::left,0,&v,nullptr,0)==Status::tooSmall && v.count==1);
    ++claimRevision;
    check(pc.CopyClaims(1,Side::left,v.revision,&v,&claim,1)==Status::stale && !claim.id);
    check(pc.CopyClaims(1,Side::left,0,&v,&claim,1)==Status::ok && claim.publicOwner==102 &&
          claim.channel==Channel::inertia && v.physical==Side::left);
    check(pc.CopyClaims(1,Side::right,0,&v,nullptr,0)==Status::ok && !v.count && v.stamp.validForUs);
    npc.CopyTouches=readTouches;
    Selection subject{{0xff000033,31,27,0},1,8,9,0};
    Touch row{};
    U n{};
    Id newest{},scan{};
    check(npc.CopyTouches(&subject,1,&row,1,&n,&newest,&scan)==Status::gap && !n && newest==3);
    check(npc.CopyTouches(&subject,2,nullptr,0,&n,&newest,&scan)==Status::tooSmall && n==1);
    check(npc.CopyTouches(&subject,2,&row,1,&n,&newest,&scan)==Status::ok && n==1 &&
          row.part==4 && row.serial==3 && row.scan==72 && row.phase==ContactPhase::begin);
    check(npc.CopyTouches(&subject,newest,nullptr,0,&n,&newest,&scan)==Status::ok && !n && scan==72);
    ++completedScan;
    check(npc.CopyTouches(&subject,newest,nullptr,0,&n,&newest,&scan)==Status::ok &&
          !n && scan==73 && newest==3);
    ++subject.incarnation;
    check(npc.CopyTouches(&subject,newest,nullptr,0,&n,&newest,&scan)==Status::stale);
}

static constexpr Offer candidates{1,23,45,56,72,Action::slotGesture,3,Channel::equipment|Channel::button,1000,{}};
static constexpr Grant initial{1,23,31,100,3,candidates.channels};
static Grant active=initial;
static Id nowNs=50;
static Offer selected{};
static bool issuedTo(Id client,const Grant* g,const Grant& expected) {
    return g && client==2 && g->operation==expected.operation && g->epoch==expected.epoch &&
           g->input==expected.input && g->hands==expected.hands && g->channels==expected.channels &&
           g->deadlineNs==expected.deadlineNs;
}
static Status validateGrant(Id client,const Grant* g) {
    if (!issuedTo(client,g,active)) return Status::denied;
    return nowNs<g->deadlineNs ? Status::ok : Status::expired;
}
static Status choose(Id client,const Grant* g,const Offer* chosen,Grant* out) {
    if (!chosen || !out || !issuedTo(client,g,initial)) return Status::denied;
    if (nowNs>=g->deadlineNs) return Status::expired;
    if (chosen->epoch!=g->epoch || chosen->input!=g->input || chosen->localAction!=candidates.localAction ||
        chosen->target!=candidates.target || chosen->targetRevision!=candidates.targetRevision) return Status::stale;
    // This example only offers a short equipment stow with no world reference.
    if (!chosen->hands || (chosen->hands & ~g->hands) || chosen->channels!=Channel::equipment ||
        chosen->maxMs!=candidates.maxMs || chosen->kind!=Action::store || chosen->object.form ||
        chosen->object.handle || chosen->object.base || chosen->object.reserved) return Status::denied;
    if (selected.localAction && chosen->hands!=selected.hands) return Status::conflict;
    selected=*chosen;
    active.hands=selected.hands;
    active.channels=selected.channels;
    *out=active;
    return Status::ok;
}
int main() {
    Pcvr pc{}; Ppb npc{}; pc.CopyPlayerBody=shape; npc.CopyActorBody=shape;
    changeOfOwnerAndEmptyScans(pc,npc);
    for(auto copy: {pc.CopyPlayerBody,npc.CopyActorBody}) {
        Selection query{{20,10,7,0}};
        Body b{}; Part shapes[2]{}; U n=0; shapes[0].key=29;
        check(copy(&query,&b,shapes,1,&n)==Status::tooSmall && n==2 && shapes[0].key==29);
        query={b.actor,b.stamp.epoch,b.incarnation,b.topology,b.pose};
        ++actorPose;
        check(copy(&query,&b,shapes,2,&n)==Status::stale && shapes[0].key==29);
        query.pose=0;
        check(copy(&query,&b,shapes,2,&n)==Status::ok && n==2 && b.pose==actorPose);
        check(shapes[0].kind==Kind::capsule && shapes[0].radius==7);
        check(shapes[1].kind==Kind::roundedBox && shapes[1].half.x+shapes[1].radius==3);
        ++query.incarnation;
        check(copy(&query,&b,shapes,2,&n)==Status::stale);
    }
    HolsterNotice start{sizeof(HolsterNotice),1,8,13,Role::main,Side::left,HolsterState::attempt,1,0x12eb7};
    auto finish=start; finish.state=HolsterState::vetoed;
    check(start.attempt==finish.attempt && start.role==Role::main && start.physical==Side::left);
    HiggsInput input{};
    input.Check=validateGrant;
    input.Resolve=choose;
    auto grant=initial;
    check(input.Check(2,&grant)==Status::ok);
    check(input.Check(1,&grant)==Status::denied);
    auto choice=candidates;
    choice.kind=Action::store;
    choice.hands=2;
    choice.channels=Channel::equipment;
    Grant updated{};
    check(input.Resolve(2,&grant,&choice,&updated)==Status::ok);
    check(input.Check(2,&grant)==Status::denied && input.Check(2,&updated)==Status::ok);
    check(updated.hands==2 && updated.channels==Channel::equipment && updated.deadlineNs==grant.deadlineNs);
    Grant retry{};
    check(input.Resolve(2,&grant,&choice,&retry)==Status::ok && input.Check(2,&retry)==Status::ok);
    check(input.Resolve(1,&grant,&choice,&updated)==Status::denied);
    auto foreign=choice;
    foreign.channels|=Channel::damage;
    check(input.Resolve(2,&grant,&foreign,&updated)==Status::denied);
    auto other=choice;
    other.hands=1;
    check(input.Resolve(2,&grant,&other,&updated)==Status::conflict && updated.hands==2);
    other=choice;
    other.object.base=0x3EADD;
    check(input.Resolve(2,&grant,&other,&updated)==Status::denied);
    auto changed=choice;
    ++changed.targetRevision;
    check(input.Resolve(2,&grant,&changed,&updated)==Status::stale);
    auto old=updated;
    old.epoch=2;
    check(input.Check(2,&old)==Status::denied);
    nowNs=updated.deadlineNs;
    check(input.Check(2,&updated)==Status::expired);
    check(input.Resolve(2,&grant,&choice,&retry)==Status::expired);
    std::printf("PASS %u draft usage checks (mocks only)\n",pass);
}
