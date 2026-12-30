# Player input in Skyrim VR

Use the [private slot observer](../vrif-observer/README.md) with Skyrim Autotest VR 0.6.4. The [results](validation.ru.md) distinguish the checks in a running game from the process exit. The two scenarios exercise different paths.

* **Player preset** uses a standalone VRIF install plus the example from its archive. Copy only `docs/VRIF-Player-Slots/examples/player-controls.json` to `SKSE/Plugins/BodySlots/player-controls.json` in a higher-priority settings mod. Leave the bundled slot definitions in effect. One real iron sword must be stowed using Grip and equipped again using Trigger in the same right belt slot.
* **SDK** uses stock settings plus the test consumer in this directory. It registers one action-only sphere exactly on the right belt with higher priority. The eight distinct C++ callbacks and the raw edge observer record their arguments. They do not touch inventory. The private DLL belongs only in the SDK scenario.

Neither scenario requires Body Pouches 2 or Either Hand. Use an empty local-save profile in right-handed mode and the same calibration as the observer's Realm of Lorkhan scenario. Set up a separate runtime and the normal launch queue. Never put a test DLL in a player distribution.

## Prepare

Build and prepare `VRIFSlotObserver` as described in its guide. Below, `OBSERVER` denotes that prepared packet. Supply absolute paths. Use a fresh output location for each packet, scenario and run. Run the following commands from this directory in an MSVC x64 environment.

```text
python -I -B test_input.py
python -I -B scenario.py OBSERVER PRESET.json
python -I -B SDK/plugin.py build . --toolchain TOOLCHAIN_JSON --output BUILD
python -I -B SDK/plugin.py prepare . --edition vr --target 0x14 --dll BUILD/VRIFInputTest.dll --module GAME_PACKAGE/SKSE/Plugins/BodySlots.dll --output CONSUMER
python -I -B scenario.py OBSERVER GESTURES.json --consumer CONSUMER
```

Append the observer packet's prepared `test_extensions` and `staged_plugins` to each profile's configuration. Add the consumer packet's two lists only to the SDK configuration. Pin actual VFS winners, including the controls example in the preset profile. Keep local save custody and the driver checks enabled. Run `config-check` for the matching scenario, then the managed run. Retain the outer JSON response for the queue check.

## Verify before cleanup

`PACKAGES` holds the tested release archives and `SHA256SUMS.txt`. Use the same binary in the packet and in the MO2 profile.

```text
python -I -B verify.py PRESET_RUN --managed-result PRESET_RESULT.json --release PACKAGES --preset
python -I -B verify.py SDK_RUN --managed-result SDK_RESULT.json --release PACKAGES
```

Publishing a pose proves only the input request. The current driver acknowledgement may still describe the previous command. The verifier checks the requested masks and publication order, then the real VRIF events and actual equipment or the independent consumer history. A single sample between the two short presses can take longer than the hold threshold. Keep the button changes together and verify the recorded sequence after release.

Treat a zero exit from the verifier as a full pass. A failed shutdown is reported even if all in-game effects matched. Record the outcome and actual providers, confirm restoration, original saves and queue closure before removing the run. Never discard a pending recovery.
