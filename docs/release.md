# FrameClause 1.0.0rc11

This is a source-only pre-release. The release candidate includes CLI and local MCP checks for shot rules, audio, rig/face telemetry, creative briefs, aligned pixel comparisons and local release gates. The runnable fixtures are synthetic. The README also includes a rendered case-study preview; its production files are not shipped. The README uses the FrameClause film-frame mascot and workflow symbols. The original lowercase wordmark remains a repository asset.

Verified locally: Linux wheel install, FFmpeg fixture checks and the standard MCP smoke test. GitHub Actions is not configured in this repository. Run the documented test suite locally. Windows and macOS results are not yet verified. See [publication checklist](publication.md) and [license notices](../THIRD_PARTY_NOTICES.md).

The release gate checks declared rules and source integrity. A passing result is not content publication permission or a substitute for human review.

This candidate adds a local Blender production and repair path and bounded caption repair. It builds a new render from an explicitly provided source scene; it does not invent new assets, infer reference fidelity, or certify photorealism.

RC6 adds world telemetry, route and range repair, evaluated Blender bindings, and WAV preflight plus encoded audio checks.

RC7 adds renderer-independent canvas and peak repair, color evidence for editorial review, a local preflight, and a runnable quickstart. Code tests and the first run were checked on Linux; this is still a release candidate.

RC8 adds explicit Blender surface detail: procedural bump and optional base-color variation on named material slots, with a dry run and a separate verified .blend. See [surface detail](surface-detail.md).

RC9 extends the same surface plan to Three.js WebGL and adds color review for timed GIF and numbered PNG outputs. No universal material adapter or automatic video-to-material recovery is claimed.

RC10 adds [2D motion checks and model retry tickets](pose2d.md) via CLI and local MCP.

RC11 adds [grip normal and twist checks](../examples/contact/README.md#check-grip-orientation) on independently authored palm and prop frames. Distance alone can pass when a hand is reversed.
