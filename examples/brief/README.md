# Prompt acceptance and continuity

Put each important prompt instruction on its own line, and add one or more rules that quote its exact wording. Do not claim full semantic coverage from a line count. Unmapped nonblank lines remain in the report as needs-review findings. For a difficult requirement such as “the shot should feel handmade”, a human can review documented references or leave a named review gate; FrameClause does not decide artistic taste.

```sh
frameclause brief-check clean.mp4 --brief synthetic-brief.json --out initial-qa --json
frameclause brief-check clean.mp4 --brief synthetic-brief.json --trace clean-trace.json --root evidence-root --out checked-qa --json
```

A trace is tied to the SHA-256 of both prompt and video, and file evidence is verified under the chosen local workspace. An approved source label describes provenance but is not signed proof of who reviewed it. Default sources are reviewer and renderer. A model assertion is not accepted by default. A forbidden item can fail on positive evidence; to pass an absence rule, the requested time window must be continuously covered. The rule evaluates the declared scope only. A renderer's no-overlay track does not prove that source plates contain no embedded text.

The optional inspector collects **positive** OCR readings from explicit times and a specific crop. OCR is not automatic provenance: use a region known to be an added title rather than mixing street signage and overlays. Empty samples neither prove absence nor define a coverage interval. Sparse OCR cannot count repeats; timed overlay tracks or human-reviewed intervals can.

```sh
python examples/brief/inspect_overlay.py trial.mp4 examples/brief/synthetic-brief.json --output ocr-run --at 1.5 4.5 --crop 800 230 140 140
frameclause brief-check trial.mp4 --brief examples/brief/synthetic-brief.json --trace ocr-run/trace.json --root ocr-run --out trial-qa --json
```

Standalone OCR demo requires FFmpeg and Tesseract with its English data. FrameClause itself does not depend on Tesseract or send footage to a model.
