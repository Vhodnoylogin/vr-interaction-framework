# VRIF Player Slots for Skyrim VR

Try a plain iron sword first. Equip it, move that hand to your hip until you feel a short pulse, then tap Grip and release inside the slot. The sword stays in your inventory. To equip it again, bring a free hand into the slot, hold Grip and pull away before the second pulse.

This is an alpha build. Use a fresh MO2 profile and back up both the ESS and SKSE files. Stock HIGGS 1.10.10 has crashed during shutdown in virtual-controller tests, including a control without VRIF, PLANCK or VRIK. Save before quitting. Results from a physical headset may differ.

## Install

1. Use Skyrim VR 1.4.15, SKSEVR 2.0.12, the Visual C++ x64 runtime and VR Address Library for SKSEVR.
2. Install the public Nexus versions of VRIK Player Avatar 0.8.9 and HIGGS 1.10.10 with their own requirements. Activate `vrik.esp` and `higgs_vr.esp`. Keep `EnableGrip = 1`. PLANCK 0.8.3 is optional.
3. Install the Player Slots ZIP as a separate mod. Check that only one copy of `SKSE/Plugins/BodySlots.dll` wins in MO2. VRIF adds no ESP. Launch through SKSEVR.
4. Keep the developer SDK and the MorphBench plugin outside the game. No other slot mod is required. Remove any previous experimental Body Slots runtime.

## Default controls

The two waist slots follow the pelvis and the two chest slots follow the upper spine. Both hands can use each slot. A short vibration marks entry. Leave space between VRIF slots and VRIK holsters.

| Goal | Gesture |
|---|---|
| Store a weapon, shield or torch | Equip it and tap Grip within 650 ms inside a slot. |
| Store a loose item | Hold it with HIGGS. Release Grip inside a slot and check that the item reached your inventory. |
| Draw | Enter free of HIGGS objects, press Grip inside and pull out before the adjustment pulse. Keep holding through the handoff. |
| Move | Hold Grip inside for 1.5 seconds. After the pulse, move the hand and release at the new spot. |
| Clear and reset | Hold for at least 3 seconds and release inside the original slot. Inventory is preserved. |
| Cancel before dispatch | Open a menu, or press Trigger during the grip gesture with HIGGS `EnableTrigger = 1`. |

Slots remember an item type. Multiple copies can differ in tempering or enchantment. Try common, replaceable items. VRIF uses ordinary Skyrim equipment for weapons and HIGGS for physical handoffs. Loose items must be eligible for safe removal. Some potion instances are supported. Quest items and hotkeyed bottles are excluded from dispensing. If a grab is unconfirmed, check both hands and the ground. VRIF does not debit a second copy to retry.

Each available model is displayed while a spare copy remains in inventory. Two hands can use separate slots together. A shared slot accepts one action per frame. Physical drops take precedence over taps and layout edits. If two hands tie, the left hand goes first. A native two-handed weapon needs both hands.

## Layout

Install the optional VRIF Player Slots 1.2.0 extension in [MorphBench](https://www.nexusmods.com/skyrimspecialedition/mods/194795). Start with the four included slots or use **Открыть JSON** to select both `player-slots.json` and `player-controls.json` from your active `SKSE/Plugins/BodySlots` folder. Select a slot. Open **Положение** for layout or **Действия** to assign actions to the eight Grip and Trigger gestures.

Choose **ZIP для MO2** and download the prepared file in MorphBench. Install that settings archive after Player Slots in MO2. It overrides both files. To keep an existing controls-only override, export **Слоты JSON** alone to the same folder instead. Keep slot IDs stable. Saved positions override the file until reset. Restart the game after edits.

Layout format 1 accepts up to 48 slots. Use local Skyrim units for positions, centers and radii. Angles are in degrees applied in X, Y, Z order. The hand filter accepts `left`, `right` or `both`. Categories are `weapon`, `shield`, `torch`, `potion`, `food`, `tool` and `other`.

## Optional button mapping

Copy `docs/VRIF-Player-Slots/examples/player-controls.json` into a higher-priority mod at `SKSE/Plugins/BodySlots/player-controls.json` to try the sample. Keep only the controls file in this override and check which mod supplies it if you install a combined settings archive. The sample enables the following actions.

| Zone | Grip | Trigger |
|---|---|---|
| Left waist | Double tap equips the assigned gear. Other actions keep their defaults. | Tap to inspect, double tap to stow, hold to adjust, pull to equip. |
| Right waist | Default controls | Tap to equip, hold for 700 ms to inspect. |

A custom file can contain only the changes you want.

```json
{
  "version": 1,
  "language": "auto",
  "defaults": { "doubleTapMs": 300 },
  "slots": { "waist.right": { "trigger": { "tap": "inspect" } } }
}
```

Use `auto` for Russian notifications on a Russian Skyrim installation and English elsewhere. Force `ru` or `en` if the language setting is missing. Custom labels are preserved. Each entry in `slots` inherits `defaults` and addresses a player slot by ID. Settings do not remap other mods' slots.

| Action | Supported gestures |
|---|---|
| `inspect` | Any. Show the slot and its current assignment. |
| `equip` | Any. Equip a weapon, shield or torch. Loose item withdrawal is blocked. |
| `stow` | `tap`, `doubleTap` or `hold` inside the slot. |
| `draw` | Grip `pull` or Grip `hold` only. HIGGS requires a held grip for a physical handoff. |
| `edit` | `hold` only. Adjustment always starts at 1.5 seconds. The 3-second reset still applies. |
| `none` | Any. Remove the binding. Actual HIGGS object release remains separate. |

Each gesture belongs to `grip` or `trigger`. Hold takes effect once while the button is down inside. Pull requires leaving while pressed, before Hold fires. A tap ends inside within 650 ms and before Hold. Double tap waits up to `doubleTapMs` from the first release to a new press, so it delays a single tap on that button. A second hold or pull replaces the pending tap. The defaults are `holdMs` 600 and `doubleTapMs` 300. Both accept whole milliseconds from 1 to 15000. A missing file uses the old controls. A malformed file is discarded as a whole and logged.

## Compatibility

Input belongs to the physical hand. A menu, tracking gap, busy hand, conflicting press or changed world can cancel a gesture. Release and start again. VRIF filters a participating digital button for Skyrim through SKSE VR. Other plugins and trigger axes may still see it. Begin ordinary actions outside the zones. VRIF leaves VRIK settings alone.

HIGGS two-handed use takes priority. With Physical Collision VR installed, this build reads public hand claims. A claim can block both hands in left-handed mode because side mapping is unavailable. PCVR is optional. A separate test with PCVR M5.2.1 body collision enabled also crashed at exit. VRIF never changes its settings.

Check `SKSE/Plugins/BodySlots/BodySlots.log` in the virtual Data directory if a slot is missing. Check the skeleton node, JSON syntax, winning file providers and HIGGS settings. The optional C++ SDK includes examples of an inventory slot and an action-only zone.
