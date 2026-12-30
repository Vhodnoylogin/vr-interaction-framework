// Frame and clock are explicit. Exercise the recognizer without a headset,
// controller, thread sleeps, the game or even a loaded BodySlots.dll.
#include "player/gestures.h"
#include <cstdio>
#include <stdexcept>
#include <string>

namespace {
using namespace body_slots;
using namespace body_slots::player;
using G = PlayerGesture;
using B = PlayerButton;
using A = PlayerAction;
int checks{};
#define CHECK(x) do { ++checks; if (!(x)) throw std::runtime_error("line " + std::to_string(__LINE__) + " " #x); } while(false)

void BS_CALL unused(void*, const PlayerInputEvent*) { throw std::runtime_error("recognizer dispatched directly"); }
constexpr PlayerButtonActions all{unused,unused,unused,unused};

struct Fixture {
    StockGrabFrame frame{sizeof(StockGrabFrame),1,0,1,41};
    PlayerSlot slot[2]{};
    RuntimeRecord row[2]{};
    PlayerBindings input[2]{};
    Target targets[2]{};
    Gesture gesture;
    unsigned side;
    B button;
    unsigned revision{1};
    double clock{};
    bool available{true}, busy{};
    InputItem item{100,100,Weapon};

    explicit Fixture(B key=B::Grip, unsigned hand=Left) : side(hand), button(key) {
        for (unsigned i=0; i<2; ++i) {
            auto& r=row[i];
            r.configured.instance.instanceHandle=i+1;
            r.configured.instance.effective.handMask=Both;
            r.configured.instance.effective.contentMask=AllContent;
            r.bodyGeneration=r.anchorGeneration=1;
            r.insideHands=i ? 0 : Both;
            r.regionCenter[0]=10.f;
            r.radius=7.f;
            input[i]={sizeof(PlayerBindings),0,0,0,all,all,unused};
            targets[i]={&slot[i],&r,&input[i]};
            slot[i].priority=i ? 2 : 1;
            auto& h=frame.hands[i];
            h.device=6+i; h.poseValid=1;
            h.position[0]=9.f;
        }
        sample(false,0);
    }
    Intent sample(bool pressed, unsigned ms=50, bool chord=false) {
        ++frame.frame;
        auto& h=frame.hands[side-1];
        frame.before[side-1]=h;
        h.triggerDown=chord || (pressed && button==B::Trigger);
        h.gripDown=chord || (pressed && button==B::Grip);
        clock+=ms*.001;
        auto configured=frame;
        // HIGGS EnableTrigger=0. Trigger bindings see only the physical bit.
        configured.before[side-1].triggerDown=configured.hands[side-1].triggerDown=0;
        return gesture.sample(configured,side,targets,clock,revision,busy,item,available?&frame:nullptr);
    }
    void check(const PlayerInputEvent& e, G kind, unsigned presses=1, unsigned target=1, unsigned first=2) {
        CHECK(e.kind==kind && e.button==button && e.instance==target);
        CHECK(e.pressCount==presses && e.frame==frame.frame && e.firstFrame==first && e.epoch==41);
        CHECK(e.structSize==sizeof(e) && e.physicalHand==side && e.device==side+5);
        CHECK(e.equipped==100 && e.center[0]==10 && e.position[0]==9 && e.radius==7);
    }
    void press() {
        CHECK(!sample(true).instance);
        check(gesture.edge(),G::Press);
        CHECK(gesture.started(button));
    }
};
void matrix(B key, unsigned side) {
    {
        Fixture f(key,side);
        f.press();
        CHECK(!f.sample(false,70).instance);
        f.check(f.gesture.edge(),G::Release);
        CHECK(!f.gesture.started(key));
        CHECK(!f.sample(false,200).instance);
        const auto a=f.sample(false,101);
        f.check(a.input,G::Tap);
        CHECK(a.action==A::None && a.input.durationMs==70 && a.input.inside);
        CHECK(!f.gesture.edge().instance && !f.sample(false).instance);
    }
    {
        Fixture f(key,side);
        f.input[0].grip.doubleTap=f.input[0].trigger.doubleTap=nullptr;
        f.press();
        f.check(f.sample(false).input,G::Tap);
        f.check(f.gesture.edge(),G::Release);
    }
    {
        Fixture f(key,side);
        f.press();
        CHECK(!f.sample(false,40).instance);
        CHECK(!f.sample(true,210).instance);
        f.check(f.gesture.edge(),G::Press,2);
        const auto a=f.sample(false,60);
        f.check(a.input,G::DoubleTap,2);
        f.check(f.gesture.edge(),G::Release,2);
        CHECK(a.input.durationMs==60);
        for (int i=0; i<5; ++i) CHECK(!f.sample(false,100).instance);
    }
    {
        Fixture f(key,side);
        f.press();
        for (int i=0; i<5; ++i) CHECK(!f.sample(true,100).instance);
        const auto a=f.sample(true,101);
        f.check(a.input,G::Hold);
        CHECK(a.input.durationMs==601 && !f.gesture.edge().instance);
        f.row[0].insideHands=0;
        CHECK(!f.sample(true).instance && !f.sample(false).instance);
        f.check(f.gesture.edge(),G::Release);
    }
    {
        Fixture f(key,side);
        f.press();
        f.row[1].insideHands=Both;
        CHECK(!f.sample(true).instance);
        f.row[0].insideHands=0;
        const auto a=f.sample(true);
        f.check(a.input,G::Pull);
        CHECK(!a.input.inside && !f.sample(true).instance && !f.sample(false).instance);
        f.check(f.gesture.edge(),G::Release);
    }
    {
        Fixture f(key,side);
        f.input[0].holdMs=150;
        f.press();
        CHECK(f.sample(true,151).input.kind==G::Hold);
        CHECK(!f.sample(false).instance);
    }
    {
        Fixture f(key,side);
        f.input[0].doubleTapMs=100;
        f.press();
        CHECK(!f.sample(false).instance);
        f.check(f.sample(true,101).input,G::Tap);
        f.check(f.gesture.edge(),G::Press,1,1,4);
        CHECK(!f.sample(false).instance);
        f.check(f.sample(false,101).input,G::Tap,1,1,4);
    }
    {
        Fixture f(key,side);
        f.row[0].insideHands=0;
        CHECK(!f.sample(true).instance);
        f.row[0].insideHands=Both;
        CHECK(!f.sample(true).instance && !f.gesture.edge().instance);
        CHECK(!f.sample(false).instance && !f.gesture.edge().instance);
    }
    {
        Fixture f(key,side);
        f.press();
        CHECK(!f.sample(false).instance);
        f.row[1].insideHands=Both;
        CHECK(!f.sample(true).instance);
        f.check(f.gesture.edge(),G::Press,1,2,4);
        CHECK(!f.sample(false).instance && !f.sample(false,200).instance);
        f.check(f.sample(false,120).input,G::Tap,1,2,4);
    }
    {
        Fixture f(key,side);
        f.press();
        CHECK(!f.sample(false).instance);
        f.row[0].insideHands=0;
        CHECK(!f.sample(false,200).instance);
        f.row[0].insideHands=Both;
        CHECK(!f.sample(false,120).instance);
    }
    // Discontinuous and contested frames must cancel before a Pull or Tap.
    for (int n=0; n<16; ++n) {
        Fixture f(key,side);
        f.press();
        auto& h=f.frame.hands[side-1];
        switch(n) {
        case 0:  ++f.frame.frame; break;
        case 1:  ++f.frame.epoch; break;
        case 2:  ++f.revision; break;
        case 3:  ++h.device; break;
        case 4:  h.poseValid=0; break;
        case 5:  f.frame.eventsComplete=0; break;
        case 6:  f.frame.eventCount=kMaxStockGrabEvents+1; break;
        case 7:  f.frame.eventCount=1; f.frame.events[0].physicalHand=side; break;
        case 8:  ++f.row[0].bodyGeneration; break;
        case 9:  ++f.row[0].anchorGeneration; break;
        case 10: f.row[0].configured.instance.effective.handMask=Both^side; break;
        case 11: f.row[0].availability=1; break;
        case 12: f.busy=true; break;
        case 13: h.holding=1; break;
        case 14: f.clock-=2; break;
        case 15: f.clock+=.3; break;
        }
        f.row[0].insideHands=0;
        CHECK(!f.sample(true).instance && !f.gesture.edge().instance);
        CHECK(!f.sample(false).instance && !f.gesture.edge().instance);
    }
}
void policies() {
    Fixture chord;
    chord.press();
    CHECK(!chord.sample(true,50,true).instance && !chord.gesture.edge().instance);
    CHECK(!chord.sample(false).instance && !chord.gesture.edge().instance);
    Fixture missing(B::Trigger);
    missing.press();
    missing.available=false;
    CHECK(!missing.sample(false).instance && !missing.gesture.edge().instance);
    Fixture triggerOnly;
    triggerOnly.input[0].grip={};
    CHECK(!triggerOnly.sample(true).instance && !triggerOnly.gesture.gripNearby());
    CHECK(!triggerOnly.sample(false).instance);
    triggerOnly.button=B::Trigger;
    CHECK(!triggerOnly.sample(true).instance && triggerOnly.gesture.started(B::Trigger));
    Fixture fallback;
    fallback.slot[0].Choose=[](void*,const PlayerStock*,unsigned){return 0u;};
    fallback.input[0].grip={};
    fallback.press();
    CHECK(fallback.sample(false).action==A::Stow);
    CHECK(!fallback.sample(true).instance);
    fallback.row[0].insideHands=0;
    CHECK(fallback.sample(true).action==A::Draw);
    Fixture routed;
    routed.row[1].insideHands=Both;
    routed.input[1].grip={};
    routed.press();
    CHECK(!routed.sample(false).instance);
    routed.button=B::Trigger;
    CHECK(!routed.sample(true).instance);
    routed.check(routed.gesture.edge(),G::Press,1,2,4);
    Fixture held;
    held.frame.hands[0].holding=1;
    held.frame.hands[0].held={55,66,77};
    CHECK(!held.sample(true).instance && !held.gesture.gripNearby() && !held.gesture.triggerNearby());
    CHECK(!held.sample(false).instance && !held.gesture.edge().instance);
}
} // namespace
int main() {
    try {
        for (auto button : {B::Grip,B::Trigger}) for (unsigned side : {Left,Right}) matrix(button,side);
        policies();
        std::printf("PASS %d deterministic player input checks\n",checks);
    } catch (const std::exception& e) { std::fprintf(stderr,"FAIL %s\n",e.what()); return 1; }
}
