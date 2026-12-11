# Blender → FrameClause

Export evaluated object and bone coordinates, a camera-aligned shot list and optional numbered PNGs directly from Blender. No Blender add-on installation, network calls or credentials are needed. The exporter runs inside Blender's Python; the FrameClause CLI runs in your regular Python environment.

## Export an existing scene

Use a JSON config like [fixture.json](fixture.json). Change the Blender object and bone names and set the intended motion checks and tolerances. Run against a trusted project file, from the Blender integration directory:

```sh
blender --background --disable-autoexec --python-exit-code 1 my-scene.blend \
  --python export_frameclause.py -- --config my-shot.json --out takes/take-02 --render
frameclause check takes/take-02/frames --sequence-fps 24 \
  --shot-list takes/take-02/shot-list.json --out reports/take-02
frameclause rig-check takes/take-02/rig.json --out reports/take-02-rig
```

Replace `24` with the actual rate (`scene.render.fps / scene.render.fps_base`); the generated shot list records it. The output must be a new directory. Omit `--render` to export telemetry or shot configuration without re-rendering. If you only have rendered media, use FrameClause's image-space checks and do not fabricate rig telemetry.

- **Shot range:** optional `start_frame` and `end_frame` override the active scene's inclusive range. Time starts at zero on the first exported frame; Blender frame 1 is not required.
- **Shot list:** each entry in `subjects` has an `id`, Blender `object` name, and `expect` (`move` or `hold`). A normalized top-left rectangle is the union of the evaluated object bounds projected into the active camera for every frame, expanded by `padding` (default 0.05). Optional `threshold` and `min_duration` are passed through. A fixed coverage rectangle is not pixel segmentation or a visibility/occlusion test; keep shots short and export each cut separately. It supports orthographic and perspective cameras with square pixels and no render border.
- **Rig:** each name in `joints` maps to an object's origin or a pose bone endpoint. Use `{"object":"Rig","bone":"foot.L","endpoint":"tail"}`; default endpoint is `head`. Positions use evaluated pose and world transforms, scaled by Blender's unit scale, in meters with Z up. Declare at least one `rig_rules` entry. Use a dedicated sole locator for floor/contact tests: ankle bone positions are usually above the surface. Author explicit contact/free-flight windows from animation intent; they cannot be inferred from joint coordinates alone. Bake physics caches first. Static root motion, invalid skeleton retarget, foot sliding, skinning artefacts and physics contacts are different problems; passing these rules doesn't certify the whole animation.
- **PNG:** `--render` writes RGB `000001.png` onward at project settings, no audio. Contact/rig reports and image-space comparisons are intentionally separate gates.

## Reproduce the Blender fixture

```sh
blender --background --disable-autoexec --factory-startup -t 2 --python-exit-code 1 \
  --python make_fixture.py -- build/fixture
for take in baseline candidate; do
  blender --background --disable-autoexec -t 2 --python-exit-code 1 \
    "build/fixture/$take.blend" --python export_frameclause.py -- \
    --config fixture.json --out "build/fixture/$take" --render
done
frameclause compare build/fixture/baseline/frames build/fixture/candidate/frames \
  --sequence-fps 8 --candidate-sequence-fps 8 \
  --shot-list build/fixture/baseline/shot-list.json \
  --candidate-shot-list build/fixture/candidate/shot-list.json --out build/video-compare
frameclause rig-check build/fixture/baseline/rig.json --out build/rig-baseline
frameclause rig-check build/fixture/candidate/rig.json --out build/rig-candidate
```

The eight-frame baseline has a frozen marker. The candidate fixes image-space motion but intentionally moves a foot marked as planted and sinks the support bone below the floor at the same time. The 55 cm bone remains intact in both. The fixture demonstrates why a better rendered picture should not bypass a rig/physics gate. It uses Workbench at 256×144 and is intended for repeatable checks, not bitwise-identical renders across Blender builds and drivers.
