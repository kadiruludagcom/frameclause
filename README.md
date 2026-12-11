<p align="center">
  <img src="docs/assets/frameclause-wordmark.png" width="740" alt="FrameClause">
</p>

# FrameClause

**Catch animation mistakes before the final export.**

FrameClause checks video, animation data and sound against rules you set. When the source is a supported Blender scene, it can apply bounded fixes and render a new MP4. Your agent creates the scene; FrameClause checks what actually came out.

[Quickstart](#quickstart) · [Results](#results) · [Use with an agent](#use-with-an-agent) · [Manual](docs/manual.md) · [Türkçe](README.tr.md)

![Two synthetic clips. Left: the orange figure is frozen while other objects move. Right: the orange figure moves in the revised render.](docs/assets/frozen-subject-demo.gif)

The left render keeps moving everywhere except the subject that matters. FrameClause flags that subject’s region. The right render passes the same rule. [Reproduce both runs](docs/verification-rc6.md).

## Quickstart

From the repository root, with Python 3.10+, FFmpeg and FFprobe available:

```sh
python -m pip install .
python examples/make_demo.py draft.mp4 --variant freeze
python examples/make_demo.py revised.mp4 --variant pass

frameclause check draft.mp4 --contract examples/demo-contract.json --out review --json
frameclause compare draft.mp4 revised.mp4 --contract examples/demo-contract.json --out revision --json
```

The first check exits **1 on purpose**. The comparison marks the frozen subject rule **fixed**. Open `review/report.html` for the marked frames or read `revision/compare.json` from an agent. Use fresh output directory names on each run.

## Real render: İstiklal, 2008

**Before: left. After: right.** The loop pauses at 0.46 s and circles the red-shirt pedestrian. The dashed line stays in the same screen position in both panels, making the 16 cm scene adjustment visible.

![İstiklal Caddesi 3D reconstruction. A close-up pauses on matching frames and uses a fixed guide to show the red-shirt pedestrian moved sideways.](docs/assets/istiklal-2008-before-after.gif)

At 0.47 s, the pedestrians' motion bounds fell about 15 cm short of the scene's clearance rule. FrameClause shifted one route 16 cm within the allowed sidewalk lane and checked the revised movement. The new render passed the authored checks for the opening movement, tram alignment, the selected reference crop and audio. This was a spacing risk measured on the animation data, not a claim that the original meshes visibly collided. [What was measured](docs/istiklal-case-study.md)

## Results

These cases are reproducible fixtures, not a claim about every video or rig.

| Fixture | What happened |
| --- | --- |
| Frozen subject | One subject froze while another kept moving. The draft failed; the revised render passed the same motion rule. |
| Blender paths and hinges | The test cart moved 13 cm onto its path and the door’s 12° hinge error was corrected. Blender verified the edited scene before rendering. |
| Soundtrack | The local WAV and encoded MP4 audio both passed the configured audio checks. |
| Test suite | 109 tests passed on Linux. Windows and macOS are not yet verified. |

[Commands and expected output](docs/verification-rc6.md)

## Use with an agent

Give the agent your brief and render. Have it write the rules before making any corrections, so it can test both versions against the same requirements.

```text
Use FrameClause to check this render against my brief. Write a shot list and
run the checks before editing. Fix what the evidence supports, then rerun
the same rules on a new render. Report anything you cannot verify.
```

Use the CLI or [configure the local MCP server](docs/agent-quickstart.md). For source-level edits, follow the [Blender production guide](docs/produce.md). For traffic signals, routes, attachments, light changes, body motion and audio, see [world and soundtrack rules](docs/world.md).

## What it does not do

FrameClause does not turn a prompt into a film, infer a character’s skeleton from an ordinary MP4 or certify realism. It can check specific evidence: motion in a region, the distance from an authored route, a declared joint range, a reference crop or silence in an audio window. Missing evidence remains unresolved.

The source package runs locally and needs no API key. Use only trusted projects with the optional Blender renderer. **1.0 RC6** is a release candidate. [Release status](docs/release.md) · [Security](SECURITY.md) · [MIT license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
