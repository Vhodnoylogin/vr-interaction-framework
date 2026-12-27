# VR Interaction Framework: name and compatibility

**VR Interaction Framework** is the product display name, replacing **Body Slots**. **VRIF Player Slots** is its player-facing build with built-in gestures and configurable slots. Older framework-only builds provide services for consumer mods. Only one build of `BodySlots.dll` may be active in a game. See [Player API v1](player-api.md) for the released-provider boundary.

The framework manages named logical regions on the player, NPCs, equipped items, world objects and temporary interaction frames. A consumer can attach actions, optional storage, visuals and saved customization to a region. HIGGS arbitrates hand use and input and owns physical execution, VRIK supplies the player pose, PPB supplies anatomical evidence, and PLANCK owns its NPC physics. The [maintained concept](https://github.com/Vhodnoylogin/body-pouches/blob/dev/body-pouches-2/development/docs/trinity-synergy/concept-en.md#responsibilities) defines those boundaries.

The earlier candidate **Interaction Regions VR** was not selected because it did not make the service's role as infrastructure clear enough. **VR Interaction Framework** is the chosen name; it is no longer a pending proposal.

## Compatibility identities

The source repository is [vr-interaction-framework](https://github.com/Vhodnoylogin/vr-interaction-framework). It contains the manager, public SDK and MorphBench editor. The optional equipment adapter is maintained separately in the either-hand repository. The wearable bag is maintained in [body-pouches](https://github.com/Vhodnoylogin/body-pouches). Existing consumers and saves continue to use the following identities.

- `BodySlots.dll`, `BodySlots.log` and `Data/SKSE/Plugins/BodySlots/`.
- `BodySlots_Query…` exports, `body_slots` namespaces, `body_slots_*.h` headers and existing SKSE messaging recipients.
- Existing provider/action keys, package formats, serialization IDs and save records.
- Existing build and test target names, binary compatibility strings and historical tags.

Newly generated archive filenames use `VRInteractionFramework-runtime-<label>.zip` and `VRInteractionFramework-sdk-<label>.zip`. Internal runtime paths retain their compatibility names. Existing `BodySlots-…` archives, receipts, hashes and source revisions are historical evidence and are not renamed or requalified. Any future technical rename requires its own consumer and save migration.
