#pragma once

// Discussion draft. No runtime dependency, message numbers or ABI revisions reserved.
// Each provider can implement its own subset. See docs/provider-api-proposals.ru.md.
#include <cstdint>
#include <type_traits>

namespace skyrim_vr_draft {
using U = std::uint32_t;
using Id = std::uint64_t;
enum class Status : U {
    ok, unsupported, notReady, stale, invalid, tooSmall, conflict, expired, denied, pending, gap
};
enum class Side : U { unknown, left, right, center };
enum class Role : U { unknown, main, off };
enum class Phase : U { unknown, input, postIK, postPhysics, postContact };
struct Table { U bytes, revision; Id features; };
// A provider can expose multiple independent tables, e.g. input and physics.
using QueryTable = const Table* (*)(const char* tableName, U revision, U bytes);
struct Stamp {
    Id epoch, frame, monotonicNs;
    Phase phase;
    U validForUs;
};
struct Ref { U form, handle, base, reserved; };
struct Vec { float x,y,z; };
struct Pose { Vec position; float xyzw[4]; };

// VRIK. One optional, synchronous, read-only SKSE message with two phases.
// Emit before the legacy attempt callbacks, then again after resolution.
enum class HolsterState : U { attempt, completed, vetoed, failed, cancelled };
struct HolsterNotice {
    U bytes, revision;
    Id attempt;
    U slot;
    Role role;
    Side physical;
    HolsterState state;
    U occupied, itemForm;
};

// HIGGS. Physical hand masks use left=1, right=2 and both=3.
enum class Edge : U { down=1, up, lost };
enum Channel : U {
    button=1, object=2, equipment=4, support=8, gripPose=16, inertia=32,
    collision=64, feedback=128, palmGeometry=256, damage=512
};
enum HandValidity : U { tracked=1, holdKnown=2, palmKnown=4, targetKnown=8, mappingKnown=16, inputKnown=32 };
enum HandRole : U { holding=1, primaryGrip=2, supporting=4, manipulating=8 };
enum class Control : U { grip=1, trigger=2 };
struct Press {
    Stamp stamp;
    Id input, sequence;
    Side physical;
    Role role;
    Edge edge;
    Control control;
};
struct Hand {
    Side physical;
    Role role;
    U validFields, device;
    Id hold, body, gripRevision;
    Ref held;
    Pose palm, targetPalm, gripInPalm;
    U roles, availableChannels, pressedControls, reserved;
};
struct Hands { Stamp stamp; Hand side[2]; };
enum class Action : U { grab=1, store, draw, move, support, release, slotGesture, clear };
struct Offer {
    Id epoch, input, localAction, target, targetRevision;
    Action kind;
    U hands, channels, maxMs;
    Ref object;
};
struct Grant {
    Id epoch, input, operation, deadlineNs;
    U hands, channels;
};
enum class Stage : U { offered, selected, submitted, confirmed, denied, cancelled, timedOut, unknown };
enum class Event : U { decision, grabbed, handoff, dropped, stashed, consumed, supportStarted, supportEnded, lost };
struct Outcome {
    Stamp stamp;
    Id serial, input, operation, publicOwner, hold;
    Stage stage;
    Event event;
    U reason;
    Side physical;
    U channels;
    Ref object;
};
using Propose = void (*)(void*,const Press*,const Hands*);
using Execute = void (*)(void*,const Grant*,const Offer*);
struct HiggsInput {
    Table info;
    Status (*Open)(const char* provider,Id* client);
    Status (*Watch)(Id client,Propose,Execute,void* context,Id* subscription);
    Status (*CopyHands)(Id epoch,Hands*);
    Status (*OfferAction)(Id client,const Offer*,Id* operation);
    Status (*Check)(Id client,const Grant*);
    // A successful choice replaces the initial grant. Replaying the same
    // choice with the initial grant returns the same narrowed grant.
    Status (*Resolve)(Id client,const Grant* initial,const Offer* choice,Grant* active);
    Status (*GrabExact)(Id client,const Grant*,Side,const Ref*);
    Status (*SetGrip)(Id client,const Grant*,Side,Id hold,Id expectedRevision,const Pose*);
    Status (*Finish)(Id client,const Grant*,Stage,U reason);
    Status (*Cancel)(Id client,Id epoch,Id operation);
    Status (*CopyOutcome)(Id client,Id epoch,Id operation,Outcome*);
    Status (*History)(Id epoch,Id after,Outcome*,U capacity,U* count,Id* newest);
    Status (*Unwatch)(Id client,Id subscription);
    Status (*Close)(Id client);
};

// Geometry copied by the owning provider, in world-space Skyrim units.
enum class Kind : U { unsupported, sphere, capsule, roundedBox };
enum PartFlags : U { live=1, shapeKnown=2, mapped=4, approximation=8 };
enum class Origin : U { unknown, playerPhysics, npcPhysics, standIn, privateWorld };
struct Body {
    Stamp stamp;
    Ref actor;
    Id incarnation, topology, pose;
};
struct Part {
    Id key;
    Side side;
    Kind kind;
    char role[48], node[96];
    Origin provenance;
    U flags;
    Vec a,b;              // capsule endpoints or sphere center a
    Pose box;             // pose of the box center
    Vec half;             // box core, excludes rounding
    float radius;         // outer sweep radius, applied once
};
struct Selection { Ref actor; Id epoch, incarnation, topology, pose; };
using CopyBody = Status (*)(const Selection*,Body*,Part*,U capacity,U* needed);

// HIGGS optional physics table. A shape change is acknowledged after installation.
struct PalmShape { Vec half,offset; float rounding; U flags; };
struct HiggsPhysics {
    Table info;
    Status (*CopyPalm)(Id epoch,Side,Stamp*,Id* revision,PalmShape*);
    Status (*ProposePalm)(Id client,Id epoch,Side,Id expectedRevision,const PalmShape*,Id* ticket);
    Status (*AppliedPalm)(Id client,Id ticket,Id* revision,PalmShape*);
    Status (*WithdrawPalm)(Id client,Id ticket);
    Status (*CopyHeldParts)(Id epoch,Side,Id hold,Id gripRevision,Stamp*,Part*,U capacity,U* needed);
    Status (*TrackThrown)(Id client,Id epoch,Id releaseSerial,const Ref* object,const Ref* actor,Id* tracking);
    Status (*EndThrownTracking)(Id client,Id epoch,Id tracking);
};

// Physical Collision VR. Reading a pose never claims a hand or applies weight.
struct Weapon {
    Stamp stamp;
    Id equip, hold, gripRevision, publicOwner;
    Side physical;
    Role role;
    U base, channels;
    Pose grip;
};
struct Claim {
    Id id, publicOwner, deadlineNs;
    U channel, reason;
};
struct ClaimView {
    Stamp stamp;
    Id revision;
    Side physical;
    U count;
};
struct Pcvr {
    Table info;
    CopyBody CopyPlayerBody;
    Status (*CopyWeapon)(Id epoch,Side,Weapon*);
    // 0 asks for the latest complete set. Pin the revision for buffer retries.
    Status (*CopyClaims)(Id epoch,Side,Id expectedRevision,ClaimView*,Claim*,U capacity);
    Status (*Open)(const char* provider,Id* client);
    Status (*Acquire)(Id client,const Weapon*,U channels,U maxMs,Id* claim);
    Status (*MoveGrip)(Id client,Id claim,const Weapon* expected,const Pose* requested);
    Status (*Release)(Id client,Id claim);
    Status (*Close)(Id client);
};

// Precision Physic Bodies. Physical keys remain useful without a semantic tag.
struct Address { Id key; U slot, child, hasSlot, hasChild; Side side; char role[48]; };
enum class ContactPhase : U { begin=1, stay, end, invalidated };
struct Touch {
    Stamp stamp;
    Ref actor;
    Id incarnation, topology, pose, scan, serial, part, otherBody;
    ContactPhase phase;
    U flags;
    Vec point,normal;
};
using OnTouch = void (*)(void*,const Touch*);
struct Ppb {
    Table info;
    CopyBody CopyActorBody;
    Status (*CopyAddresses)(const Selection*,Address*,U capacity,U* needed);
    Status (*Subscribe)(const Selection*,OnTouch,void* context,Id* subscription);
    // "after" is an exclusive serial. Report the last completed scan even
    // when it contains no events. A gap never implies contact end.
    Status (*CopyTouches)(const Selection*,Id after,Touch*,U capacity,U* count,Id* newest,Id* scan);
    Status (*Unsubscribe)(Id subscription);
};
static_assert(sizeof(void*)==8 && sizeof(Stamp)==32 && sizeof(HolsterNotice)==40);
static_assert(std::is_trivially_copyable_v<Part> && std::is_standard_layout_v<Outcome>);
} // namespace skyrim_vr_draft
