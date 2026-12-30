# Multi-client Regions v1 test for Skyrim VR

Use only in the dedicated new-game test profile described in the [player tests](../vrif-observer/README.md). This fixture is excluded from the product and its SDK. Its HIGGS 001 post-update callback creates eight temporary VRIF clients and an observer in an otherwise empty Regions registry. The Autotest read method only copies the resulting report. Polling does not advance the test.

## Prepare

Start with the combined scenario and configuration from the player tests. Use the same final VRIF DLL, public HIGGS header and Nexus DLL. The compiler needs the include directories from the AutotestHiggs toolchain, including the HIGGS compatibility types. From this directory run the following commands with absolute output paths outside the game and MO2.

```text
python -I -B SDK/plugin.py build . --toolchain TOOLCHAIN_JSON --output PROBE
python -I -B SDK/plugin.py prepare . --edition vr --target 0x14 --dll PROBE/VRIFRegionProbe.dll --module RELEASE/BodySlots.dll --module NEXUS/higgs_vr.dll --output PACKET
python -I -B make_scene.py COMBINED.json PACKET REGIONS.json
```

Append the staged plugin and extension from PACKET/config-fragment.json to a copy of the full configuration. Add the VFS pin for SKSE/Plugins/VRIFRegionProbe.dll with its exact SHA-256 and resolved staging destination. Keep all existing pins including the two exclusions for VR Havok Exit. Use config-check and a managed run through the common Launch Queue with the isolated profile. When the queue closes use the captured JSON response and the package directory containing SHA256SUMS.txt.

```text
python -I -B verify_scene.py RUN MANAGED.json PACKAGES PROBE/VRIFRegionProbe.dll
```

To reproduce the longer check, generate the player scenario with `--case potion --direct-grip --close-hands --suite full --higgs-packet HIGGS_PACKET --bag-form RUNTIME_ID`. Supply that JSON in place of COMBINED.json and pass `--then-close-hands` to make_scene.py. The six startup steps are followed by the bag and independent HIGGS observations. The verifier reports the initiating hand and the actual holder separately. Do not infer an interception from two grip buttons or nearby hand poses. Grip outside a slot may operate the game's sneak control.

## Measurements

In 1.1.0 the scenario uses an open-arm pose after the initial player snapshot. The callback waits for two open, empty hands 68–106 Skyrim units apart after warmup. Their midpoint defines a stationary origin. Four world-space spheres per client sample the two tracked VRIK hands. The fixture issues no control input, inventory request, physics change, slot edit or saved-game write.

1. All 64 pairs must pass an 80 ms dwell. Client eight then skips 45 player frames, exceeding the 150 ms age limit.
2. Its eight pairs must retain their original source frame with unavailable/stale status and zero dwell. The other 56 must remain ready.
3. On resuming, all eight must start inside with zero dwell. After all 64 are ready, stop every publisher for at least 200 ms.
4. A copy pinned to the last fresh revision must report conflict. The new view must contain 64 stale rows. Releasing the eight writers must empty both views. Release the observer too.

The game reports actual frame numbers and elapsed times. The verifier requires the entire test interval to fall between two player snapshots in the same world, with no player operation. Version 1.0.0 could run during world startup and only established API behavior during that interval. A failed shutdown remains an overall failure even after correct measurements. Record the findings in [validation.ru.md](../vrif-observer/validation.ru.md) before removing restored run files.
