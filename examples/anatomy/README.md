# Anatomy checks from a renderer trace

These checks run on named joint positions exported in world-space meters. They do not estimate poses from RGB video, know how large a person's limbs should be, detect mesh self-intersection, or certify anatomical realism. Author the expected ratios, control directions, and tolerances for the specific rig. Stylized rigs and intentional asymmetry are valid.

```sh
frameclause anatomy-check anatomy-clean.json --out reports/anatomy-clean
frameclause anatomy-check anatomy-broken.json --out reports/anatomy-broken
```

Each sample has a time stamp and named XYZ coordinates. Use a baked animation and map rest-pose joints consistently into the same evaluated pose- or world-space coordinate system and origin. Blender's pose-bone head/tail and named floor/rig-axis locators are useful sources. Animated rig control points must move with the character. Time is seconds from the start of the render or export.

- **Bilateral symmetry:** measures left segment length divided by right segment length. A rest ratio of 1.25 expects the left segment to be 25% longer. The reported relative ratio error is `abs((observed ratio / rest ratio) - 1)`. A tolerance of 0.05 permits 5% relative error.
- **Segment proportion:** measures proximal-to-middle segment length divided by middle-to-distal length. This can detect a disproportioned upper or lower segment even when the two sides of the rig agree. It is scale-independent; use the separate rig bone-length check if absolute scale also matters.
- **Signed bend:** takes a proximal → hinge → distal chain and two direction-defining reference joints. The two chain directions are projected into the plane perpendicular to the moving normal and measured using a right-handed angle about the normal. Straight is 0°. Reversing the normal reverses the sign. Reversed bend can fail even when the unsigned angle is correct. The interval does not wrap at ±180°. Collapsed segments/normal, vectors parallel to the normal, and a folded angle with an ambiguous side are reported as inconclusive where relevant.
- Rules can set `start`, `end`, and `max_gap_s` (default 0.125). Missing joints or large sampling gaps do not pass. A fail is supported by explicit measured violations even if another rule is inconclusive. An exit code of 0 means pass, 1 means a measured failure, and 2 means evidence needs review (or the input was invalid). Intervals mark the first and last violating sample, not interpolated motion between samples.

The included renderer-style fixtures keep 25% left/right asymmetry on purpose. In the broken trace one sample reverses and stretches the forearm and another stretches the right arm; the trace fails all three checks. The fixtures do not contain a real person's motion data.
