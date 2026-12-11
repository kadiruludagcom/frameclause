# FrameClause manual

[Project overview](../README.md) · [Agent quickstart](agent-quickstart.md) · [Verification](verification-rc6.md)

## Produce a corrected Blender preview

From the repository root, with Blender and FFmpeg on PATH:

```sh
python -m pip install .
blender --background --factory-startup --python examples/production/build_demo.py -- demo.blend
frameclause produce demo.blend --plan examples/production/plan.json --out production-run --json
```

This writes a new `scene-repaired.blend`, `preview.mp4` and a receipt. In the example two tracks cross between authored samples and an FK bone bends outside its declared range; the adapter applies the permitted route shift and rotation limit, measures the evaluated Blender scene, then renders. The original file is not changed.

Use `motion-repair` for an agent’s own renderer, or `text-repair` for a corrected caption/overlay trace. [Production setup, limitations and safe reruns](produce.md).

## Check the world and soundtrack

Add measurable rules for rails and vehicle routes, doors and windows, light changes, traffic signals, attached props, breath/blink cycles, and encoded sound. [World rules, repair and limitations](world.md).

## Run the demo

Requires Python 3.10+, FFmpeg, and FFprobe. Run from this repository:

```sh
python -m pip install .
python examples/make_demo.py baseline.mp4 --variant freeze
python examples/make_demo.py candidate.mp4 --variant pass

frameclause inspect baseline.mp4 --out inspection --json
frameclause check baseline.mp4 --contract examples/demo-contract.json --out review --json
frameclause compare baseline.mp4 candidate.mp4 --contract examples/demo-contract.json --out revision --json
```

The first check deliberately exits **1**: the left subject is frozen even though the other one moves. The comparison returns **fixed** for that rule. Inspect `review/report.html`, machine-readable `review/agent-result.json`, and `revision/compare.json`.

![Sample output with the failed interval and marked frames](../examples/report-preview.png)

## Use a shot list instead of drawing boxes

Have the production agent export a small JSON sidecar with each render. Use the renderer's screen bounds if it has them. Otherwise inspect the gridded contact sheet and have the agent identify the approximate region. The compiler never guesses a region from a name.

```json
{
  "version": 1,
  "delivery": {"width": 1080, "height": 1920, "fps": 24, "audio": true},
  "check_black": {"min_duration": 0.5},
  "shots": [
    {
      "id": "opening",
      "start": 0,
      "end": 4,
      "subjects": [
        {"id": "pedestrian", "expect": "move", "region": [0.2, 0.5, 0.22, 0.3]},
        {"id": "sign", "expect": "hold", "region": [0.72, 0.16, 0.18, 0.15]}
      ]
    }
  ]
}
```

```sh
frameclause compile shots.json
frameclause check render.mp4 --shot-list shots.json --out review --json --clips
frameclause compare draft.mp4 render.mp4 --shot-list shots.json --out revision --json
```

Use a fresh output directory for each run. Coordinates are normalized `[x, y, width, height]`, timing is in seconds. An optional `anchor` on motion rules compensates small camera translations. Black checks can be scoped to omit intentional fades; they test near-black pixel coverage, not arbitrary solid colors. FPS checks use reported average FPS, not per-frame cadence. Audio checks test for an audio stream, not loudness or speech.

When a new cut or layout moves a subject, pass `--candidate-shot-list revised-shots.json` for the same checks with revised locations or time windows. Rule identity, requirements, sampling and thresholds must match. See the [shot-list schema](../contracts/shot-list-v1.schema.json) and [contract schema](../contracts/contract-v1.schema.json). The reports include failed intervals, PNG evidence, severity and review targets. Optional MP4 evidence clips are local, silent and capped at four clips of up to four seconds per export; reports retain the complete sampled interval even if a clip is shorter.

## Review vertical content during production

Use the [short-form production plan](../examples/production/README.md) to mark shots that require evidence for hands, face, mouth cues, feet, anatomy, moving props, readable text or visual references. Unsampled, out-of-window or unreviewed shots do not get a pass. A human visual review stays mandatory: measured bone lengths and contact are not proof of natural fingers, weight, expression or artistic quality. The output is a timed repair list for the production agent, not an automatic render.

New tools:

- `text-check`: [caption and overlay QA](../examples/text/README.md), safe areas, clash/contrast from declared data, reading time and protected glossary suggestions.
- `reference-check`: [timestamped reference crops](reference-check.md), layout, edges and palette, with an evidence image. It does not recognize identity or guarantee semantic matching.
- `anatomy-check`: [rig symmetry, authored proportions and signed joint bends](../examples/anatomy/README.md).
- `contact-check`: [hands on moving objects and feet on moving surfaces](../examples/contact/README.md), using measured relative drift, gap and penetration.

All four checks can feed a local QA project. A production plan can be attached to a release gate; shorts and reels are working presets, not current platform policy.

## Check delivery quality before releasing

Use the [master-to-delivery recipe](../examples/release/README.md) to compare the same cut against its master. The quality checker reports decoded-luma fidelity, edge detail and temporal residual by region. It includes sampled failure intervals and a worst-frame evidence image. Different aspect or duration is returned for review instead of being silently resized out of the policy.

```sh
frameclause quality-check master.mp4 delivery.mp4 --contract quality.json --out pixels --json
frameclause release-check release.json --out delivery-qa --json
frameclause release-verify delivery-qa/release-receipt.json --root . --json
```

Use [quality](../contracts/quality-v1.schema.json) and [release](../contracts/release-v1.schema.json) contracts. The release command combines the project rules and optional pixel comparisons, records required check IDs, and creates a timestamped-by-footage repair queue and a local digest receipt. Digest verification is integrity checking, not a cryptographic signature or permission to publish.

## Keep the render aligned with the prompt

`frameclause brief-check clip.mp4 --brief brief.json --trace observations.json --out brief-qa --json` evaluates an explicit set of requirements tied to exact quotes from the prompt. It can run inside a project or through MCP.

- Validate delivery properties directly against the media.
- Use evidence to check required facts, forbidden features, event order and changes to named props or characters between shots.
- Flag configured filler phrases and repeated text overlays. Do not count sparse OCR readings as separate occurrences.
- Route missing or conflicting evidence, unsupported qualitative instructions and nonempty unmapped prompt lines to review. Never pretend a model approved its own work by default.

Read the [complete example](../examples/brief/README.md) and the [brief](../contracts/brief-v1.schema.json) and [evidence trace](../contracts/brief-trace-v1.schema.json) schemas. This is an evidence gate, not a natural-language grading model or a guarantee against every creative flaw. Brief reports naturally contain exact prompt excerpts and local evidence paths. Treat generated reports, prompts, receipts and media as private unless reviewed for publication.

## Run QA on an entire project

Use a [project manifest](../examples/project/project.json) to check up to sixteen named assets. One asset can carry picture rules, a rendered rig trace, an audio contract, or a combination. Paths stay inside the local workspace. The manifest is data: FrameClause does not run Blender scripts or browser source on your behalf.

```sh
frameclause project-check project.json --out qa --json
frameclause project-compare prior/project.json current/project.json --out delta --json
frameclause audio-check opening.mkv --contract audio.json --out mix-qa --json
```

Open the HTML for review or consume JSON for agent/CI decisions. Comparisons surface fixed, regressed and still-failing checks. A missing, newly added or changed policy triggers review instead of pretending a revised check is a fix. Shot geometry can be remapped; changed time ranges and thresholds trigger review. A passing picture test cannot override a failed rig or audio test. Exit codes remain 0 pass, 1 fail, 2 needs review.

Audio contracts measure **sample peaks**, RMS, sustained near-full-scale samples and silence on decoded 48 kHz PCM. Silence uses 20 ms blocks and all channels. These are not LUFS, true peak, A/V sync, or proof that distortion occurred in the original recording. The new `flash` rule measures a short brightness excursion that returns to the prior luma. It is intended for identifying accidental renders, not accessibility certification. Capsule clearance estimates overlap between two configured collision proxies; it does not claim exact mesh collision.

See the [project schema](../contracts/project-v1.schema.json), [audio schema](../contracts/audio-v1.schema.json) and [reproduction notes](../examples/project/README.md).

## Blender, Three.js, and GIF

| Source | What to give FrameClause | What it can measure |
|---|---|---|
| [Blender](../integrations/blender/) | Rendered video or numbered PNGs; optional evaluated joint trace | Regions projected from the scene camera, rendered motion, numbered-frame gaps and rig constraints |
| [Three.js](../integrations/threejs/) | Fixed-step browser capture, shot list, optional world-space bone trace | Rendered motion and selected rig/physics rules, separate from browser timing |
| [GIF](../examples/gif/) | The original GIF file | Per-frame delays, infinite-repeat setting, a visual jump where the last frame wraps to the first |
| Any renderer/editor | MP4, MOV, MKV, WebM, AVI or numbered PNGs; optional rig trace | The same video rules, independent of the authoring software |

```sh
frameclause check frames/ --sequence-fps 24 --shot-list shots.json --out frame-qa
frameclause compare first/ second/ --sequence-fps 24 --candidate-sequence-fps 24 \
  --shot-list shots.json --out revision --json
frameclause check loop.gif --shot-list examples/gif/loop-shots.json --out loop-qa
```

Numbered PNG streams need one prefix, consecutive numeric indices and consistent dimensions. Frame numbering may start at any index. For GIFs, FrameClause samples declared durations rather than assuming a constant frame rate. Zero-delay GIFs need review because viewers clamp delays differently. Cadence checks file timing/metadata, not a viewer's performance. The loop rule uses grayscale pixel differences relative to ordinary frame steps; it is not a perceptual rating. The MP4 loop path samples frames at contract FPS, so it does not guarantee frame-exact seam detection. Failure MP4 excerpts are written from video inputs only; loop checks on GIFs provide endpoint PNGs.

See the [v0.5 fixture verification results](verification-v0.5.md).

## Camera framing and facial performance

`frameclause performance-check trace.json --out performance-qa --json` accepts [renderer landmark telemetry](../contracts/performance-v1.schema.json). The same trace can be attached as `performance` in a project manifest or evaluated through MCP.

- **Framing:** Supply time-stamped projected subject bounds with normalized screen coordinates. Measure how much remains inside a chosen margin, and how tall the projection is. This is a box-based estimate; a projected subject may still be occluded.
- **Mouth cues:** For a declared cue window, supply upper/lower lip and corner landmarks. Check aperture relative to mouth width, percentage of matching samples, and the delay to the first match. Repeated rules can represent a cue sheet. This does not recognize words or derive visemes from an audio track.
- **Blink:** Count complete open–close–open events for both eyes within a declared window and duration range. An eye held closed is not a completed blink.
- **Face jumps:** Measure sudden changes in nose position relative to the inner eye midpoint and interocular spacing. Set per-shot thresholds and exclude intentional cuts. Missing landmarks or under-sampled windows are reviewed, not passed.

Use width/height aspect for normalized 2D pixel geometry. Local face planes may use a calibrated aspect of one. Keep render coordinates and time units consistent. FrameClause does not generate expressions or grade realism from an unannotated MP4.

## Rig and physics checks

`frameclause rig-check rig.json --out rig-qa --json` reads evaluated world-space joints from the renderer. Supply metres, a Y-up or Z-up axis, and timed samples. Put the same shot time origin in both the rig and video reports to compare them. An explicit contact interval avoids flagging an airborne foot as a slide. Declare root motion or deliberate cuts as separate windows.

| Rule | What it reports |
|---|---|
| `foot_slide` | Horizontal drift and speed during a declared planted interval |
| `floor_penetration` | How far a configured point fell below a flat floor plane |
| `bone_length` | Relative deviation of a joint pair from its declared rest length |
| `joint_angle` | A three-joint angle going outside the permitted range |
| `capsule_overlap` | Approximate segment-to-segment penetration for two named collision proxies. |
| `joint_jump` | A world-space position or speed discontinuity above configured limits |
| `ballistic` | Position residual from fixed gravity and constant horizontal velocity within a declared, unforced flight |

Missing joints, sparse sampling and undefined angles need review, not a pass. A numeric failure only applies to the authored rule and window. Stylized squash-and-stretch, intentional camera cuts, slopes, animation scale and moving contact surfaces need appropriate rules or exclusions. No model was trained, and the report cannot infer reliable skeletal physics, mesh intersections or weight from an ordinary MP4 alone. See the [rig trace schema](../contracts/rig-trace-v1.schema.json) and renderer examples.

## Put it in an agent workflow

1. **Inspect the export.** `inspect` returns media metadata, a gridded contact sheet, rough cut candidates, and a starter contract. The starter contract mirrors measured delivery metadata; change it to the intended requirements.
2. **Write the contract from the shot plan.** Define when and where motion is expected. Use a textured static landmark as a camera anchor if the shot has small translational drift.
3. **Check, then patch.** Each finding has a rule ID, a timestamp or interval, and evidence when available. Fix only what the evidence supports.
4. **Compare versions.** Reuse the same contract. A verdict can be `fixed`, `regression`, `still_failing`, `unchanged_pass`, or `needs_review`.

A suggested instruction to your production agent:

> Apply FrameClause to this render before calling it finished. Use the storyboard to define expected motion and delivery rules. Inspect the evidence on a failure. Don't silently weaken the contract, and don't treat an inconclusive result as a pass.

Use the plain CLI in any shell-enabled agent, or install the optional bridge for any compatible stdio MCP host. The integrations below are examples, not a client allowlist. A reusable workflow is provided in [the example skill](../integrations/frameclause-video-qa/SKILL.md).

### Codex

```sh
python -m pip install '.[mcp]'
codex mcp add frameclause -- frameclause mcp --root "/absolute/path/to/video-workspace"
codex mcp list
```

### Claude Code

From the video project's directory, install the MCP extra and register the local server using the [Claude Code stdio setup](https://code.claude.com/docs/en/mcp):

```sh
python -m pip install '.[mcp]'
claude mcp add --transport stdio frameclause -- frameclause mcp --root "/absolute/path/to/video-workspace"
claude mcp list
```

### Hermes Agent

Install the optional MCP extra in the environment Hermes can launch from. In [Hermes MCP configuration](https://hermesagent.com/docs/user-guide/features/mcp), add:

```yaml
mcp_servers:
  frameclause:
    command: frameclause
    args: ["mcp", "--root", "/absolute/path/to/video-workspace"]
```

Use the installed executable's absolute path if your host does not inherit your shell's PATH. On Windows, use the corresponding absolute workspace and executable paths. Start a new agent session after editing configuration.

| MCP tool | Role |
|---|---|
| `frameclause_inspect` | Inspect a local video; create a contact sheet and starter contract. |
| `frameclause_read_image` | View a PNG generated by this MCP session. |
| `frameclause_compile` | Convert structured shot intent to a contract. |
| `frameclause_project_check` | Run a workspace project into one visual, audio and rig report. |
| `frameclause_audio_check` | Measure PCM output levels, sustained bursts and silence. |
| `frameclause_quality_check` | Compare a synchronized master and delivery at specified regions. |
| `frameclause_release_check` | Run a local delivery gate and return the receipt and repair queue. |
| `frameclause_text_check` | Audit caption and overlay timing, layout and wording. |
| `frameclause_reference_check` | Compare authored keyframe crops and report visible evidence. |
| `frameclause_anatomy_check` | Check authored limb and pose constraints on a rig trace. |
| `frameclause_contact_check` | Measure support and grip relative to moving geometry. |
| `frameclause_brief_check` | Match a local brief to verifiable observations and media metadata. |
| `frameclause_performance_check` | Check shot framing, mouth cues, blinks and facial jumps from a local trace. |
| `frameclause_rig_check` | Evaluate a local renderer-exported rig/physics trace. |
| `frameclause_validate` | Validate a contract object without opening media. |
| `frameclause_check` | Return pass/fail/needs-review with timestamped evidence. |
| `frameclause_compare` | Compare exports; optionally provide a remapped candidate contract. |

MCP inputs are relative to the configured root. Run directories go under `.frameclause/runs/`. Source videos are not edited. Evidence stays on the machine running the service until a host agent explicitly reads it; a cloud-hosted agent may process any evidence it elects to read under its own settings. The service has no cloud link, shell tool, upload endpoint, or publishing capability. Treat it as an application boundary, not an OS sandbox.

## Shot contract

```json
{
  "version": 1,
  "sample_fps": 8,
  "analysis_width": 384,
  "rules": [
    {
      "id": "pedestrian-walks",
      "type": "motion",
      "start": 2,
      "end": 8,
      "region": [0.70, 0.43, 0.22, 0.40],
      "anchor": [0.16, 0.10, 0.30, 0.24],
      "threshold": 0.013,
      "min_duration": 1.2
    },
    {
      "id": "shorts-delivery",
      "type": "format",
      "aspect": "9:16",
      "duration": 13,
      "tolerance": 0.10,
      "audio": true
    }
  ]
}
```

Rectangles are `[x, y, width, height]`, normalized from the top-left. Times are seconds. Each motion or camera rule should stay inside one continuous shot. See [the contract schema](../contracts/contract-v1.schema.json) and [sample fixture](../examples/demo-contract.json).

| Rule | Checks | Does not claim |
|---|---|---|
| `motion` | Sustained low change in a region; optional anchor-based translation compensation | Subject identity or whether movement looks natural |
| `camera` | Background translation against a reference in a textured region | Optical zoom, pan geometry, or parallax |
| `format` | Display orientation and aspect ratio for square-pixel media, duration, audio presence | Audio loudness, quality or sync |

`--json` writes one outcome object to stdout. CLI exit codes: **0** means pass; **1** means a confirmed failed check; **2** means invalid input or an inconclusive result. The optional `--hash-input` records the render digest next to the contract digest. Candidate cuts are sampled estimates, not editorial decisions. Occlusion, lighting changes, parallax, subject exit, and other motion in the same rectangle can change a result. FrameClause does not judge faces, hands, footsteps, or lip-sync.

## Manual review is optional

```sh
frameclause studio candidate.mp4 --baseline baseline.mp4 --contract examples/demo-contract.json
```

Studio binds to loopback for visual debugging and reviewing findings. Agents do not need it.

## Development

```sh
python -m pip install '.[mcp]'
python -m unittest discover -s tests -v
```

Tests include real FFmpeg fixtures, compensation and comparison, the local Studio HTTP routes, and a standard MCP stdio client. See [the changelog](../CHANGELOG.md). MIT licensed.

## Licensing and security

FrameClause source is MIT-licensed. See [third-party dependencies](../THIRD_PARTY_NOTICES.md) and [security boundaries](../SECURITY.md).
