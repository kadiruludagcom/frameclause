# Reference checks

Compare a rendered frame against an approved still on the same canvas. Use full-frame checks for composition and color; add separate crops for details that should not disappear in a whole-frame average. Keep the manifest and approved stills local. If reference rights are uncertain, do not publish the stills or generated evidence boards.

Each check names one reference still, one media timestamp and at least one explicit threshold. All metrics are distances (zero is identical **for that measurement**, not a universal match):

| Limit | Measures | Good for |
| --- | --- | --- |
| `max_rgb_mae` | Mean absolute difference between matched RGB pixels | Broad frame fidelity |
| `max_layout_mae` | Mean difference between luma grids at up to 24 cells per side | Large composition/lighting changes |
| `max_palette_distance` | Total variation distance between 64-bin RGB histograms | Large palette shifts, regardless of placement |
| `max_edge_mae` | Mean difference between aligned local luma gradient magnitudes | Edges moving, disappearing or appearing |

A date on a storefront or an exact sentence is not validated by pixel thresholds alone. Combine with authored text/OCR checks; use independent rig and performance checks for human motion. FrameClause does not infer matching shots or style from an unrelated reference, verify identity or anatomy from an RGB still, detect every small defect, or claim a 100% semantic match.

## How to author useful checks

1. Compare equivalent shots, using the same framing and color treatment. For a reference photograph of an environment that your animation reimagines, prefer a single explicitly framed detail over a whole-frame resemblance score.
2. Set `at_s` in media seconds. For encoded video select the first decoded frame at or after that time; the default maximum forward offset is 0.15 s (override via `max_offset_s`, 0–1 s). GIF and numbered PNG inputs use the frame displayed at that time. The report includes the actual sampled timestamp.
3. If comparing crops, author both `media_region` and `reference_region` as normalized `[x, y, width, height]`. Their effective aspect ratios must match within rounding tolerance. There is deliberately no auto-alignment, stretch-to-fit or search for a better frame.
4. Calibrate each threshold with an approved render **and** a known bad control. A palette-only check can pass after an object moves if its colors and areas stay unchanged. For translated elements, add an aligned layout or edge check.
5. Read the comparison PNG next to the finding: reference crop, rendered crop and a heatmap amplified 3× for visibility. The thresholds use the unamplified RGB differences at an analysis resolution of at most 320 px on the longest side, not the evidence image.

Fully transparent pixels are composited over fixed dark gray, not inspected as hidden colors. The engine compares decoded RGB raster values rather than performing a color-managed grading comparison. Use square-pixel sources for geometrically meaningful measurements. PNG, JPEG and static WebP references are accepted. Corrupt/missing files, out-of-range time, poor timing coverage and incompatible aspect ratios are `inconclusive`, not a pass; threshold violations are `fail`.

Create the synthetic example using `python examples/reference/make_reference.py ./reference-demo`. Both the manifest and `approved.png` are written under `reference-demo`; `approved.mp4` should pass and `shifted.mp4` should fail. Its reference is intentionally simple: it shows the difference between finding a composition change and finding a palette change.
