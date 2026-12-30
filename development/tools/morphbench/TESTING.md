# Local qualification

Для сравнения редактора с игровым загрузчиком выполните `python -I -B qa/native.py ПУТЬ_К_player_tests.exe` из каталога расширения. Проверяются отклонение ошибочных документов, количество слотов, их ключи, центры зон и радиусы при единичном преобразовании кости. При наличии Node.js проверка включается в CTest как `player_editor_parity`.

Use Node.js 24 and Python 3.12. No package installation is required. Run in this directory.

```powershell
python -B pack.py --output $build
node qa/check.cjs
node qa/scene.cjs
& "$H\launcher\python\python.exe" -I -B qa/host.py $hands $skeleton $slots --out $newFolder --archive "$build\VRIF-Player-Slots-MorphBench-1.1.0.zip"
```

Set `H` to the unpacked Morphbench directory. Use a licensed HIMBO malehands_1.nif, its XP32 skeleton.nif (18 physics bodies, separate Pelvis), the VRIF four-slot sample and a new **private** output directory outside version control. Supply `--chrome PATH` unless the browser is on PATH. The integration test uses a disposable local plugin registry, local MorphBench server on a dynamically selected loopback port, a new headless Chrome profile, and a private download directory. The harness supplies only the add-on archive built by pack.py. No game, MO2, external assets or account are required. Do not submit live model captures with the source.

The integration test checks the separate pelvis anchor file on RC2 or automatic skeleton lookup by revision on newer hosts, copying and undoing, rejected radius and repeated ID, translation, angles, region center, draft, host-authorized JSON and ZIP downloads, reimport, and mesh surface intersection on a hand. Both downloads must provide identical JSON. The edited left waist example has X = −12.5, Z angle 90°, regionCenter = [2, 0, 0] and radius 8. Its sphere center under an identity anchor is [−12.5, 16, 0].

The offline scene checks cover late or mismatched replies, scene changes, missing rigs, ambiguous nodes, reflected frames and the legacy supplement path. The native comparison runs these checks first. To compare the separate Model Zones ESP writer with the Body Pouches 2 compiler, run Python on development/src/test/morphbench-plugin/pouch_parity.py with --body-pouches pointing at that checkout.

For release handoff, supply the add-on ZIP alongside export_anchors.py and README.ru.md. Distribute settings under SKSE/Plugins/BodySlots separately. The add-on archive goes in the MorphBench plugins directory, outside the game's Data directory.
