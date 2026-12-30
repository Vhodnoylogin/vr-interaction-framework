# VR Interaction Framework

**VRIF Player Slots** is the playable Skyrim VR build. It supplies four configurable player slots out of the box. The optional [Body Pouches 2](https://github.com/Vhodnoylogin/body-pouches/tree/dev/body-pouches-2) provides a wearable potion bag. Either Hand adds two-handed weapons and shields to the same slots. Both consume the same [Player API v1](development/docs/player-api.md).

In [VRIF Player Slots 1.2.0 for MorphBench](development/tools/morphbench/README.ru.md), select a slot, open **Действия** and assign its eight gestures. **ZIP для MO2** exports `player-slots.json` and `player-controls.json` together. You can also edit either file separately. Each slot can recognize Grip and Trigger taps, holds, double taps and pulls. Mods can bind callbacks to their own zones through the optional [input API](development/docs/player-api.md#slot-input-v1). The SDK includes a [standalone example](development/examples/player_input.cpp).

This repository builds the manager, C++ SDK and MorphBench editor. The manager works on its own. Body Pouches 2 and Either Hand each have a separate repository and installer. The test observer also checks their interactions with the manager.

Start with the [installation and controls guide](development/docs/player-slots.md) ([русский](development/docs/player-slots.ru.md)) and the [MorphBench slot editor](development/tools/morphbench/README.ru.md). Build with `development/tools/build_player.py` and package with `development/tools/package_player.py`. The playable build uses the published VRIK and HIGGS interfaces. PLANCK 0.8.3 was present in gameplay trials. It retains `BodySlots.dll`, SDK names, exported functions, messaging recipients, install paths and persistent provider keys for compatibility. See the [naming policy](development/docs/naming.md).

### Player Slots 0.4.0-alpha.1

With the default settings, Grip handles storage, drawing and placement. Trigger has no slot action. For a first experiment with Trigger, try the [example mapping](development/docs/player-slots.md#optional-button-mapping). A binding belongs to a specific slot and button. The framework can filter a digital press for Skyrim. Analog axes, other plugins and native holsters may still respond.

In Skyrim VR with virtual Vive controllers, the SDK test zone received all eight gestures. The player preset equipped a stored sword on a Trigger tap without a companion plugin. In separate runs Body Pouches 2 accepted and returned a potion and Either Hand checked both hands against the real number of greatswords. **All six processes crashed during shutdown on the tested stock stack.** This is an alpha for isolated testing. See the [per-run outcomes](development/src/test/vrif-input/validation.ru.md) and [reproduction steps](development/src/test/vrif-input/README.md).

### Earlier gameplay evidence

In Skyrim Autotest the earlier standalone build completed the 46-step MorphBench layout check. With both companions installed, the 122-step test restored a filled bag, a shield and a greatsword from one save. The VR test environment reproduced an access violation during process shutdown with HIGGS 1.10.10, including a control with VRIK and HIGGS without VRIF, its add-ons, PLANCK or the optional test observers. Gameplay observations and a successful process exit are separate checks. See the [observed results and limitations](development/src/test/vrif-observer/validation.ru.md) and [gameplay checks](development/src/test/vrif-observer/README.md).

## Earlier framework builds and extended integration

The following development history includes integration with experimental provider APIs. These features have separate build options and are outside the Player Slots runtime.

VR Interaction Framework owns definitions, stable keys, saved placement, body/equipment binding, zones, activation, content-provider dispatch and presentation. VRIK supplies the body and virtual-hand observations; HIGGS supplies authoritative hand states, input arbitration and granted physical operations. Offline visual authoring belongs in the Slots mode of [Morphbench](https://github.com/Vhodnoylogin/morphbench).

VR Interaction Framework recognizes named player, NPC, equipment, world and transient regions, with hysteresis, dwell and stale-source invalidation. A mod can offer an action using the actual HIGGS palm and resolved input in that region. HIGGS chooses the action and authorizes its executor. The winning binding can receive the matching release after its short grant expires. A separate optional dwell binding submits a buttonless action to the same HIGGS shared decision window; it never synthesizes a button or runs a competing fallback. The native HIGGS mouth/stash detector retains its standalone fallback. [Interaction regions](development/docs/interaction-regions.md) · [Region actions and provider bindings](development/docs/region-actions.md)

For an NPC pocket, the owner can bind a PLANCK actor/body identity directly. VR Interaction Framework reads the moving body on the game main thread and compares its transform with the HIGGS palm. PPB can supply separate grouped evidence about a particular anatomical child. The SDK includes a complete binding and removal example. [NPC pocket](development/examples/npc_pocket_binding.cpp)

The [0.2.0-rc.4 candidate packaging recipe](development/docs/release-candidate.md) separates the native runtime and the mod-author SDK. See [release readiness](development/docs/release-readiness.md) for verification and remaining qualification. Gameplay qualification is pending. The compact HIGGS grip example belongs to an earlier proposal and is not provided by the current full HIGGS contract.

The separate [in-game API test consumer](development/src/test/game_fixture/README.md) and [bounded subject plan](development/src/test/autotest_subject.py) prepare real routed input, matching release, save/load and NPC-body replacement checks. The [scene compiler](development/src/test/autotest_fixture_generator.py) creates one disposable vanilla-asset NPC in QASmoke from the owner's Skyrim.esm. These fixtures are excluded from the runtime archive; building them does not establish gameplay qualification.

The [runtime API](development/docs/runtime.md), [slot extensions](development/docs/runtime-extensions.md) and [independent game adapter](development/docs/game-adapter.md) implement sphere/capsule/box zones, atomic wearable slot sets, source-aware behavior/action contracts, saved form/keyword/form-list filters, HIGGS-authorized rigid dragging, correlated content receipts, removable callbacks and save-scoped customization. The native DLL builds against the released HIGGS 001 SDK for [spatial observation](development/docs/game-adapter.md#released-higgs-and-planck) with the released VRIK. Button-driven slot actions require the additive HIGGS hand/routing API. Gameplay qualification is pending for both provider configurations.

The additive [content-observation API](development/docs/content-observation.md) lets an instance owner publish its already observed logical assignment/stock for previews, with epoch/save/content revision checks and no invented inventory receipt. Unsettled action reservations survive local callback cancellation and bounded history pressure until a factual outcome resolves them.

The optional [ordinary inventory provider SDK helper](development/docs/ordinary-inventory-provider.md) composes those public slot contracts with HIGGS's shared native inventory executor. A consumer supplies selection/acceptance policy and content projection; it reuses asynchronous selection, transactions and actual grip/release receipts without implementing its own pickup or inventory mutation machinery.

The current source adds opt-in pre-drop storage and deferred pull-out withdrawal for consumers such as Body Pouches2. Accepted draws are isolated from unrelated slot changes, and factual transfer settlement is separate from optional original-grip continuation. HIGGS supplies a separate held-release intent and factual inventory-grip continuation; Framework owns spatial eligibility and deferred-source validation. Old behavior/game tables remain exact. These additions have not been tested or qualified in game.

The inventory SDK also distinguishes an operation's logical save from its physical world epoch. Confirmed source retirement can drain unstarted work without a vanished content mirror; uncertain mutations remain in recovery. Exact terminal receipts survive cleanup retries, and the captured save generation supports consumer assignment checks. GameApi3 exposes actual spatial observation time so storage and withdrawal can reject stale sources before transfer admission. See the [lifecycle contract](development/docs/ordinary-inventory-provider.md#save-scope-terminal-receipts-and-cleanup).

Build the native adapter with `python development/tools/build_game.py --sdk-root <public-SKSE-source> --higgs-root <synergy-HIGGS-checkout> --output <external-directory>`. `development/tools/build.py` remains the headless foundation/SDK fixture. See the adapter page for dependency pins, provider registration, phases and remaining limits.

The historical [0.1.0 Nexus draft packaging](development/docs/release-draft.md) separates the unchanged runtime DLL from a mod-author SDK/example archive. Its label `0.1.0-alpha.1` does not change the existing plugin/ABI versions. VR Interaction Framework code, SDK and examples are available under the [MIT License](LICENSE). Third-party dependencies and assets retain their respective licenses.

The separate [configuration API](development/docs/configuration.md) stores save-scoped placement overrides without changing authored defaults or the original definition ABI. It exposes effective copied placement and eligibility, with provider/key persistence and revision-checked edits. This service remains definition-scoped; instance-specific placement uses the separate table below.

The additive [instance API](development/docs/instances.md) supports transient equipment-provider-owned logical instances of existing definitions, with independent activation, pinned template revisions and coherent copied effective placement. Equipment keys come from the caller. Separate runtime/extension tables provide equipment-node bindings, previews and set publication; content executors retain inventory operations and assignment persistence.

The separate [atomic activation table](development/docs/instance-activation.md) changes requested activation for a bounded set of one writer's existing instances in one revision-checked transaction. It permits deactivation of missing/changed templates without repinning them, preserves old ABI layouts and saved state, and does not infer worn equipment or presentation eligibility.

The separate [saved instance configuration API](development/docs/instance-configuration.md) stores stable-keyed position, rotation, access-region and enabled overrides, including dormant equipment keys. Its configured copies compose after definition-scoped overrides while old instance copies keep their inherited semantics. BSCI placement records and BSCF definition records load as one validated batch; runtime activation, handles and item assignments are not saved.

The additive [native14 placement compatibility service](development/docs/native-placement.md) owns the original fourteen raw local poses when VRIK explicitly attaches. It preserves their existing global INI persistence and does not mix them with per-save customization or generic registry identities. Native interaction/rendering and old equipment arrays remain in VRIK.

The separate [native14 policy service](development/docs/native-policy.md) owns per-slot visibility, physical-hand restrictions, six legacy weapon-class filters and hover-haptic preferences. Public copied observations are read-only; the compatibility owner commits complete revision-checked banks. Both native services retain their existing persistence semantics and remain distinct from generic slot instances.

The [source provenance note](development/docs/source-provenance.md) records the bounded history review before opening this repository. The original fourteen-slot compatibility banks are optional; reconstructed VRIK implementation remains separate.

The only maintained architecture concept and its [implementation ledger](https://github.com/Vhodnoylogin/body-pouches/blob/main/docs/trinity-synergy/implementation-status.md) are in [Body Pouches](https://github.com/Vhodnoylogin/body-pouches/tree/main/docs/trinity-synergy). This repository documents its own implemented contracts.

## Repository layout

Run build commands from the checkout root with a fresh external build directory.
The CMake entry point remains here. Public headers live in development/include/,
consumer examples in development/examples/, and the HIGGS source manifest in
development/cmake/. The packaged SDK still exposes include/, examples/ and tools/
directly. The standalone MSVC build requires C++20 or later.

The [architecture snapshot](architecture/graph/graph-snapshot.json) and companion
records moved unchanged from docs/development/ at
9a3a86ff48e72146bea118f82e54b587ab2e9503. Resolve historical paths against
the revision recorded in each source. Former top-level C++ sources under src/
and compatibility headers now live under development/src/main/. Both test trees
are combined under development/src/test/.
