# Capture and check a Three.js animation

This single-shot capture helper runs a **trusted local** Three.js scene at explicit presentation times. It produces numbered PNGs, projected-object bounds at each sample in `timeline.json`, and a FrameClause `shots.json` contract. It does not automate a public browser or depend on wall-clock frame timing.

## Reproduce a fixed render

Requirements: Node.js 20+, a Chromium/Chrome or Chrome Headless Shell binary, FFmpeg for MP4 encoding, and FrameClause. Three.js r187 is pinned; Chrome's path is explicit.

```sh
npm ci
export CHROME_PATH=/absolute/path/to/chrome
node capture.mjs --out frozen --variant freeze
node capture.mjs --out moving --variant move

ffmpeg -v error -framerate 12 -i frozen/frames/frame-%06d.png -an -c:v libx264 -pix_fmt yuv420p frozen/render.mp4
ffmpeg -v error -framerate 12 -i moving/frames/frame-%06d.png -an -c:v libx264 -pix_fmt yuv420p moving/render.mp4

frameclause compare frozen/render.mp4 moving/render.mp4 --shot-list moving/shots.json --out comparison --json
node verify.mjs frozen moving comparison/compare.json
```

On FrameClause v0.5, test the exported numbered PNGs directly without making intermediary video:

```sh
frameclause compare frozen/frames moving/frames --sequence-fps 12 --candidate-sequence-fps 12 --shot-list moving/shots.json --out sequence-compare --json
node verify.mjs frozen moving sequence-compare/compare.json
```

The comparisons use the **same** regions, thresholds and sampling. A deliberately frozen orange courier is reported from `0.000` to `2.917 s`; the fixed version passes. The teal signal moves in both versions, so the fixture checks that movement somewhere else cannot hide the defect. The format check passes both. Verified locally using headless Chromium 159 with software WebGL; other browsers or GPU rasterizers are not expected to produce identical bytes.

## Connect your own scene

Set a fixed renderer size, set pixel ratio to 1, and export a hook from your local HTML. Give each tested object a name with `--subject NAME` (repeat for multiple subjects). Set animation state from `t`; start each shot separately rather than carrying browser state from an earlier shot.

```js
import { projectedBounds } from "./projected-bounds.mjs";

globalThis.frameClauseRender = (t) => {
  mixer.setTime(t);
  renderer.render(scene, camera);
  return {
    png: renderer.domElement.toDataURL("image/png"),
    regions: { actor: projectedBounds(actorGroup, camera) },
  };
};
```

```sh
node capture.mjs --scene /path/to/trusted-local-scene.html --subject actor --fps 12 --frames 36 --out actor-capture
```

Use an import map (see `fixture/index.html`) or your existing bundled modules. `projectedBounds` returns **upper-left-origin normalized coordinates**, not a segmentation mask. Bounds that cannot be projected into the camera are reported as errors, rather than treated as a pass. FrameClause's motion checks operate on the **union** of these sampled bounds; the per-sample trajectory is evidence for recropping and diagnosing bad coverage. A large union can dilute motion or pick up unrelated motion; split the shot or supply tighter regions or a stable anchor. Bounds do not detect occlusion, self-intersection, deformation quality or anatomy. If comparing two differently framed renders, align them or preserve equivalent rule IDs and check settings when remapping timed regions.

The helper launches a new temporary browser profile, and local file modules need file-to-file access. Run it **only with scenes and dependencies you trust**. It does not use a signed-in profile. Browser sandboxing remains enabled by default; `--no-sandbox` is only for an already isolated disposable container, not a routine installation step.

## Export skeleton or physics markers

In the same fixed-step hook, add world-space coordinates for bones or explicit contact markers (e.g. a sole marker parented to a foot bone). Three.js is Y-up; pass a conversion factor if your scene is not authored in metres.

```js
import { collectJointPositions } from "./rig-telemetry.mjs";

// Add inside frameClauseRender(t), after setting the frame:
const joints = collectJointPositions({ pelvis, knee_l: leftKnee, foot_l: leftSole }, 1);
// Include joints alongside the png and regions keys in the returned object.
```

Save only the rig `rules` array in a separate JSON file; the capture script supplies the version, units, up axis, timestamps and joint samples.

```sh
node capture.mjs --out drifting --variant freeze --rig-rules fixture/rig-rules.json
node capture.mjs --out planted --variant move --rig-rules fixture/rig-rules.json
frameclause rig-check drifting/rig.json --out drifting-rig --json
frameclause rig-check planted/rig.json --out planted-rig --json
```

The fixture's **separate telemetry-only bone chain** drifts 0.64 m during its declared foot-contact interval, while the planted chain moves 0 m. The floor and shin-length rules pass both. On your own body animation, declare actual contact windows and use sole markers; a bone's pivot may be above the floor and is not necessarily a visible sole. Choose a capture rate high enough for the rig check's maximum sample gap (the default rig-check gap is 0.125 s, so 12 or 24 FPS works). These checks measure declared conditions; they do not judge realism from an input video or infer foot contacts.

To see actual articulated geometry alongside the same telemetry, capture the separate side-view leg example:

```sh
node capture.mjs --scene fixture/rig.html --subject leg --out leg-drift --variant freeze --rig-rules fixture/rig-rules.json
node capture.mjs --scene fixture/rig.html --subject leg --out leg-pinned --variant move --rig-rules fixture/rig-rules.json
frameclause rig-check leg-drift/rig.json --out leg-drift-report --json
frameclause rig-check leg-pinned/rig.json --out leg-pinned-report --json
```

The knee bends in both clips. In the faulty clip the declared planted foot travels sideways with the pelvis. In the corrected clip the foot stays pinned and an analytical two-link solution keeps the shin and thigh lengths fixed.


## Optional surface detail

[Use the shared plan](../../docs/surface-detail.md#threejs-webgl) to add grain and bump to a named, UV-mapped WebGL mesh without changing source assets. Run the pinned material tests with `node --test surface-detail.test.mjs`. The local [WebGL fixture](fixture/surface.html) compares material-on, material-off and restored pixels; see [verification](VERIFIED.md#surface-detail-webgl).
