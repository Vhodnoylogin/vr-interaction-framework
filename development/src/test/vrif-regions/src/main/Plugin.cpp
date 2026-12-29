// Test-only client. Run only in the isolated VRIF scenario, never ship in Data.
#include "AutotestPlugin.h"
#include "higgsinterface001.h"
#include "Expiry.h"
#include "../../../../../include/body_slots_client.h"
#include <mutex>
#include <utility>

namespace {
using namespace autotest::plugin;
using namespace body_slots;
using vrif_probe::Report;

const Api* registry{};
const RegionsApi* regions{};
const StockGrabApi* stock{};
CopyPlayerReceipts receipts{};

// Only the HIGGS callback touches the client and its leases. A transition
// invalidates the copy immediately. The callback reclaims the old leases.
vrif_probe::Expiry fixture;
std::mutex lock;
Report published;
std::uint64_t world{}, active{}, lastEpoch{}, lastGeneration{}, lastFrame{};
unsigned warm{};
bool connected{};
bool running{};

template<class Fn> auto query(HMODULE mod,const char* name,std::uint32_t size) {
    const auto fn=reinterpret_cast<Fn>(GetProcAddress(mod,name));
    return fn ? fn(1,size) : nullptr;
}

void afterHands() noexcept {
    std::uint64_t current;
    {
        const std::scoped_lock guard(lock);
        current=world;
    }
    if(active!=current) {
        fixture.reset();
        active=current;
        lastFrame=0;
        warm=0;
        running=false;
    }
    if(fixture.report().finished) return;
    StockGrabFrame f{sizeof(f),kStockGrabApiVersion};
    PlayerReceipts r{sizeof(r),kPlayerReceiptsVersion};
    if(stock->CopyFrame(&f)!=Status::Ok || receipts(&r)!=Status::Ok ||
       !r.generation || !f.epoch || !f.frame || r.frame!=f.frame || r.epoch!=f.epoch ||
       !f.hands[0].poseValid || !f.hands[1].poseValid) {
        warm=0;
        return;
    }
    if(f.epoch!=lastEpoch || r.generation!=lastGeneration || f.frame<=lastFrame) warm=0;
    lastEpoch=f.epoch;
    lastGeneration=r.generation;
    lastFrame=f.frame;
    if(warm<32) { ++warm; return; }
    if(!running) {
        // Wait for a deliberate open-arm pose after the first player sample.
        // The verifier also rejects any baseline predating that sample.
        const auto& l=f.hands[0];
        const auto& h=f.hands[1];
        if(l.gripDown || h.gripDown || l.holding || h.holding) return;
        float d2{};
        for(unsigned i=0;i<3;++i) {
            const auto d=l.position[i]-h.position[i];
            d2+=d*d;
        }
        if(!(d2>68*68 && d2<106*106)) return;
        running=true;
    }
    fixture.observe(*registry,*regions,f,r.generation,MonotonicNs()*1e-9);
    const std::scoped_lock guard(lock);
    if(world==current) published=fixture.report();
}

struct Observer {
    static void Reset() {
        const std::scoped_lock guard(lock);
        ++world;
        published={};
    }
    static void OnMessage(const Message& m) {
        if(m.type!=SKSE::MessagingInterface::kDataLoaded) return;
        static bool attempted{};
        if(std::exchange(attempted,true)) return;
        const auto module=GetModuleHandleW(L"BodySlots.dll");
        if(!module) return;
        registry=query<body_slots::QueryInterface>(module,"BodySlots_QueryInterface",sizeof(Api));
        regions=query<QueryRegionsInterface>(module,"BodySlots_QueryRegionsInterface",sizeof(RegionsApi));
        stock=query<QueryStockGrabInterface>(module,"BodySlots_QueryStockGrabInterface",sizeof(StockGrabApi));
        receipts=FindPlayerReceipts();
        if(!registry || !regions || !stock || !receipts) return;
        struct Request { void* (*get)(unsigned){}; } request;
        const auto* bus=SKSE::GetMessagingInterface();
        if(!bus || !bus->Dispatch(0xF9279A57,&request,sizeof(request),"HIGGS") || !request.get) return;
        auto* hg=static_cast<HiggsPluginAPI::IHiggsInterface001*>(request.get(1));
        if(!hg) return;
        hg->AddPostVrikPostHiggsCallback(afterHands);
        const std::scoped_lock guard(lock);
        connected=true;
    }
    static const char* Read(Json& out,const ActorView& view) {
        if(view.actor.GetFormID()!=0x14) return "player_required";
        Report r;
        {
            const std::scoped_lock guard(lock);
            if(!connected) return "required_api_missing";
            r=published;
        }
        out["finished"]=r.finished;
        out["passed"]=r.finished && r.released && !r.error;
        out["failure"]=r.error ? r.error : "";
        out["released"]=r.released;
        out["initialReady"]=r.initialReady;
        out["remainingReady"]=r.remainingReady;
        out["idleStale"]=r.idleStale;
        out["freshInside"]=r.freshInside;
        out["allStale"]=r.allStale;
        out["scope"]={{"world",r.epoch},{"generation",r.generation},{"devices",{r.devices[0],r.devices[1]}}};
        out["frames"]={{"baseline",r.baseline},{"idle",r.idle},{"resume",r.returned},
                       {"lastLive",r.lastLive},{"stopped",r.stopped}};
        out["expiry"]={{"oneIdleSeconds",r.gap},{"allIdleSeconds",r.silence},
                       {"oldRevision",r.revision},{"newRevision",r.expiredRevision}};
        return nullptr;
    }
};
} // namespace
AUTOTEST_PLUGIN(Observer)
