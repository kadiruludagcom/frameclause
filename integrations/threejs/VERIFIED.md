# Verification

- Three.js r187, Node.js 24, Chromium 159 headless shell with SwiftShader.
- Two real WebGL captures: frozen courier and corrected courier, each 36 local frames at 12 FPS, 480×320.
- Encoded both outputs as H.264 MP4 and compared them with one motion/delivery contract using FrameClause v0.4.
- The frozen courier failed from 0.000 to 2.917 seconds and emitted two marked PNG evidence frames. The corrected courier passed. The moving background signal and delivery passed in both.
- `node verify.mjs freeze move verified/compare.json` independently checked the locked vs changing projected regions, exact timeline sampling and FrameClause outcomes.
- Exported world-space samples from three actual Three.js Bones in headless Chrome using the optional rig hook. FrameClause flagged 0.64 m of planted-foot drift against a 0.03 m limit; the planted edit measured 0.00 m. Both versions passed floor and shin-length checks.
- Two Node tests passed: bone hierarchy transforms and unit conversion, and malformed telemetry rejection.
- Also verified both original PNG sequences directly with the FrameClause v0.5 CLI (no H.264 intermediary): same 0.000–2.917 s courier failure, fixed candidate, unchanged signal and format. Both real rig telemetry files were checked via the v0.5 CLI (exit 1 then 0).
- Independently rendered the visible articulated leg fixture in WebGL with 36 frames per variant. The foot moved 0.64 m in the drifting clip and 0.00 m in the pinned clip; floor and shin-length still passed. These were checked from emitted world-space bone samples with the v0.5 CLI.
