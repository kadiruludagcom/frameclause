# Verification for 1.0.0rc6

Run the commands from the source root. Use new output paths on subsequent runs. All fixtures are synthetic; no production briefs, clips or credentials are needed.

## Frozen subject

```sh
python -m pip install .
python examples/make_demo.py draft.mp4 --variant freeze
python examples/make_demo.py revised.mp4 --variant pass
frameclause check draft.mp4 --contract examples/demo-contract.json --out review --json
frameclause compare draft.mp4 revised.mp4 --contract examples/demo-contract.json --out comparison --json
```

The baseline check exits 1. `comparison/compare.json` reports `fixed` for `left-subject-should-move`. The camera and delivery rules remain `unchanged_pass`.

## Repair a Blender scene, then render it

Requires Blender and FFmpeg on PATH. The commands below assume a POSIX shell. The source paths in Blender’s arguments must be absolute.

```sh
work="$(mktemp -d)"
blender -b --factory-startup --python-exit-code 2 --python examples/production/build_demo.py -- "$work/base.blend"
blender -b --factory-startup --python-exit-code 2 --python examples/world/build_world.py -- "$work/base.blend" "$work/world.json"
python examples/world/synth_audio.py "$work/mix.wav"
frameclause produce "$work/base.blend" --plan examples/production/plan.json \
  --world "$work/world.json" --soundtrack "$work/mix.wav" --out "$work/output" --json
```

`output/production-result.json` records the route/hinge fixes and audio results. Blender verification is recorded in `output/evaluated.json`. In the Linux run with Blender 4.3.2, the 13 cm cart offset was corrected, the door came back inside its declared range, and both the WAV and encoded soundtrack passed. The source scene remained unchanged **during the produce command**; the fixture generation step above creates the source.

## Suite

```sh
python -m pip install ".[mcp]"
python -m unittest discover -s tests
```

109 tests passed from an installed wheel on Linux, including MCP, with the Blender production fixture reproduced separately. Windows and macOS results are not claimed. These examples test declared rules, not anatomy, aesthetics or the realism of an arbitrary film.
