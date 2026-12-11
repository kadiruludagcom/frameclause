"""Offline, manifest-authored still-to-frame comparisons with visual evidence."""
from __future__ import annotations

from bisect import bisect_right
import hashlib
import io
import json
from pathlib import Path, PureWindowsPath
import re
import subprocess
import warnings

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from . import animation
from .core import InputError, VIDEO_DEMUXERS, allow, numeric, probe, tool, window

MAX_MANIFEST_BYTES = 128 * 1024
MAX_STILL_BYTES = 32 * 1024 * 1024
MAX_STILL_PIXELS = 24_000_000
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}\Z")
_PTS = re.compile(rb"\bn:\s*0\s+pts:\s*-?\d+\s+pts_time:\s*(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s")
_METRICS = {"rgb_mae", "layout_mae", "palette_distance", "edge_mae"}
_SUFFIX = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}
_RESAMPLE = Image.Resampling.LANCZOS


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_reference(path: Path) -> dict:
    """Read a bounded UTF-8 manifest. Duplicate JSON keys are rejected."""
    try:
        if not path.is_file():
            raise InputError("reference manifest must be a local file")
        with path.open("rb") as stream:
            content = stream.read(MAX_MANIFEST_BYTES + 1)
        if len(content) > MAX_MANIFEST_BYTES:
            raise InputError("reference manifest exceeds 128 KiB")
        document = json.loads(content.decode("utf-8"), object_pairs_hook=_unique_pairs)
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise InputError("could not read the reference manifest as UTF-8 JSON") from exc
    return _validate(document)


def _region(data, label):
    if not isinstance(data, list) or len(data) != 4:
        raise InputError(f"{label}: use [x, y, width, height]")
    x,y,w,h = [numeric(v, label, 0, 1) for v in data]
    if min(w,h) < .03 or x+w > 1+1e-8 or y+h > 1+1e-8:
        raise InputError(f"{label}: region must fit the image and cover at least 3% per side")
    return [x,y,w,h]


def _relative(value):
    if not isinstance(value, str) or not value or len(value) > 1000 or any(c in value for c in "\\\x00:"):
        raise InputError("reference images require workspace-relative paths with forward slashes")
    p = Path(value)
    if p.is_absolute() or PureWindowsPath(value).drive or ".." in p.parts or p.suffix.lower() not in _SUFFIX:
        raise InputError("reference images require local PNG, JPEG or WebP files within the workspace")
    return p


def _validate(raw):
    if not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1:
        raise InputError("reference manifest must contain version: 1")
    allow({"version","checks"}, raw, "reference manifest")
    checks = raw.get("checks")
    if not isinstance(checks,list) or not 1 <= len(checks) <= 24:
        raise InputError("reference manifest requires 1–24 checks")
    seen = set()
    result = []
    for record in checks:
        if not isinstance(record,dict):
            raise InputError("reference check must be an object")
        allow({"id","at_s","reference","media_region","reference_region","max_offset_s","limits"},record,"reference check")
        rid = record.get("id")
        if not isinstance(rid,str) or not _ID.fullmatch(rid) or rid in seen:
            raise InputError("reference IDs must be unique and contain 1–48 ASCII letters, digits, underscores or hyphens")
        seen.add(rid)
        _relative(record.get("reference"))
        row = {"id":rid,"reference":record["reference"],"at_s":numeric(record.get("at_s"),f"{rid}.at_s",0,14400)}
        if ("media_region" in record) != ("reference_region" in record):
            raise InputError(f"{rid}: author both regions or omit both")
        for key in ("media_region","reference_region"):
            if key in record:
                row[key] = _region(record[key], f"{rid}.{key}")
        if "max_offset_s" in record:
            row["max_offset_s"] = numeric(record["max_offset_s"], f"{rid}.max_offset_s", 0, 1)
        limits = record.get("limits")
        if not isinstance(limits,dict) or not limits:
            raise InputError(f"{rid}: specify at least one metric limit")
        allow({"max_"+m for m in _METRICS},limits,f"{rid}.limits")
        row["limits"] = {k:numeric(v, f"{rid}.limits.{k}",0,1) for k,v in limits.items()}
        result.append(row)
    return {"version":1,"checks":result}


def _read_still(root, value):
    rel = _relative(value)
    try:
        path = (root / rel).resolve(strict=True)
        path.relative_to(root)
    except (ValueError,OSError,RuntimeError):
        raise InputError("reference image is missing or outside the workspace") from None
    try:
        if not path.is_file():
            raise InputError("reference image must be a local file")
        with path.open("rb") as stream:
            blob = stream.read(MAX_STILL_BYTES + 1)
        if len(blob) > MAX_STILL_BYTES:
            raise InputError("reference image exceeds 32 MiB")
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(blob), formats=(_SUFFIX[rel.suffix.lower()],)) as source:
                if source.width * source.height > MAX_STILL_PIXELS or getattr(source, "n_frames", 1) != 1:
                    raise InputError("references must be single-frame stills of at most 24 megapixels")
                frame = _opaque(ImageOps.exif_transpose(source))
        return frame, hashlib.sha256(blob).hexdigest()
    except (OSError, ValueError, Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
        raise InputError("reference still could not be decoded as its declared format") from exc


def _opaque(im):
    rgba = im.convert("RGBA")
    bg = Image.new("RGBA", im.size, (24,24,24,255))
    return Image.alpha_composite(bg, rgba).convert("RGB")


def _sample(media, meta, source, at, max_offset, region):
    if at >= meta.duration:
        raise InputError("requested timestamp falls outside the media")
    if source is not None:
        boundaries = np.cumsum([0, *source.intervals])
        i = min(len(source.intervals)-1, bisect_right(boundaries, at+1e-10)-1)
        kind = source.timing
        path = source.files[0] if kind == "gif" else source.files[i]
        try:
            with Image.open(path, formats=(("GIF",) if kind == "gif" else ("PNG",))) as im:
                if kind == "gif":
                    im.seek(i)
                if im.size != source.size:
                    raise InputError("animation dimensions changed while decoding")
                box = _crop_box(im.size, region)
                return _opaque(im.crop(box)), float(boundaries[i])
        except (OSError, ValueError, EOFError) as exc:
            raise InputError("could not decode the selected animation frame") from exc
    x,y,x2,y2 = _crop_box((meta.width,meta.height), region)
    w,h = x2-x,y2-y
    tw,th = _shape(w,h,min(640,max(w,h)))
    args = [tool("ffmpeg"),"-hide_banner","-nostdin","-v","info","-xerror",
            "-threads","2","-protocol_whitelist","file","-format_whitelist",VIDEO_DEMUXERS,
            "-ss",f"{at:.7f}","-i",str(media),"-map","0:V:0","-an","-sn","-dn",
            "-filter_threads","1","-vf",f"format=rgb24,crop={w}:{h}:{x}:{y}:exact=1,scale={tw}:{th}:flags=area,showinfo",
            "-frames:v","1","-threads:v","1","-f","rawvideo","-"]
    try:
        run = subprocess.run(args,capture_output=True,timeout=20,check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise InputError("could not decode a timed video frame") from exc
    pts = _PTS.search(run.stderr)
    if not pts or len(run.stdout) != tw*th*3:
        raise InputError("decoder did not provide both a frame and its presentation timestamp")
    offset = float(pts[1])
    if not -.00001 <= offset <= max_offset + .00001:
        raise InputError(f"closest following video frame is {offset:+.3f}s from the requested timestamp (limit {max_offset:.3f}s)")
    return Image.frombytes("RGB",(tw,th),run.stdout), max(0,at+offset)


def _crop_box(size, region):
    box = window(region,*size)
    if min(box[2]-box[0],box[3]-box[1]) < 16:
        raise InputError("comparison crop is under 16 pixels on one side")
    return box


def _shape(w,h,max_side):
    if w >= h:
        return max_side, max(1,round(max_side*h/w))
    return max(1,round(max_side*w/h)), max_side


def _aligned(media_size, reference_size):
    a,b = media_size
    c,d = reference_size
    # Reject meaningful mismatches; allow integer crop rounding of <=1 pixel.
    if abs(a*d-b*c)>max(a,b,c,d) and abs((a/b)/(c/d)-1)>.005:
        raise InputError("comparison crops have different aspect ratios; author explicit matching regions")


def _luma(ar):
    return ar @ np.array([.2126,.7152,.0722])


def _edge(ar):
    gray = _luma(ar)
    dx = np.diff(gray,axis=1,append=gray[:,-1:])
    dy = np.diff(gray,axis=0,append=gray[-1:,:])
    return np.hypot(dx,dy) / np.sqrt(2)


def _palette(ar):
    q = np.minimum(ar*4,3).astype(np.int16)
    bins = q[...,0]*16 + q[...,1]*4 + q[...,2]
    return np.bincount(bins.ravel(),minlength=64) / bins.size


def _measure(media, ref):
    size = _shape(*ref.size,min(320,max(ref.size)))
    if min(size)<12:
        raise InputError("comparison crop is too narrow for reliable resampling")
    a = np.asarray(media.resize(size,_RESAMPLE),dtype=np.float64) / 255.
    b = np.asarray(ref.resize(size,_RESAMPLE),dtype=np.float64) / 255.
    layout = _shape(*ref.size,24)
    la = np.asarray(media.resize(layout,Image.Resampling.BOX),dtype=np.float64) / 255.
    lb = np.asarray(ref.resize(layout,Image.Resampling.BOX),dtype=np.float64) / 255.
    delta = np.abs(a-b)
    metrics = {"rgb_mae": float(delta.mean()),
               "layout_mae": float(np.abs(_luma(la)-_luma(lb)).mean()),
               "palette_distance": float(np.abs(_palette(a)-_palette(b)).sum()/2),
               "edge_mae": float(np.abs(_edge(a)-_edge(b)).mean())}
    return metrics, (a,b,delta)


def _evidence(out,rid,pictures,actual):
    a,b,delta = pictures
    h,w = a.shape[:2]
    # Keep small vertical crops legible without adding scale to the measurements.
    pane = max(145,w)
    board = Image.new("RGB",(3*pane+32,h+64),(24,24,24))
    d = ImageDraw.Draw(board)
    d.text((8,8),f"{rid}   frame @ {actual:.3f}s",fill="#e6e6e6")
    diff = np.zeros_like(delta)
    diff[...,0] = np.minimum(1,delta.mean(axis=2)*3)
    diff[...,1] = diff[...,0]*.35
    names = ["Reference ROI","Rendered ROI","RGB error (visual gain 3x)"]
    for index,ar in enumerate((b,a,diff)):
        x=8+index*(pane+8)
        d.text((x,28),names[index],fill="#e6e6e6")
        board.paste(Image.fromarray(np.rint(ar*255).astype(np.uint8)),(x+(pane-w)//2,48))
    filename = f"{rid}-comparison.png"
    # Never follow a stale symlink or replace an existing evidence file.
    with (out/filename).open("xb") as stream:
        board.save(stream, format="PNG")
    return [filename]


def reference_check(media:Path, document:dict, root:Path, out:Path, *, sequence_fps=None) -> dict:
    config = _validate(document)
    root = root.resolve(strict=True)
    try:
        media = media.resolve(strict=True)
        media.relative_to(root)
    except (OSError, ValueError, RuntimeError) as exc:
        raise InputError("reference-check media must be in the workspace") from exc
    out.mkdir(parents=True,exist_ok=True)
    source = animation.source(media, sequence_fps)
    meta = probe(media,sequence_fps,source=source)
    if meta.width * meta.height > MAX_STILL_PIXELS:
        raise InputError("reference-check media exceeds 24 megapixels per frame")
    findings = []
    for check in config["checks"]:
        rid, at = check["id"], check["at_s"]
        row = {"rule":rid,"kind":"reference","status":"inconclusive","at_s":at,
               "intervals":[{"start":at,"end":at,"status":"inconclusive","evidence":[]}],"evidence":[]}
        try:
            region = check.get("media_region",[0,0,1,1])
            rr = check.get("reference_region",[0,0,1,1])
            ref, digest = _read_still(root,check["reference"])
            ref = ref.crop(_crop_box(ref.size,rr))
            crop = _crop_box((meta.width,meta.height),region)
            _aligned((crop[2]-crop[0],crop[3]-crop[1]),ref.size)
            frame, actual = _sample(media,meta,source,at,check.get("max_offset_s",.15),region)
            metrics,pictures = _measure(frame,ref)
            violations = {k:metrics[k[4:]] for k,v in check["limits"].items() if metrics[k[4:]]>v}
            status = "fail" if violations else "pass"
            evidence = _evidence(out,rid,pictures,actual)
            row.update({"status":status,"message":(
                "; ".join(f"{k[4:]} {v:.4f} exceeds {check['limits'][k]:.4f}" for k,v in sorted(violations.items()))
                if violations else "selected frame meets authored pixel thresholds"),
                "actual_time_s":round(actual,7),"offset_s":round(actual-at,7),"reference_sha256":digest,
                "media_region":region,"reference_region":rr,
                "metrics":{k:round(v,8) for k,v in metrics.items()},"limits":check["limits"],"evidence":evidence,
                "intervals":[{"start":actual,"end":actual,"status":status,"evidence":evidence}]})
        except (InputError,OSError) as exc:
            row["message"] = str(exc)
        findings.append(row)
    statuses = {r["status"] for r in findings}
    code = 2 if "inconclusive" in statuses else 1 if "fail" in statuses else 0
    return {"schema":1,"decision":("pass","fail","needs_review")[code],"exit_code":code,"findings":findings}
