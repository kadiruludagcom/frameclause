# World and sound

FrameClause measures named channels exported from a scene. Names and rules are authored per production; the engine does not know a door, eye or animal from its name. Agents should export **evaluated** values instead of copying intended values into the trace.

| What to look at | Measurable rule |
|---|---|
| Road vehicle, train, toy or animal route | `route`: distance to an authored 3D polyline |
| Traffic light and entry into junction | `signal`: entry is permitted only in declared signal states |
| Door/window hinge, eye lid, local face motion, light energy | `range`: authored numeric envelope |
| Sky lighting jump, prop popping, hard camera jump | `step`: maximum change per sample |
| Hands holding an object, clothing accessories, temporary effects | `distance` or `stays-attached`: measured spacing or stable world offset |
| Breathing, blinks or other repeated motion | `cycles`: count complete low–high–low transitions, not biological validation |
| Energy, abrupt clipping or silence in audio | Existing `audio-check`, or check the submitted WAV and encoded preview with `produce` |

Distances use scene metres; angle bindings in Blender use degrees. For moving/rotating attachments use the existing local-coordinate `contact-check` rather than a fixed world offset. Objects, hair/rope cloth, animals, skin, liquids, body effects and materials require the matching renderer or artist and source-specific constraints. A passing rule is not a judgment of realism. Use reference checks and visual review for things not measured, including voice identity, sound meaning and surface appearance. This is a scene QA/repair tool, not a simulator.

```sh
frameclause world-check measured.json --out world-audit --json
frameclause world-repair measured.json --out candidate --json
frameclause produce shot.blend --plan blocking.json --world measured.json \
  --soundtrack mix.wav --audio-contract audio-rules.json --out production --json
```

`world-repair` clamps only authored numeric ranges and snaps opted-in XYZ points to an authored path, within `repair_max` in the channel’s units. It never changes a signal state or fakes a blink. If any previously passing rule regresses, changes are withheld. A Blender run audits bound channels before and after modification, supports root position/Euler axis and unshared light power bindings, and needs one trace sample per output frame. Rules based on unbound channels still use the submitted data; they are not independently measured by Blender. For an agent-driven release, include a `world` telemetry path under the project asset and use the `world` scope for required release checks. Use the MCP `frameclause_world_check` for local workspace traces or the CLI for Blender. All edits produce new files and unresolved configured checks stop rendering. Sound requires a long-enough local WAV mix; the tool does not synthesize sound effects or replace a bad track. Check and review the output with and without sound.

See the [world schema](../contracts/world-v1.schema.json) and [synthetic Blender scene generator](../examples/world/build_world.py).
