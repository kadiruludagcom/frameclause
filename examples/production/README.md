# Portrait production gate

Use the same controls during render iterations and before release. The Shorts/Reels presets target a 1080×1920 portrait working canvas; they are not platform policy or upload validation.

1. Before animating, mark each shot and its important hands, face, speech, feet, body, props, captions and reference constraints. Explicitly explain shots where none apply. Use narrower focus intervals for actual contact or speech; do not demand foot contact during intentional flight.
2. Export actual renderer coordinates for joints, contacts, and face landmarks. Define an approved reference ROI with the intended frame time, not an unrelated moodboard. Configure the project checks and link the result IDs in the shot plan.
3. Add a real human review observation per shot as an evidence-bound brief fact with approved reviewer source and shot time coverage. The reviewer should inspect fingers and silhouettes, facial continuity and lip cues, floor contact, mass and support, and object interactions at normal playback. The program never marks this gate passed merely because its automated checks passed.
4. Run the gate before delivery. Use the repair tasks as input to the production agent; it retimes or regenerates the selected shot and reruns the same plan. FrameClause does not execute generation or publish clips.

```sh
frameclause production-check plan.json --project project.json --out production-qa --json
```

The plan example is a template with rule IDs to wire to a real project, not a bundled showreel. To make it mandatory for delivery, add `"production": "plan.json"` to a release manifest.
