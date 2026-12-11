# GIF QA demo

Generate a loop with an abrupt wrap, one 720 ms hold and finite repetition, plus a corrected control:

```sh
python examples/gif/make_loop.py gif-demo
frameclause compare gif-demo/broken.gif gif-demo/smooth.gif --shot-list examples/gif/loop-shots.json --out gif-comparison --json
```

The CLI reports both rule IDs as fixed. On the baseline it found the 0.630–1.350 s stored-frame hold and the visual wrap at 2.330 s. Timing is encoded GIF timing, not a claim about the playback speed of every viewer.
