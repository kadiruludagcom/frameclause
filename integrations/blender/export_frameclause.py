"""Export evaluated Blender locations, projected shot bounds and optional PNGs.

Invoke using blender --background --python-exit-code 1 file.blend
  --python export_frameclause.py -- --config spec.json --out new-directory [--render]
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector


def config_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--render", action="store_true")
    return parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])


def world_point(scene, graph, locator):
    dob = scene.objects[locator["object"]]
    obj = dob.evaluated_get(graph)
    if "bone" not in locator:
        return obj.matrix_world.translation
    bone = obj.pose.bones[locator["bone"]]
    end = locator.get("endpoint", "head")
    if end not in {"head", "tail"}:
        raise ValueError(f"Invalid bone endpoint {end!r}")
    return obj.matrix_world @ getattr(bone, end)


def object_bounds(scene, graph, camera, name):
    obj = scene.objects[name].evaluated_get(graph)
    bbox = obj.bound_box
    if bbox is None or all(tuple(v) == (-1, -1, -1) for v in bbox):
        raise ValueError(f"{name}: object does not supply an evaluated bounding box")
    points = [world_to_camera_view(scene, camera, obj.matrix_world @ Vector(v)) for v in bbox]
    if min(p.z for p in points) <= 0:
        raise ValueError(f"{name}: bounds cross or lie behind the active camera")
    return min(p.x for p in points), min(1 - p.y for p in points), max(p.x for p in points), max(1 - p.y for p in points)


def region(bounds, padding):
    x0 = max(0, min(b[0] for b in bounds) - padding)
    y0 = max(0, min(b[1] for b in bounds) - padding)
    x1 = min(1, max(b[2] for b in bounds) + padding)
    y1 = min(1, max(b[3] for b in bounds) + padding)
    if x1 - x0 < .03 or y1 - y0 < .03:
        raise ValueError("A projected region is off screen or too small")
    return [round(n, 7) for n in (x0, y0, x1 - x0, y1 - y0)]


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def run(args):
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    scene = bpy.context.scene
    render = scene.render
    start, finish = cfg.get("start_frame", scene.frame_start), cfg.get("end_frame", scene.frame_end)
    if type(start) is not int or type(finish) is not int or start >= finish or finish - start > 20000:
        raise ValueError("Expected a frame-aligned inclusive range of 2–20001 frames")
    if render.use_border or render.pixel_aspect_x != render.pixel_aspect_y:
        raise ValueError("Render borders and non-square pixels are not supported")
    fps = render.fps / render.fps_base
    scale = scene.unit_settings.scale_length
    padding = float(cfg.get("padding", .05))
    if not math.isfinite(padding) or not 0 <= padding <= .25:
        raise ValueError("'padding' must be between 0 and 0.25")
    subjects, locators = cfg.get("subjects", []), cfg.get("joints", {})
    if locators and (not cfg.get("rig_rules") or finish - start >= 10000 or (finish - start) / fps > 3600):
        raise ValueError("Rig export requires rig_rules and at most 10,000 samples over 3,600 seconds")
    if not subjects and not locators:
        raise ValueError("Declare subjects and/or joints in the config")
    ids = [s["id"] for s in subjects]
    if len(ids) != len(set(ids)) or any(not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,30}", s) for s in ids):
        raise ValueError("Expected unique FrameClause subject IDs")
    projected = {s["id"]: [] for s in subjects}
    samples = []
    previous = scene.frame_current
    previous_subframe = scene.frame_subframe
    try:
        for frame in range(start, finish + 1):
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            camera = scene.camera.evaluated_get(graph) if scene.camera else None
            if subjects and (not camera or camera.data.type not in {"PERSP", "ORTHO"}):
                raise ValueError("An active perspective or orthographic camera is required")
            for s in subjects:
                projected[s["id"]].append(object_bounds(scene, graph, camera, s["object"]))
            if locators:
                samples.append({
                    "time": round((frame - start) / fps, 9),
                    "joints": {k: [round(scale * n, 8) for n in world_point(scene, graph, locator)] for k, locator in locators.items()},
                })

        duration = round((finish - start + 1) / fps, 9)
        width = render.resolution_x * render.resolution_percentage // 100
        height = render.resolution_y * render.resolution_percentage // 100
        args.out.mkdir(parents=True, exist_ok=False)
        if subjects:
            normalized = [
                dict(id=s["id"], expect=s["expect"], region=region(projected[s["id"]], padding),
                     **{k: s[k] for k in ("threshold", "min_duration") if k in s})
                for s in subjects
            ]
            save(args.out / "shot-list.json", {
                "version": 1,
                "sample_fps": min(24, max(2, round(fps))),
                "analysis_width": min(768, max(128, width)),
                "delivery": {"width": width, "height": height, "duration": duration,
                             "tolerance": .06, "fps": fps, "fps_tolerance": .02},
                "shots": [{"id": "render", "start": 0, "end": duration, "subjects": normalized}],
            })
        if locators:
            save(args.out / "rig.json", {"version": 1, "units": "m", "up_axis": "z",
                                        "samples": samples, "rules": cfg.get("rig_rules", [])})
        if args.render:
            frames = args.out / "frames"
            frames.mkdir()
            render.image_settings.file_format = "PNG"
            render.image_settings.color_mode = "RGB"
            render.use_file_extension = True
            for index, frame in enumerate(range(start, finish + 1), 1):
                scene.frame_set(frame)
                render.filepath = str((frames / f"{index:06d}.png").resolve())
                bpy.ops.render.render(write_still=True)
    finally:
        scene.frame_set(previous, subframe=previous_subframe)


if __name__ == "__main__":
    run(config_args())

