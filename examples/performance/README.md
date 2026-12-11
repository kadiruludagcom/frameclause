# Performance trace

The trace contains strictly increasing render timestamps and two optional maps on each sample:

- `subjects`: each value is the projected normalized rectangle `[x,y,width,height]`. Coordinates may be outside 0–1 when part of the subject is out of frame. Omit a box when projection is invalid (for example, the object crosses the near plane).
- `faces`: each value is a map of named normalized 2D landmarks. Project authored locators or export their coordinates from a calibrated face plane. Different projection planes should be in different traces. Set the trace's `aspect` to width/height for screen-space coordinates or 1 for a uniformly scaled face plane.

Expected mouth cues are explicitly authored. A cue requiring an open mouth might use aperture/width between 0.18 and 0.35, at least 0.75 sample coverage, and at most 0.1 seconds to the first matching pose. This measures the intent you declare, not the audio transcription. No score is inferred without landmarks.

Run the reference paired fixtures:

```sh
python examples/performance/make_traces.py trace-demo
frameclause performance-check trace-demo/good.json --out trace-pass --json
frameclause performance-check trace-demo/bad.json --out trace-fail --json
```
