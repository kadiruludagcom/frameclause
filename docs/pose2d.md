# Check 2D animation with a model or an authored rig

This workflow works with a rig export from an SVG/canvas, sprite, or 2D animation pipeline. It also works with timestamped points annotated from an exported clip from a video generation model. No particular model, API key, upload, or training is required. FrameClause does not infer landmarks, correct pixels, or call a video service.

## First review the clip

Run `frameclause visual-review output.mp4 --out review` and inspect the original at the times that matter. Use a single continuous shot and choose the visible landmarks and intended contacts. A vision model may propose points from the original frames; mark that trace as `model_estimate`. Omit invisible or uncertain points, do not invent coordinates, and do not label model guesses as measured. A flagged model observation is suspected; a clean guess never passes a gate.

Renderers can export `renderer` points. A person who checks coordinates against the original frames can supply `verified_annotation`. Those labels declare origin; they are not a signature.

## Run the check

```sh
frameclause pose2d-check examples/pose2d/draft.json --out gait-draft --json
frameclause pose2d-check examples/pose2d/clean.json --out gait-clean --json
```

Use `frameclause_pose2d_check` through local MCP with a workspace-relative `trace` path. The output has timestamps, landmark names, coverage, and a small `retry_queue`. Use each entry to change the rig/animation or ask a video agent to regenerate the marked shot. Keep the original reference, camera, timing and unaffected elements fixed; check the replacement against the same rules. Share only the necessary frames and edit tickets with a separately authorized generation service.

- `plant_drift`: point drift relative to a named support anchor during contact. Supply both points on every sample; a moving platform is not automatically treated as foot slide.
- `joint_bend`: signed turn of a limb in x-right, y-down coordinates. Use separate tracks or windows for intentional direction changes; near-straight evidence may need review.
- `limb_length`: length change relative to a declared reference in scenes that should not foreshorten or squash.
- `jump`: discontinuity in a named landmark, measured per second. Exclude cuts, or use scene coordinates if the camera is moving.

Use `scene_px` for planar scene coordinates, `image_px` for projected frame pixels. Neither recovers depth. Each rule declares `start`, `end`, and `max_gap_s`. Thin coverage is inconclusive. Exit 0 means measured rules passed, 1 means a measured rule failed, and 2 means review is needed. These are engineering checks, not an animation quality score.
