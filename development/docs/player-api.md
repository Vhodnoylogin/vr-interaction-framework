# VRIF Player Slots SDK v1

Target Skyrim VR 1.4.15 and SKSE VR 2.0.12. The SDK works with x64 C++20. The runtime uses C++23 and a VR-only CommonLib build so allocated scene nodes have their full VR size. The runtime is BodySlots.dll. Use the headers in `include/`. No import library is required. Discover the service once at SKSE DataLoaded. A missing or incompatible service leaves the consumer inactive.

```cpp
#include "body_slots_client.h"
#include <array>
void observe() {
    using namespace body_slots;
    const auto* api = FindPlayerService();
    if (!api) return;
    std::array<PlayerSlotState, kMaxPlayerSlots> slots{};
    PlayerView view{sizeof(PlayerView), kPlayerApiVersion};
    if (api->CopyState(slots.data(), kMaxPlayerSlots, &view) != Status::Ok) return;
    for (std::uint32_t i = 0; i < view.count; ++i) {
        const auto& slot = slots[i];
        if (!slot.available) continue;
        // Use slot.provider and slot.key as identity.
    }
}
```

## Slot input v1

A slot defines **where** a hand can act. VRIF samples the controller, chooses a zone, recognizes a gesture and calls that zone's registered function. The consumer decides **what** that function means. Only VRIF executes the standard inventory and placement commands. The framework uses the public APIs from the Nexus versions of VRIK and HIGGS. It cannot reserve an input across all Skyrim plugins.

Include `body_slots_input_client.h` and call `FindPlayerInput()` once at DataLoaded. A null result means this optional interface is unavailable. The old three headers and the 32-byte Player v1 table still work on their own. Use `RegisterSlot(&slot,&bindings)` once in place of `PlayerApi::RegisterSlot`. See `examples/player_input.cpp` for a complete action-only zone.

| Field | Meaning |
|---|---|
| `observe` | Optional notification of a real `Press` or `Release` on a participating button. A press can be cancelled without a release. An observation does not grant an action. |
| `grip.tap` or `trigger.tap` | Release inside within 650 ms, before the hold threshold. With a double tap registered the first tap waits for the second press window to close. |
| `*.doubleTap` | Two short taps. The gap from the first release to the second press defaults to 300 ms. The first tap cannot also fire. |
| `*.hold` | Still pressed inside at 600 ms by default. One delivery per hold. |
| `*.pull` | First observed exit while pressed, before a hold was delivered. Re-entry and release cannot fire a second command. |

Zero-initialize `PlayerBindings`, set `structSize` and bind at least one action. Set `holdMs` and `doubleTapMs` to zero for defaults or 1–15000 for an explicit interval when that gesture is bound. Both buttons share the chosen timings. A second press that becomes a hold or pull resolves as that gesture. A gesture with no handler produces no custom action.

An action-only slot omits all four inventory callbacks and can leave `contentMask` zero. Only buttons with bindings participate. For a hybrid slot supply `Accept`, `Choose`, `DidStore` and `Clear` together. Each explicit gesture overrides its matching built-in operation. Unbound Grip retains tap to stow, pull to draw and the 1.5-second layout hold. A confirmed HIGGS drop is a separate inventory operation. A pure action zone never receives it. Bindings are scoped to the registering owner. They cannot claim a VRIK holster or replace a different mod's slot.

The hand, device, button, slot and anchor are fixed on press. Different buttons cannot form a chord or a double tap. An interrupted frame sequence, a 250 ms gap, changed world, equipment conflict, menu or competing hand use can invalidate dispatch. Start again after release. VRIF samples Trigger independently of HIGGS `EnableTrigger` for opted-in zones. Filtering covers the digital button passed to Skyrim through SKSE VR. Other plugins and analog axes can still see input.

Each callback receives the registered context and a borrowed immutable `PlayerInputEvent`. Copy the event before returning. Treat `generation`, `epoch`, `physicalHand`, `instance`, `button` and `firstFrame` as a sequence identity. `frame` identifies the actual dispatch sample. Coordinates are in world units. `durationMs` measures the most recent press and excludes any wait for a double tap. `equipped` is the physical hand's raw form at the first press. Callbacks must stay short and nonblocking. Schedule gameplay effects on an appropriate later update, recheck the world and discard stale requests. Custom notifications produce no stock transfer receipts.

## Hand results

The optional `BodySlots_CopyPlayerReceipts` export keeps the 32-byte v1 service table unchanged. Resolve it once with `FindPlayerReceipts()`. A missing export leaves only `PlayerView::latest` available. Each copy is atomic. To correlate two API calls compare generation, epoch and frame before combining them.

```cpp
using namespace body_slots;
PlayerReceipts snapshot{sizeof(PlayerReceipts), kPlayerReceiptsVersion};
if (auto copy = FindPlayerReceipts(); copy && copy(&snapshot) == Status::Ok) {
    for (const auto& r : snapshot.hands) {
        if (!r.operation) continue;
        // Cache r.event.sequence per physical hand. A sequence can skip.
    }
}
```

Each hand retains one latest result per save generation. Operation IDs are process-local. A withdrawal starts with `Draw/Waiting` after a verified debit. Its final result shares the operation ID and reference handle. Only a matching HIGGS event and current identity can set `heldBy`. A catch by the other hand reports `OtherHand` and leaves the initiating hand's v1 attempt unconfirmed. A timeout or interrupted input provides no world location. A release before submission requires a nearby live world reference and clear hands to return `ReleasedToWorld`. Interrupted waits produce `Cancel/Unconfirmed` with event frame zero, visible upon resuming in the same save. Resetting the save clears the evidence. Never infer current occupancy from a historical event or retry a debit on a missing event.

## Ownership

Hands are sampled together and committed serially. Actual physical drops go first and edits go last. The physical left hand breaks equal ties. The second action rechecks external hand use, equipment and stock after the first. A shared slot, reference, native two-handed weapon or simultaneous layout edit can prevent that action. Consult the initiating hand's receipt for the reason. A busy hand discovered before any gesture was accepted generates no operation. Two copies of an eligible one-handed weapon can be drawn independently. A native two-handed weapon occupies both channels, while the raw proxy returned by an equipment adapter can occupy one.

For storage the effective content mask filters candidates before priority and distance. A callback veto ends the chosen action. Pulls and layout edits keep their original spatial target. A tap is valid only if the armed equipment and its mapping are unchanged when released.

FindPlayerService checks the v1 size, version and all three required methods. A complete table can still return Status::Unavailable from CopyState until a world frame exists. Check the result of each call.

Zero the entire destination array before replacing a Definition string with a shorter value. Every byte after the first NUL must be zero. This keeps equivalent definitions byte-identical and prevents stale suffixes from surviving a rename.

See examples/player_slot.cpp for a complete registration function. It uses a food filter and a consumer-owned selection with no input handler. Compile the example with the SDK include directory on the header search path. In a real mod, clear or restore the consumer's selection when the player changes saves.

RegisterSlot copies a PlayerSlot and its Definition during DataLoaded. Zero-initialize both, fill both structSize fields, supply a unique provider/key pair and use a process-lifetime context. The provider vrif.player is reserved. The first runtime generation closes registration. There are at most 64 slots, including up to 48 from player-slots.json. External storage slots require Accept, Choose, DidStore and Clear. Use a plain UTF-8 label, a relative mesh path or an empty holder, and requiredArmor equal to zero or a resolved armor FormID. Slot priority ranges from -100 to 100. Higher priority wins an overlap, with distance and then provider/key breaking ties.

Set flags on the Definition to kEnabled and use rig skyrimvr-humanoid-v1. Supply a skeleton node, a row-major proper rotation matrix, local position and center, positive radius, physical hand mask and content mask. Units are Skyrim units. The editor reads degrees and composes Rz * Ry * Rx. Runtime placement overrides belong to the save. A slot ID change starts a different logical assignment. Keep the same ID to retain prior customization.

Callbacks run synchronously during player updates, which can move between Skyrim jobs. Avoid blocking work, exceptions, re-entry and cross-frame engine pointers. Accept filters a runtime base FormID. DidStore runs after the framework verifies an item pickup or stow. Clear removes the consumer's assignment. Keep private filters and save migration in the consumer. Leave grip tracking, inventory transfer, previews, notification and routing to VRIF. See examples/player_slot.cpp in the SDK and the [wearable potion bag implementation](https://github.com/Vhodnoylogin/body-pouches/blob/dev/body-pouches-2/development/src/main/plugin.cpp).

Choose receives the slot context, a read-only array of PlayerStock records and a length. Each row gives the runtime base FormID, one content category and a positive count. For a physical withdrawal the count excludes units the stock adapter cannot safely separate. For equipment it is the inventory count, with hand-specific eligibility checked during equip. The collection is limited to the slot's content mask. Its order is unspecified and the pointer expires when Choose returns. Return a form from that array, or zero for no selection. VRIF skips Choose for an empty array and checks the answer before mutating inventory. Accept runs on the selected form and can veto it.

The VR-only CommonLib 3.7.0 Actor layout used in this build generated an incorrect pickup dispatch at virtual index 0xCD. The adapter uses CommonLib's cross-runtime virtual indices 0xCE for pickup and 0xA8 for drawing in VR. Keep the VR node-size check in the scene adapter. Recheck the dispatches when changing CommonLib.

One optional RegisterEquipment adapter can extend all slots without registering a zone. Prepare receives the requested base and logical offhand after conversion from physical handedness. Return the original form for native handling, a form owned by the adapter for an alternate representation, or zero for rejection. Original maps equipped forms back to inventory identities. Update reconciles plugin-owned data per generation. The separate Either Hand equipment adapter uses this contract without taking ownership of any slot.

## Observation and failure

CopyState returns one immutable snapshot by copy. BufferTooSmall reports the required count without partial rows. Unavailable covers startup, paused or incomplete frames. Compare generation, epoch and frame before correlating observations. Presence, availability, overlap and confirmed action are distinct. PlayerView.latest holds one event and sequence, with no replay. A private provider can expose its assignment separately. The SDK only reports the built-in assignment field for player-managed slots.

PlayerSlotState.presentation reports the last scene update for a holder or preview. None covers unavailable slots and empty displays. Pending means the scene has yet to report the change. Ready means the adapter successfully attached and positioned the requested model. Failed indicates a load or placement error. A gesture can change assignment before the next scene update. Check gameplay via the inventory and equipment, separately from visibility. Ready gives no guarantee of physical fit, clipping or visibility from the HMD.

The VRIK adapter observes native attempts and leaves holsters under VRIK control. HIGGS 001 provides held references, events and external grab requests. It cannot reserve a shared input window or guarantee a grab. VRIF correlates identity, physical hand, frame and equipment, and never repeats an uncertain inventory removal. ReleasedToWorld means the object was left in the world. Unconfirmed is not proof of success or permission to repeat a transfer. A holster or HIGGS storage zone overlapping the same location can still consume input. PLANCK has no required private interface.

The stock Vive map assigns the grip button to Shout and Sneak Or Jump. A late SKSEVRInterface controller callback clears only the relevant device's grip press in the game-facing copy. It anticipates a press from a free hand inside a zone, covers a grip started there through its release, and accounts for the brief HIGGS delayed input. The hand window expires without fresh player updates. Other buttons and axes are preserved. A trigger, blocked UI, changed controller or an outside grip already held on entry cannot start a new slot gesture. No global control-map, action binding or INI changes are needed. Mod-specific remapping and callback order still require integration checks.

## Source and verification

The [proposals for four upstream providers](https://github.com/Vhodnoylogin/vr-interaction-framework/blob/dev/player-slots/development/docs/provider-api-proposals.ru.md) describe optional future contracts. No proposed table or dependency is required for this SDK.

The build uses the published VRIK SDK 0.8.7 with VRIK 0.8.9 and HIGGS 1.10.10 interface 001. PLANCK 0.8.3 may be present. The header SHA-256 pins are in development/tools/build_player.py. The Body Pouches 2 selection, settings and assignment migration derive from the owner's MIT-licensed body-pouches prototype (revision f99aed20f86df49a88558ebeeddd0b46cf5faaea). The BPCH identity and BP2A migration remain local to that module. Player bindings use BSPL and resolve saved FormIDs on load. The classic Body Pouches Autotest suite targets a different plugin.

Use CMake with MSVC and the SKSE source directory containing sksevr/skse64/PluginAPI.h. The VRIK directory contains vrikinterface001.h and the HIGGS directory contains include/higgsinterface001.h. Supply offline dependency directories under DEPS using these revisions.

| Directory | Git revision |
|---|---|
| commonlibsse-src | c4ab853d095e81e3390b282d7ba01ab2f24ebf25 |
| fmt-src | 0c9fce2ffefecfdce794e1859584e25877b7b592 |
| spdlog-src | 8e5613379f5140fefb0b60412fbf1f5406e7c7f8 |
| rapidcsv-src | 68f57cc6c83d5e0992904398822453489d8dfac1 |
| nlohmann_json-src | 9cca280a4d0ccf0c08f47a99aa71d1b0e52f8d03 |

```text
python -B development/tools/build_player.py --skse SKSE --higgs HIGGS --vrik VRIK --deps DEPS --output OUT
python -I -B development/tools/package_player.py --bin OUT/native/Release --deps DEPS --output NEW_RELEASE_DIRECTORY
node development/tools/morphbench/qa/check.cjs
node development/tools/morphbench/qa/controls.cjs
python -I -B development/tools/morphbench/pack.py --kit --output NEW_EDITOR_DIRECTORY
```

The player packager produces the manager and player SDK archives. The MorphBench packager produces a separate editor ZIP and sample JSON files. Both the [Body Pouches project](https://github.com/Vhodnoylogin/body-pouches/tree/dev/body-pouches-2) and Either Hand build against the unpacked SDK in their own repositories. Each project packages its own DLL, records and documentation.

Build output must be external to the checkout. The player build enables BODY_SLOTS_PLAYER and BODY_SLOTS_STOCK_HIGGS. Run CTest and the package tests on that configuration. The SDK and MorphBench plugin install outside the game. For automated VR checks the read-only observer in development/src/test/vrif-observer belongs to a separate private test packet. Never include it in runtime archives.
