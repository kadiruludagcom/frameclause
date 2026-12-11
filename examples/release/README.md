# Master-to-delivery gate

Use a rendered master and a delivery export of exactly the same edit and camera. Do not compare different cuts as if their pixel differences were compression defects.

- `quality-check` measures luma MAE, block SSIM, PSNR, gradient detail retention, and changing master/candidate residuals between synchronized samples. Thresholds are region-specific; proof images are ordered master crop, delivery crop, amplified absolute error. These are not a calibrated perceptual/video-quality score or a medical flicker certificate. Chromatic fidelity is not measured by this route.
- `release-check` requires every listed export to be a project asset with at least one explicit required visual or brief check. It blocks on project or pixel failures, and requests review for missing requirements, inconsistent inputs or unanswered checks. The example lists a typical short clip; supply the project and your own exports. Scope audio and style conditions to the actual intended shot.
- `release-verify` validates the files and machine-readable report bytes against a ready receipt. Verification does not establish the identity of whoever authored the receipt; retain the receipt in a trusted place. This does not upload or publish anything.

```sh
frameclause quality-check master.mp4 final.mp4 --contract quality.json --out pixel-check --json
frameclause release-check release.json --out delivery-qa --json
frameclause release-verify delivery-qa/release-receipt.json --root . --json
```

A low-resolution export enlarged to the same pixel dimensions can pass a format check and still fail detail retention. The controlled example uses that exact distinction.
