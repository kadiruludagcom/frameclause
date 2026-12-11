---
name: frameclause-video-qa
description: Run deterministic local video checks when an agent has produced a render, needs to review motion or delivery specifications, or must compare two revisions.
---

# FrameClause video QA

This skill checks an existing export. It does not render footage or make creative decisions.

1. Work in a dedicated video workspace. Inspect the local output with `frameclause inspect VIDEO --out inspection --json` or `frameclause_inspect`. Read the generated contact sheet, if image inspection is available.
2. Ground each rule in the user's brief or a shot plan. Use one shot per interval. Choose a rectangle from the actual frame, not arbitrary coordinates. If you cannot see enough to choose one, run format rules only and say what remains unverified.
3. Create and validate a version 1 JSON contract. Lock it before comparing. Treat the automatically generated seed as observed metadata, not approved requirements.
4. Run `frameclause check VIDEO --contract CONTRACT --out review --json` or `frameclause_check`. Review timestamps and evidence. A motion failure is low region change, not proof of a frozen named person.
5. When authorized to edit, alter the render upstream, then compare the previous and revised versions against the same contract. Show the actual fixed or regressed rules. Never lower thresholds just to pass.
6. Do not publish or upload media based on a pass. A pass means the tested checks passed, not that the video is ready in every respect. An inconclusive check requires review.

Prefer the shot list sidecar when the renderer can supply subject bounds. Run `frameclause compile shots.json` or `frameclause_compile`, then pass the resulting contract to the MCP check tool. For CLI, `check --shot-list shots.json` compiles inline. A stationary subject can use `expect: hold`. Review exact intervals before re-rendering; never weaken a threshold silently.

For numbered captures, pass the renderer's FPS explicitly: `--sequence-fps 24`. For GIFs, use the encoded delays; do not substitute the average rate. Test a closed loop with both seam and cadence rules. For physics, ask the renderer for evaluated joint positions in metres and use `rig-check` for the declared contact/free-flight intervals. Never present a pixel-only guess as proven foot contact, bone length or physical accuracy.
