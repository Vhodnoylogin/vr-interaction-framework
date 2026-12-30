#pragma once
// Private, transient clients of the actual Regions v1 API. No player actions.
#include "../../../../../include/body_slots_regions_api.h"
#include "../../../../../include/body_slots_stock_grab_api.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstring>

namespace vrif_probe {
using namespace body_slots;
using Id=std::uint64_t;
struct Report {
    Id epoch{},generation{},baseline{},idle{},returned{},lastLive{},stopped{},revision{},expiredRevision{};
    unsigned initialReady{},remainingReady{},idleStale{},freshInside{},allStale{},devices[2]{};
    double gap{},silence{};
    bool finished{},released{};
    const char* error{};
};

class Expiry {
    struct Client {
        Id token{};
        InteractionRegionRecord regions[4]{};
    };
    Client clients[8]{};
    const Api* api{};
    const RegionsApi* spatial{};
    Id reader{};
    float origin[3]{};
    std::array<RegionObservation,64> rows{};
    double start{},lastTime{},idleSince{},silentSince{};
    Id prior{};
    Report result{};
    static RegionsView view() { return {sizeof(RegionsView),kRegionsApiVersion}; }
    bool empty() const {
        auto v=view();
        return spatial->CopyRegions(reader,0,nullptr,0,&v)==Status::Ok && v.count==0 &&
               v.epoch==result.epoch && v.saveGeneration==result.generation &&
               spatial->CopyObservations(reader,0,nullptr,0,&v)==Status::Ok && v.count==0;
    }
    void finish(const char* error) {
        result.finished=true;
        result.error=error;
        bool clean=true;
        for(auto& c:clients) if(c.token) {
            if(api->ReleaseClient(c.token)==Status::Ok) c.token=0;
            else clean=false;
        }
        if(reader) {
            if(!empty()) clean=false;
            if(api->ReleaseClient(reader)==Status::Ok) reader=0;
            else clean=false;
        }
        result.released=clean;
        if(!clean && !error) result.error="cleanup";
    }
    bool initialize(const StockGrabFrame& f) {
        if(api->RegisterObserver(&reader)!=Status::Ok || !empty()) return false;
        for(unsigned j=0;j<3;++j)
            origin[j]=(f.hands[0].position[j]+f.hands[1].position[j])/2;
        for(unsigned k=0;k<8;++k) {
            auto& c=clients[k];
            InteractionRegionSpec s{};
            s.structSize=sizeof(s);
            s.anchorKind=unsigned(RegionAnchorKind::World);
            s.shape.structSize=sizeof(s.shape);
            s.shape.kind=unsigned(ZoneShapeKind::Sphere);
            s.shape.radius=64;
            s.dwellSeconds=.08;
            s.maxSampleAgeSeconds=.15;
            s.maxSampleSkewSeconds=.01;
            s.maxContinuityGapSeconds=.15;
            std::snprintf(s.provider,sizeof(s.provider),"vrif.probe.%u",k);
            if(api->RegisterClient(s.provider,&c.token)!=Status::Ok) return false;
            for(unsigned n=0;n<4;++n) {
                std::snprintf(s.key,sizeof(s.key),"zone.%u",n);
                s.shape.center[2]=float(n);
                if(spatial->UpsertRegion(c.token,&s,0,&c.regions[n])!=Status::Ok) return false;
            }
        }
        return true;
    }
    RegionSampleSource source(const char* name,Id identity) const {
        RegionSampleSource s{};
        std::snprintf(s.provider,sizeof(s.provider),"vrif.probe");
        std::snprintf(s.source,sizeof(s.source),"%s",name);
        s.generation=result.generation;
        s.identity=identity;
        s.sampleId=s.frame=prior;
        s.epoch=result.epoch;
        s.saveGeneration=result.generation;
        s.timeSeconds=lastTime;
        s.units=unsigned(RegionUnits::SkyrimWorld);
        return s;
    }
    bool publish(const Client& client,const StockGrabFrame& hands) const {
        RegionEvaluation batch[8]{};
        unsigned n=0;
        RegionEvaluationFrame f{sizeof(f),0,result.epoch,result.generation,prior,lastTime};
        for(const auto& zone:client.regions) for(unsigned j=0;j<2;++j) {
            auto& e=batch[n++];
            e.structSize=sizeof(e);
            e.regionId=zone.regionId;
            e.expectedRegionRevision=zone.revision;
            e.anchor.structSize=sizeof(e.anchor);
            e.anchor.valid=e.probe.valid=1;
            e.anchor.kind=zone.spec.anchorKind;
            e.anchor.source=source("origin",zone.regionId);
            auto& t=e.anchor.world;
            t.scale=t.rotation[0]=t.rotation[4]=t.rotation[8]=1;
            std::copy_n(origin,3,t.position);
            e.probe.structSize=sizeof(e.probe);
            e.probe.source=source("hand",hands.hands[j].device);
            std::copy_n(hands.hands[j].position,3,e.probe.world);
        }
        auto v=view();
        return spatial->Publish(client.token,&f,batch,n,&v)==Status::Ok;
    }
    struct Counts { unsigned ready{},idleReady{},stale{},inside{},staleOther{}; Id revision{}; };
    bool count(Counts& c) {
        auto v=view();
        if(spatial->CopyObservations(reader,0,rows.data(),64,&v)!=Status::Ok ||
           v.count!=64 || v.epoch!=result.epoch || v.saveGeneration!=result.generation) return false;
        c.revision=v.revision;
        for(const auto& row:rows) {
            bool idle=false;
            for(const auto& r:clients[7].regions) idle|=row.regionId==r.regionId;
            const bool waiting=result.baseline && !result.returned && idle;
            const auto frame=waiting ? result.baseline : result.lastLive ? result.lastLive : prior;
            if(row.evaluated.frame!=frame || row.probe.source.frame!=frame ||
               row.anchor.source.frame!=frame || row.evaluated.epoch!=result.epoch) return false;
            switch(RegionSpatialState(row.state)) {
            case RegionSpatialState::Ready: ++c.ready; if(idle) ++c.idleReady; break;
            case RegionSpatialState::Unavailable:
                if(row.unavailableReason!=unsigned(RegionUnavailableReason::Stale) ||
                   row.enteredAtSeconds!=0 || row.dwellElapsedSeconds!=0) return false;
                if(idle) ++c.stale; else ++c.staleOther;
                break;
            case RegionSpatialState::Inside: if(idle && !row.dwellElapsedSeconds) ++c.inside; break;
            case RegionSpatialState::Dwelling: break;
            default: return false;
            }
        }
        return true;
    }
public:
    const Report& report() const { return result; }
    void reset() {
        if(!result.finished && reader) finish("world changed");
        if(reader) return;
        for(const auto& client:clients) if(client.token) return;
        result={};
        prior=0;
    }
    void observe(const Api& registry,const RegionsApi& regions,const StockGrabFrame& f,Id generation,double now) {
        if(result.finished || !f.epoch || !f.frame || !generation || !(now>0) || !std::isfinite(now)) return;
        if(prior && (result.epoch!=f.epoch || result.generation!=generation)) return finish("scope");
        if(f.frame==prior) return;
        if(prior && (f.frame<prior || now<lastTime || now-start>10)) return finish("clock");
        if(!f.hands[0].device || !f.hands[1].device || f.hands[0].device==f.hands[1].device ||
           !f.hands[0].poseValid || !f.hands[1].poseValid) return;
        if(!prior) {
            api=&registry; spatial=&regions;
            result.epoch=f.epoch; result.generation=generation;
            for(unsigned i=0;i<2;++i) result.devices[i]=f.hands[i].device;
            start=now;
            if(!initialize(f)) return finish("register or non-empty view");
        }
        for(unsigned i=0;i<2;++i)
            if(result.devices[i]!=f.hands[i].device) return finish("device");
        prior=f.frame;
        lastTime=now;
        Counts c{};
        if(result.lastLive) {
            if(now-silentSince<.20) return;
            result.silence=now-silentSince;
            result.stopped=prior;
            auto v=view();
            if(spatial->CopyObservations(reader,result.revision,rows.data(),64,&v)!=Status::Conflict ||
               v.revision<=result.revision || !count(c) || c.revision!=v.revision) return finish("pinned expiry");
            result.expiredRevision=v.revision;
            result.allStale=c.stale+c.staleOther;
            return finish(result.allStale==64 ? nullptr : "stale count");
        }
        const bool paused=result.baseline && !result.idle;
        for(unsigned k=0;k<(paused ? 7u : 8u);++k)
            if(!publish(clients[k],f)) return finish("publish");
        if(result.idle && !result.returned) result.returned=prior;
        if(!count(c)) return finish("evidence");
        if(!result.baseline) {
            if(c.ready==64) {
                result.baseline=prior;
                result.initialReady=c.ready;
                idleSince=now;
            }
        } else if(paused) {
            if(prior-result.baseline<45) return;
            result.idle=prior;
            result.gap=now-idleSince;
            result.remainingReady=c.ready-c.idleReady;
            result.idleStale=c.stale;
            if(result.gap<=.15 || result.remainingReady!=56 || c.stale!=8) return finish("idle count");
        } else if(prior==result.returned) {
            result.freshInside=c.inside;
            if(c.inside!=8 || c.ready!=56) return finish("resume");
        } else if(c.ready==64) {
            result.lastLive=prior;
            result.revision=c.revision;
            silentSince=now;
        }
    }
};
} // namespace vrif_probe
