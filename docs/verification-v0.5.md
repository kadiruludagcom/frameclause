# Verification for v0.5

The supplied examples deliberately seed faults and include a control. They measure specific checks, not subjective quality or ability to repair animation automatically.

- **Blender 4.3.2:** Actual headless Workbench captures (8 frames each, 256×144 at 8 fps). The candidate fixed the rendered freeze (0.000–0.875 s) but introduced 2.66 m of planted-foot drift and 0.12 m of floor penetration. Lower-leg length stayed at its declared rest length. Thus a passing pixel-level motion result did not override failed world-space constraints.
- **Three.js r187:** Fixed-step WebGL captures in headless Chromium with SwiftShader and actual Three.js Bones. The courier's 0.000–2.917 s freeze was fixed while an independent signal passed both versions. In the articulated rig fixture, foot drift was 0.64 m in the loose version, 0.00 m in the pinned version. The floor and shin length passed both versions.
- **GIF:** The native reader found a 720 ms hold, a finite-repeat setting and an abrupt wrap in the faulty GIF. The corrected loop passed cadence and seam checks.
- **Analytic rig fixtures:** Six checks were run on clean and deliberately broken traces, including incorrect declared free-flight gravity and out-of-range three-joint angles. Missing joints or missing timing coverage were inconclusive.

Use the automated unittest suite and the individual integration README files to reproduce the results.
