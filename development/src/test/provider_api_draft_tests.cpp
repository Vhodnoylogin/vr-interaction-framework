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

static constexpr Offer candidates{1,23,45,56,72,Action::slotGesture,3,Channel::equipment|Channel::button,1000,{}};
static Status validateGrant(Id client,const Grant* g) {
    return g && g->operation==31 && client==2 && g->epoch==1 && g->input==23 &&
           g->hands==3 && g->channels==candidates.channels && g->deadlineNs==100 ? Status::ok:Status::denied;
}
static Status choose(Id client,const Grant* g,const Offer* chosen) {
    if (!chosen || validateGrant(client,g)!=Status::ok) return Status::denied;
    if (chosen->epoch!=g->epoch || chosen->input!=g->input || chosen->localAction!=candidates.localAction ||
        chosen->target!=candidates.target || chosen->targetRevision!=candidates.targetRevision) return Status::stale;
    if (!chosen->hands || chosen->hands & ~g->hands || chosen->channels & ~g->channels ||
        chosen->maxMs>candidates.maxMs || chosen->kind!=Action::store) return Status::denied;
    return Status::ok;
}
int main() {
    Pcvr pc{}; Ppb npc{}; pc.CopyPlayerBody=shape; npc.CopyActorBody=shape;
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
    Grant grant{1,23,31,100,3,candidates.channels};
    check(input.Check(2,&grant)==Status::ok);
    check(input.Check(1,&grant)==Status::denied);
    auto choice=candidates;
    choice.kind=Action::store;
    choice.hands=2;
    choice.channels=Channel::equipment;
    check(input.Resolve(2,&grant,&choice)==Status::ok);
    check(input.Resolve(1,&grant,&choice)==Status::denied);
    auto foreign=choice;
    foreign.channels|=Channel::damage;
    check(input.Resolve(2,&grant,&foreign)==Status::denied);
    auto changed=choice;
    ++changed.targetRevision;
    check(input.Resolve(2,&grant,&changed)==Status::stale);
    grant.epoch=2;
    check(input.Check(2,&grant)==Status::denied);
    std::printf("PASS %u draft usage checks (mocks only)\n",pass);
}
