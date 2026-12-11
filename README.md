<p align="center">
  <img src="docs/assets/mascot.webp" width="146" height="146" alt="FrameClause film-frame mascot">
</p>

<h1 align="center">FrameClause</h1>

<p align="center"><strong>Find the bad frame. Fix the source. Check the next render.</strong></p>
<p align="center">Local video checks and Blender repairs for AI-assisted animation.</p>
<p align="center">
  <a href="#quickstart">Quickstart</a> · <a href="#use-with-an-agent">Agent setup</a> ·
  <a href="#what-we-tested">Test results</a> · <a href="README.tr.md">Türkçe</a>
</p>
<p align="center"><a href="docs/release.md">1.0 RC6</a> · <a href="LICENSE">MIT</a> · No API key required</p>

## Before and after: İstiklal, 2008

**Before on the left. After on the right.** Watch the pedestrian in the red shirt. The loop pauses at the same frame on both sides, and the dashed line stays fixed so you can see the 16 cm route adjustment.

![Two matching animation frames of İstiklal Caddesi. The dashed guide stays fixed while the red-shirted pedestrian shifts to the right.](docs/assets/istiklal-2008-before-after.gif)

FrameClause measured a clearance risk between two people in the scene data. It moved one route within the allowed sidewalk lane and checked the rerender. This was a spacing check, not proof that the original meshes intersected. [Full case study](docs/istiklal-case-study.md)

## How it works

<p align="center"><img src="docs/assets/workflow-icons.webp" width="432" alt="Inspect, repair, compare and verify"></p>

| Inspect | Repair | Compare | Verify |
| :--- | :--- | :--- | :--- |
| Find the shot and time range that broke a rule. | Apply supported corrections to a new Blender scene. | Rerun the same rules against the new render. | Keep the evidence; flag anything you couldn’t measure. |

Check motion, on-screen text, reference crops and audio. With renderer data, also check joint limits, object clearance and paths. [Full manual](docs/manual.md) · [World and audio rules](docs/world.md) · [Blender production guide](docs/produce.md)

## Quickstart

From the repository root, with Python 3.10+, FFmpeg and FFprobe on your PATH:

```sh
python -m pip install .
python examples/make_demo.py draft.mp4 --variant freeze
python examples/make_demo.py revised.mp4 --variant pass
frameclause check draft.mp4 --contract examples/demo-contract.json --out review --json
frameclause compare draft.mp4 revised.mp4 --contract examples/demo-contract.json --out revision --json
```

The draft check exits **1 on purpose**: one subject is frozen even though the rest of the shot moves. The next command marks that rule **fixed**. Open `review/report.html` for marked frames, or read `revision/compare.json` from your agent. Use new output folders on subsequent runs.

<details>
<summary>See the synthetic motion demo</summary>

![The orange figure stays frozen on the left and moves on the right while the blue figure moves in both.](docs/assets/frozen-subject-demo.gif)

</details>

## Use with an agent

Give the agent your brief and source render. Paste this with them:

```text
Write the shot rules before editing. Run FrameClause on the draft and show
me the time ranges where it fails. Fix what the evidence supports, then
compare the rerender against the same rules. Flag anything unverified.
```

Use the CLI or [connect the local MCP server](docs/agent-quickstart.md). Full Blender rendering runs through the CLI.

## What we tested

| Case | Observed result |
| :--- | :--- |
| Frozen subject | Detected in the draft; the revision passed the same check. |
| Blender repair | Corrected a 13 cm cart offset and a 12° door-hinge error. |
| Soundtrack | Both the input WAV and the encoded MP4 passed their configured audio checks. |
| Test suite | 109 tests passed on Linux from the installed wheel. Windows and macOS are not yet verified. |

[Reproduce the results](docs/verification-rc6.md)

FrameClause works from declared rules and evidence. It does not generate a film from a prompt, recover an accurate skeleton from an MP4 or judge whether an entire film looks real. Run the optional Blender renderer only on trusted projects. [Security](SECURITY.md) · [License](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
