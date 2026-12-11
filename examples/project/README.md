# Project manifest template

Place the video, optional renderer-exported rig trace, and shot lists beside the manifest, then run:

```sh
frameclause project-check project.json --out review --json
frameclause project-compare baseline/project.json candidate/project.json --out revision --json
```

The template names example inputs; supply your own media. The test suite creates its own local fixtures. The test suite includes generated video, audio, and rig fixtures and exercises their reports together.

The report is local HTML and JSON. Project assets use workspace-relative paths. A changed or removed rule gets review status rather than being counted as a fix. Use the same rule IDs and requirements to compare revisions.
