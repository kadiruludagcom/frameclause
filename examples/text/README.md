# Readable captions and overlays

```sh
frameclause text-check examples/text/captions-draft.json --out captions-review
frameclause text-check examples/text/captions-clean.json --out captions-verified
```

Set cue bounds and foreground/background samples from the renderer for safe-area and contrast checks. A flat color pair is not proof against a moving background. The linter measures reading time, authored line breaks, overlap, configured filler phrases and exact approved wording. It suggests glossary, whitespace and wrap edits; it does not silently replace the input or invent a new claim. Number and link tokens are protected from suggestion rewrites, except when a human explicitly supplied different exact expected wording. Do not treat these layout presets as current platform rules.
