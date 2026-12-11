# Delivery fixes and editorial review

Run `frameclause doctor` first. It checks that FFmpeg and FFprobe can start and reports whether the H.264 and AAC encoders are available. Blender is optional for these commands. [FFmpeg download](https://ffmpeg.org/download.html).

## Fix an export without Blender

```sh
frameclause repair-media draft.mp4 --canvas portrait --max-peak-dbfs -6 --out delivery --dry-run
frameclause repair-media draft.mp4 --canvas portrait --max-peak-dbfs -6 --out final-delivery --json
```

Use a new output directory each time. Choose `portrait` (1080×1920), `landscape` (1920×1080), or `square` (1080×1080). The picture is fitted with black padding if needed, not cropped. The optional peak ceiling only turns audio down; an already quiet file is not boosted. It measures decoded **sample peaks**, not LUFS, and cannot recover already clipped or missing audio. It checks the encoded candidate and withholds it if duration, canvas, audio or peak measurements do not match. No automatic FPS or cuts; the source is not overwritten.

This is a single picture stream with optional single audio stream workflow. HDR, non-square pixels, attached art, subtitle streams and multiple tracks need a separate editorial decision. Alpha-channel footage is not padded. For re-encoding details, see the [FFmpeg filter documentation](https://ffmpeg.org/ffmpeg-filters.html).

## Decide what needs a human eye

```sh
frameclause visual-review draft.mp4 --out look --json
```

Read `look/visual-review.html` or hand its JSON and PNG to a vision-capable agent. The sheet shows color frames without a grid over the picture. It surfaces sampled brightness extremes, low image detail and large brightness changes. Use them as review cues, not as faults: a dark scene, an intentional cut, flash or simple animation can all be valid. There is no aesthetics score, realism decision or automatic approval. Check framing, continuity and motion in the original around those timestamps. For evidence tied to a reference crop or actual renderer telemetry, use the [manual](manual.md).

## Start from a known example

```sh
frameclause quickstart --out first-run
```

This is entirely local and does not send media, install tools or ask for a model or API key. It generates a two-second synthetic clip, fits a portrait canvas, lowers the audio ceiling and writes a color review pack. Check `first-run/quickstart-result.json`.
