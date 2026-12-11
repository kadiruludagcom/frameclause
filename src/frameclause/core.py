"""Versioned input contract and offline evidence extraction."""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from collections import deque
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterator

import numpy as np
from PIL import Image, ImageDraw


# Keep FFmpeg off playlist/concat/image-sequence demuxers for encoded local inputs.
VIDEO_DEMUXERS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi"
AUDIO_DEMUXERS = VIDEO_DEMUXERS + ",wav,flac,mp3,aac,ogg,opus,aiff"


class InputError(Exception):
    """Trusted boundary rejects unsupported or inconclusive inputs."""


@dataclass(frozen=True)
class Video:
    width: int
    height: int
    duration: float
    fps: float
    audio: bool
    timing: str = "video"
    frame_count: int | None = None
    loop_count: int | None = None


@dataclass
class Finding:
    rule: str
    kind: str
    status: str
    message: str
    start: float | None = None
    end: float | None = None
    value: float | None = None
    expected: str | None = None
    evidence: list[str] = field(default_factory=list)
    region: list[float] | None = None
    severity: str | None = None
    evidence_clip: str | None = None


@dataclass
class Report:
    path: str
    video: Video
    sample_fps: int
    findings: list[Finding]

    @property
    def exit_code(self) -> int:
        if any(f.status == "inconclusive" for f in self.findings):
            return 2
        return 1 if any(f.status == "fail" for f in self.findings) else 0

    def export(self) -> dict[str, Any]:
        return {"schema": 1, "exit_code": self.exit_code, **asdict(self)}


def numeric(x: Any, label: str, lo: float, hi: float) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        raise InputError(f"{label} must be a number")
    try:
        if not math.isfinite(x) or not lo <= x <= hi:
            raise InputError(f"{label} must be between {lo} and {hi}")
    except OverflowError as exc:
        raise InputError(f"{label} is too large") from exc
    return float(x)


def fraction(x: Any, label: str) -> Fraction:
    try:
        if not isinstance(x, str) or len(x) > 32:
            raise ValueError
        value = Fraction(x.replace(":", "/"))
        if not 0 < value <= 1000:
            raise ValueError
        return value
    except (ValueError, ZeroDivisionError):
        raise InputError(f"{label} must be a positive ratio such as 9:16") from None


def allow(fields: set[str], node: dict[str, Any], label: str) -> None:
    extra = node.keys() - fields
    if extra:
        raise InputError(f"{label}: unknown field(s) {', '.join(sorted(extra))}")


def validate(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1:
        raise InputError("contract must contain version: 1")
    allow({"version", "sample_fps", "analysis_width", "rules"}, raw, "contract")
    fps = raw.get("sample_fps", 6)
    width = raw.get("analysis_width", 320)
    if type(fps) is not int or not 2 <= fps <= 24:
        raise InputError("sample_fps must be an integer between 2 and 24")
    if type(width) is not int or not 128 <= width <= 768:
        raise InputError("analysis_width must be an integer between 128 and 768")
    rules = raw.get("rules")
    if not isinstance(rules, list) or not 1 <= len(rules) <= 32:
        raise InputError("rules must contain 1–32 entries")
    seen = set()
    cleaned = []
    for data in rules:
        if not isinstance(data, dict):
            raise InputError("each rule must be an object")
        r = dict(data)
        label = r.get("id")
        if not isinstance(label, str) or not label.strip() or len(label) > 80 or label in seen:
            raise InputError("rule IDs must be unique, nonempty strings of at most 80 characters")
        seen.add(label)
        t = r.get("type")
        if t == "format":
            allow({"id", "type", "aspect", "duration", "tolerance", "audio", "fps", "fps_tolerance", "width", "height"}, r, label)
            if not r.keys() & {"aspect", "duration", "audio", "fps", "width", "height"}:
                raise InputError(f"{label}: specify at least one delivery property")
            if "aspect" in r:
                fraction(r["aspect"], f"{label}.aspect")
            if "duration" in r:
                r["duration"] = numeric(r["duration"], f"{label}.duration", .01, 14400.)
                r["tolerance"] = numeric(r.get("tolerance", .10), f"{label}.tolerance", 0, 60)
            elif "tolerance" in r:
                raise InputError(f"{label}: tolerance needs duration")
            if "audio" in r and type(r["audio"]) is not bool:
                raise InputError(f"{label}: audio must be true or false")
            for dimension in ("width", "height"):
                if dimension in r and (type(r[dimension]) is not int or not 1 <= r[dimension] <= 16384):
                    raise InputError(f"{label}.{dimension} must be an integer from 1 to 16384")
            if "fps" in r:
                r["fps"] = numeric(r["fps"], f"{label}.fps", .01, 1000)
                r["fps_tolerance"] = numeric(r.get("fps_tolerance", .05), f"{label}.fps_tolerance", 0, 10)
            elif "fps_tolerance" in r:
                raise InputError(f"{label}: fps_tolerance needs fps")
        elif t == "loop":
            allow({"id","type","max_seam_delta","max_ratio","min_step_delta"},r,label)
            r["max_seam_delta"]=numeric(r.get("max_seam_delta",.065),"max_seam_delta",0,1)
            r["max_ratio"]=numeric(r.get("max_ratio",3.),"max_ratio",1,100)
            r["min_step_delta"]=numeric(r.get("min_step_delta",.003),"min_step_delta",.0001,1)
        elif t == "cadence":
            allow({"id","type","max_hold_s","min_frames","infinite_loop"},r,label)
            if not r.keys() & {"max_hold_s","min_frames","infinite_loop"}:
                raise InputError(f"{label}: specify at least one cadence requirement")
            if "max_hold_s" in r:
                r["max_hold_s"]=numeric(r["max_hold_s"],"max_hold_s",.01,60)
            if "min_frames" in r and (type(r["min_frames"]) is not int or not 1<=r["min_frames"]<=10000):
                raise InputError("min_frames must be an integer from 1 to 10000")
            if "infinite_loop" in r and type(r["infinite_loop"]) is not bool:
                raise InputError("infinite_loop must be a boolean")
        elif t == "flash":
            allow({"id","type","start","end","min_delta","return_delta","max_pulse_s","region"},r,label)
            r["start"]=numeric(r.get("start",0),"flash.start",0,14400)
            if "end" in r:
                r["end"]=numeric(r["end"],"flash.end",.01,14400)
                if r["end"]<=r["start"]:raise InputError("flash end must follow start")
            r["min_delta"]=numeric(r.get("min_delta",.25),"min_delta",.01,1)
            r["return_delta"]=numeric(r.get("return_delta",.07),"return_delta",0,.5)
            if r["return_delta"]>=r["min_delta"]:raise InputError("flash return_delta must be smaller than min_delta")
            r["max_pulse_s"]=numeric(r.get("max_pulse_s",.35),"max_pulse_s",.04,2)
            rect=r.get("region",[0,0,1,1])
            if not isinstance(rect,list) or len(rect)!=4:raise InputError("flash.region requires a normalized rectangle")
            x,y,rw,rh=[numeric(v,"flash.region",0,1) for v in rect]
            if min(rw,rh)<.03 or x+rw>1.000001 or y+rh>1.000001:raise InputError("flash region must fit the frame")
            r["region"]=[x,y,rw,rh]
        elif t == "black":
            allow({"id", "type", "start", "end", "min_duration", "black_level", "min_dark_fraction"}, r, label)
            r["start"] = numeric(r.get("start", 0), f"{label}.start", 0, 14400)
            if "end" in r:
                r["end"] = numeric(r["end"], f"{label}.end", .01, 14400)
                if r["end"] <= r["start"]:
                    raise InputError(f"{label}: end must follow start")
            r["min_duration"] = numeric(r.get("min_duration", .4), f"{label}.min_duration", .1, 60)
            r["black_level"] = numeric(r.get("black_level", 20), f"{label}.black_level", 0, 96)
            r["min_dark_fraction"] = numeric(r.get("min_dark_fraction", .98), f"{label}.min_dark_fraction", .5, 1)
        elif t in ("motion", "camera"):
            opts = {"threshold", "min_duration", "anchor", "min_confidence", "expect"} if t == "motion" else {"max_shift_px", "min_confidence"}
            allow({"id", "type", "region", "start", "end"} | opts, r, label)
            region = r.get("region")
            if not isinstance(region, list) or len(region) != 4:
                raise InputError(f"{label}.region must be [x, y, width, height] in 0–1 coordinates")
            x, y, w, h = [numeric(v, f"{label}.region", 0, 1) for v in region]
            if min(w, h) < .03 or x + w > 1.000001 or y + h > 1.000001:
                raise InputError(f"{label}.region must fit within the frame and cover >=3% per side")
            r["region"] = [x, y, w, h]
            r["start"] = numeric(r.get("start", 0), f"{label}.start", 0, 14400.)
            if "end" in r:
                r["end"] = numeric(r["end"], f"{label}.end", .01, 14400.)
                if r["end"] <= r["start"]:
                    raise InputError(f"{label}: end must follow start")
            if t == "motion":
                if r.get("expect", "move") not in ("move", "hold"):
                    raise InputError(f"{label}.expect must be move or hold")
                r["threshold"] = numeric(r.get("threshold", .014), f"{label}.threshold", .001, .5)
                r["min_duration"] = numeric(r.get("min_duration", 1.0), f"{label}.min_duration", .25, 60)
                if "anchor" in r:
                    rect=r["anchor"]
                    if not isinstance(rect,list) or len(rect)!=4:
                        raise InputError(f"{label}.anchor must be [x, y, width, height]")
                    ax,ay,aw,ah=[numeric(v,f"{label}.anchor",0,1) for v in rect]
                    if min(aw,ah)<.05 or ax+aw>1.000001 or ay+ah>1.000001:
                        raise InputError(f"{label}.anchor must fit the frame and cover >=5% per side")
                    r["anchor"]=[ax,ay,aw,ah]
                    r["min_confidence"]=numeric(r.get("min_confidence",8.),f"{label}.min_confidence",3,80)
                elif "min_confidence" in r:
                    raise InputError(f"{label}: min_confidence requires an anchor")
            else:
                r["max_shift_px"] = numeric(r.get("max_shift_px", 4.0), f"{label}.max_shift_px", .5, 180)
                r["min_confidence"] = numeric(r.get("min_confidence", 7.), f"{label}.min_confidence", 3, 80)
        else:
            raise InputError(f"{label}: unknown type (expected format, motion, camera, black, flash, loop or cadence)")
        cleaned.append(r)
    return {"version": 1, "sample_fps": fps, "analysis_width": width, "rules": cleaned}


def read_contract(path: Path) -> dict[str, Any]:
    try:
        if path.stat().st_size > 262144:
            raise InputError("contract is larger than 256 KiB")
        return validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeError, ValueError) as e:
        raise InputError(f"cannot read contract: {e}") from e


def tool(name: str) -> str:
    binary = shutil.which(name)
    if not binary:
        raise InputError(f"{name} was not found on PATH")
    return binary


def probe(path: Path, sequence_fps:float|None=None, *, source=None) -> Video:
    from .animation import source as open_source
    source=source if source is not None else open_source(path,sequence_fps)
    if source is not None:
        duration=source.duration
        return Video(*source.size,duration,len(source.intervals)/duration,False,source.timing,len(source.intervals),source.loop)
    if not path.is_file():
        raise InputError(f"not a local file: {path}")
    if path.suffix.lower() not in {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi"}:
        raise InputError("unsupported video extension; use MP4, MOV, MKV, WebM or AVI")
    try:
        proc = subprocess.run([tool("ffprobe"), "-v", "error", "-protocol_whitelist", "file", "-format_whitelist", VIDEO_DEMUXERS, "-show_streams", "-show_format", "-of", "json", str(path.resolve())], capture_output=True, timeout=30, check=True)
        doc = json.loads(proc.stdout)
        v = next(s for s in doc["streams"] if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic"))
        dur = float(v.get("duration") if v.get("duration") not in (None, "N/A") else doc["format"]["duration"])
        rate = float(Fraction(v.get("avg_frame_rate", "0/1")))
        w, h = int(v["width"]), int(v["height"])
        rotation = int(float(next((s["rotation"] for s in v.get("side_data_list", []) if "rotation" in s), v.get("tags", {}).get("rotate", 0)))) % 360
        if rotation in (90, 270):
            w, h = h, w
        if not math.isfinite(dur) or dur <= 0 or not 1 <= w <= 16384 or not 1 <= h <= 16384:
            raise ValueError("invalid dimensions or duration")
        return Video(w, h, dur, rate, any(x.get("codec_type") == "audio" for x in doc["streams"]))
    except (subprocess.SubprocessError, OSError, KeyError, TypeError, ValueError, ZeroDivisionError, StopIteration) as e:
        raise InputError("could not read a playable local video with known duration") from e


def stream_frames(path: Path, width: int, height: int, fps: int, end: float, *, source=None) -> Iterator[np.ndarray]:
    if source is not None:
        from .animation import sampled
        yield from sampled(source,width,height,fps,end)
        return
    args = [tool("ffmpeg"), "-hide_banner", "-nostdin", "-v", "error", "-xerror", "-threads", "3", "-protocol_whitelist", "file", "-format_whitelist", VIDEO_DEMUXERS, "-i", str(path.resolve()), "-map", "0:V:0", "-an", "-sn", "-dn", "-filter_threads", "1", "-vf", f"fps={fps},scale={width}:{height}:flags=area,format=gray", "-t", f"{end:.7f}", "-threads:v", "1", "-f", "rawvideo", "-"]
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    size = width * height
    try:
        assert proc.stdout is not None and proc.stderr is not None
        while True:
            block = proc.stdout.read(size)
            if not block:
                break
            if len(block) != size:
                raise InputError("decoded frame was incomplete")
            yield np.frombuffer(block, dtype=np.uint8).reshape(height, width)
        err = proc.stderr.read()
        if proc.wait(timeout=15):
            raise InputError("video decoder failed: " + err.decode("utf-8", "replace").strip()[-400:])
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()


def window(region: list[float], w: int, h: int) -> tuple[int, int, int, int]:
    x, y, rw, rh = region
    return max(0, round(x*w)), max(0, round(y*h)), min(w, round((x+rw)*w)), min(h, round((y+rh)*h))


def motion_score(a: np.ndarray, b: np.ndarray) -> float:
    diff = b.astype(np.int16) - a.astype(np.int16)
    delta = np.abs(diff - np.median(diff))
    # Suppress <=2 gray steps from lightly compressed stationary backgrounds.
    return float(np.maximum(0, delta - 2).mean() / 255.0)


def estimate_shift(a: np.ndarray, b: np.ndarray) -> tuple[float, float, float] | None:
    """Frequency-domain translation on a stationary textured ROI, not a pan/tilt model."""
    a = a.astype(float); b = b.astype(float)
    if min(a.shape) < 12 or min(a.std(), b.std()) < 3.0:
        return None
    win = np.outer(np.hanning(a.shape[0]), np.hanning(a.shape[1]))
    A = np.fft.rfft2((a-a.mean())*win)
    B = np.fft.rfft2((b-b.mean())*win)
    ph = B*A.conj()
    cc = np.fft.irfft2(ph/np.maximum(abs(ph), 1e-8), s=a.shape, axes=(0, 1))
    peak = np.unravel_index(int(cc.argmax()), cc.shape)
    y,x = peak
    yy,xx = np.ogrid[:a.shape[0], :a.shape[1]]
    dy=np.minimum(abs(yy-y),a.shape[0]-abs(yy-y))
    dx=np.minimum(abs(xx-x),a.shape[1]-abs(xx-x))
    flank=cc[(dy>3)|(dx>3)]
    conf=float((cc[peak]-flank.mean())/max(float(flank.std()),1e-6))
    if x>a.shape[1]//2: x-=a.shape[1]
    if y>a.shape[0]//2: y-=a.shape[0]
    return float(x), float(y), conf


def proof(frame: np.ndarray, box: tuple[int, int, int, int], name: str, out: Path) -> str:
    im = Image.fromarray(frame).convert("RGB")
    d = ImageDraw.Draw(im)
    x, y, xe, ye = box
    d.rectangle((x,y,max(x,xe-1),max(y,ye-1)), outline="#ffb653", width=3)
    p = out / name
    im.save(p, format="PNG")
    return p.name


class SampleRule:
    def __init__(self, r: dict[str, Any], n: int, out: Path, meta: Video, width: int, height: int, hz: int):
        self.r, self.n, self.out, self.hz = r, n, out, hz
        self.start,self.end = r["start"], min(r.get("end", meta.duration),meta.duration)
        self.box = window(r.get("region", [0,0,1,1]), width, height)
        self.anchor=window(r["anchor"],width,height) if r.get("anchor") else None
        self.full_prev: np.ndarray | None=None
        self.misses=0
        self.prev = self.ref = self.start_image = self.end_image = None
        self.pt = self.st = self.peak = 0.
        self.max_shift = 0.
        self.num = self.reliable = 0
        self.issues: list[Finding] = []
        self.diff: deque[float] = deque(maxlen=3)
        self.bad_window = r.get("end", meta.duration) > meta.duration + 1/hz or self.end-self.start < 2/hz or min(self.box[2]-self.box[0], self.box[3]-self.box[1]) < 12

    def feed(self, frame: np.ndarray, t: float) -> None:
        if self.bad_window or not self.start <= t < self.end:
            return
        x,y,xe,ye = self.box
        roi=frame[y:ye,x:xe]
        if self.r["type"] == "black":
            self.num += 1
            value = float(np.count_nonzero(roi <= self.r["black_level"]) / roi.size)
            if value >= self.r["min_dark_fraction"]:
                if self.start_image is None:
                    self.start_image, self.st, self.peak = frame, t, value
                self.end_image = frame
                self.peak = min(self.peak, value)
            else:
                self.close(t)
            self.pt = t
            return
        if self.r["type"] == "motion":
            if self.prev is not None:
                self.num+=1
                if self.anchor:
                    xa,ya,xae,yae=self.anchor
                    fit=estimate_shift(self.full_prev[ya:yae,xa:xae],frame[ya:yae,xa:xae])
                    if fit:
                        dx,dy,confidence=fit
                        dx,dy=round(dx),round(dy)
                        # Compare only over the overlap; wrapping would invent motion at the edges.
                        x0,x1=max(x,-dx),min(xe,frame.shape[1]-dx)
                        y0,y1=max(y,-dy),min(ye,frame.shape[0]-dy)
                    if (not fit or confidence<self.r["min_confidence"] or
                            max(0,x1-x0)*max(0,y1-y0) < (xe-x)*(ye-y)*.8):
                        self.close(self.pt)
                        self.diff.clear()
                        self.misses+=1
                        self.prev,self.full_prev,self.pt=roi,frame,t
                        return
                    val=motion_score(self.full_prev[y0:y1,x0:x1],frame[y0+dy:y1+dy,x0+dx:x1+dx])
                else:
                    val=motion_score(self.prev,roi)
                self.diff.append(val)
                median=float(np.median(self.diff))
                expected_move = self.r.get("expect", "move") == "move"
                if (median < self.r["threshold"]) == expected_move:
                    if self.start_image is None:
                        self.start_image=self.full_prev
                        self.st=self.pt
                        self.peak=0.
                    self.end_image=frame
                    self.peak=max(self.peak,median)
                else:
                    self.close(self.pt)
            self.pt=t
            self.prev,self.full_prev=roi,frame
            return
        if self.ref is None:
            self.ref=roi
            return
        self.num+=1
        fit=estimate_shift(self.ref,roi)
        if fit is None:
            return
        x,y,conf=fit
        if conf < self.r["min_confidence"]:
            return
        self.reliable+=1
        val=math.hypot(x,y)
        if val>self.max_shift:
            self.max_shift=val
            self.peak=t
            self.end_image=frame

    def close(self,t:float) -> None:
        if self.start_image is None:
            return
        if t-self.st+1e-7 >= self.r["min_duration"]:
            j=len(self.issues)+1
            samples=[]
            if j<=8:
                samples=[proof(self.start_image,self.box,f"rule-{self.n:02}-{j:02}-start.png",self.out),
                         proof(self.end_image,self.box,f"rule-{self.n:02}-{j:02}-end.png",self.out)]
            k = self.r["type"]
            if k == "black":
                message, expected = "Sustained near-black frames detected.", "no sustained near-black interval"
            elif self.r.get("expect", "move") == "hold":
                message, expected = "Unexpected motion inside the region expected to hold.", f"motion < {self.r['threshold']}"
            else:
                message, expected = "Expected movement was not detected inside the selected region.", f"motion >= {self.r['threshold']}"
            self.issues.append(Finding(self.r["id"], k, "fail", message,
                                       round(self.st,3),round(t,3),round(self.peak,6),expected,samples))
        self.start_image=None

    def finish(self) -> list[Finding]:
        r=self.r
        k=r["type"]
        if self.bad_window or self.num<2:
            return [Finding(r["id"],k,"inconclusive","The requested interval or region could not supply enough samples.")]
        if k=="black":
            self.close(min(self.end,self.pt+1/self.hz))
            return self.issues or [Finding(r["id"],k,"pass","No sustained near-black interval reached the rule duration.")]
        if k=="motion":
            self.close(self.pt)
            if self.anchor and self.misses/self.num > .25:
                return self.issues + [Finding(r["id"],k,"inconclusive","Camera correction had insufficient reliable overlap; choose a textured static anchor.")]
            message = ("No continuous unexpected-motion interval reached the rule duration." if r.get("expect") == "hold"
                       else "No continuous low-motion interval reached the rule duration.")
            return self.issues or [Finding(r["id"],k,"pass",message)]
        if self.reliable / self.num < .65:
            return [Finding(r["id"],k,"inconclusive","Not enough reliable background matches; choose a stationary textured region within one shot.")]
        if self.max_shift>r["max_shift_px"]:
            samples=[proof(self.end_image,self.box,f"rule-{self.n:02}-drift.png",self.out)]
            return [Finding(r["id"],k,"fail","Background translation exceeded the allowed drift.",round(self.peak,3),round(self.peak,3),round(self.max_shift,3),f"<= {r['max_shift_px']} px at analysis resolution",samples)]
        return [Finding(r["id"],k,"pass","Tracked background stayed within the allowed drift.",value=round(self.max_shift,3))]


def formats(r: dict[str, Any], video:Video) -> list[str]:
    causes=[]
    if "aspect" in r and Fraction(video.width,video.height)!=fraction(r["aspect"],"aspect"):
        causes.append(f"expected {r['aspect']}; got {video.width}×{video.height}")
    if "duration" in r and abs(r["duration"]-video.duration)>r["tolerance"]+1e-9:
        causes.append(f"expected {r['duration']}s ±{r['tolerance']}s; got {video.duration:.3f}s")
    if "audio" in r and video.audio!=r["audio"]:
        causes.append("audio stream required" if r["audio"] else "audio stream not permitted")
    for dimension in ("width", "height"):
        if dimension in r and r[dimension] != getattr(video, dimension):
            causes.append(f"expected {dimension} {r[dimension]} px; got {getattr(video, dimension)} px")
    if "fps" in r and abs(r["fps"]-video.fps)>r["fps_tolerance"]+1e-9:
        causes.append(f"expected {r['fps']} fps ±{r['fps_tolerance']}; got {video.fps:.3f} fps")
    return causes


def analyze(path:Path, config:dict[str,Any], out:Path, sequence_fps:float|None=None) -> Report:
    from .animation import source as open_source
    config=validate(config)
    src=open_source(path,sequence_fps)
    video=probe(path,sequence_fps,source=src)
    out.mkdir(parents=True,exist_ok=False)
    fps=config["sample_fps"]
    w=config["analysis_width"]
    h=min(1536,max(64,round(video.height/video.width*w)))
    tests=[]
    initial=[]
    loops=[]
    for n,r in enumerate(config["rules"],start=1):
        if r["type"]=="format":
            d=formats(r,video)
            initial.append(Finding(r["id"],"format","fail" if d else "pass","; ".join(d) if d else "Delivery format matches."))
        elif r["type"]=="cadence":
            initial.extend(cadence(r,src,video))
        elif r["type"]=="loop":
            loops.append((n,r))
        elif r["type"]=="flash":
            from .visual_pulse import FlashRule
            tests.append(FlashRule(r,n,out,video,w,h,fps))
        else:
            tests.append(SampleRule(r,n,out,video,w,h,fps))
    if loops:
        if video.duration>1800: raise InputError("loop analysis is limited to 30 minutes")
        from .animation import decoded
        seq=decoded(src,w,h) if src is not None else ((1/fps,p) for p in stream_frames(path,w,h,fps,video.duration))
        first=last=None; steps=[]; elapsed=0.; last_at=0.
        for duration,p in seq:
            if first is None:first=p
            if last is not None:steps.append(_loop_delta(last,p))
            last=p;last_at=elapsed;elapsed+=duration
        for n,r in loops:
            if len(steps)<2:
                initial.append(Finding(r["id"],"loop","inconclusive","Loop needs at least three decoded frames."))
                continue
            seam=_loop_delta(last,first)
            normal=float(np.percentile(steps,95))
            allowed=min(r["max_seam_delta"],r["max_ratio"]*max(normal,r["min_step_delta"]))
            failed=seam>allowed+1e-9
            images=[proof(last,(0,0,w,h),f"rule-{n:02}-01-start.png",out),proof(first,(0,0,w,h),f"rule-{n:02}-01-end.png",out)] if failed else []
            initial.append(Finding(r["id"],"loop","fail" if failed else "pass",
                    f"Last-to-first pixel delta {seam:.4f}; interior P95 {normal:.4f}.",
                    round(last_at,3),round(video.duration,3),round(seam,6),f"<= {allowed:.4f}",images))
    if tests:
        end=min(video.duration,max(r.end for r in tests)+1/fps)
        if end>1800:
            raise InputError("The requested analysis range is limited to 30 minutes")
        for i,p in enumerate(stream_frames(path,w,h,fps,end,source=src)):
            for r in tests:
                r.feed(p,i/fps)
    sample_findings=[]
    for rule in tests:
        fs=rule.finish()
        for f in fs:
            f.region=rule.r.get("region", [0,0,1,1])
        sample_findings.extend(fs)
    for finding in initial + sample_findings:
        finding.severity = {"fail": "error", "inconclusive": "warning", "pass": None}[finding.status]
    return Report(path.name,video,fps,initial+sample_findings)


def _loop_delta(a,b):
    return float(np.abs(b.astype(np.int16)-a.astype(np.int16)).mean()/255.)


def cadence(r,src,video):
    if src is None or ("infinite_loop" in r and src.timing!="gif"):
        return [Finding(r["id"],"cadence","inconclusive","Encoded delay/loop checks require GIF or numbered PNG; loop repeats require GIF.")]
    out=[]
    if "min_frames" in r and len(src.intervals)<r["min_frames"]:
        out.append(Finding(r["id"],"cadence","fail",f"Only {len(src.intervals)} stored frames; required {r['min_frames']}."))
    if "infinite_loop" in r and (src.loop==0)!=r["infinite_loop"]:
        out.append(Finding(r["id"],"cadence","fail",f"GIF loop setting is {src.loop!r}; expected infinite={r['infinite_loop']}."))
    if "max_hold_s" in r:
        t=0.; over=0
        for delay in src.intervals:
            if delay>r["max_hold_s"]+1e-9:
                over+=1
                if len(out)<64:out.append(Finding(r["id"],"cadence","fail",f"Stored frame is held for {delay:.3f}s.",
                         round(t,3),round(t+delay,3),round(delay,6),f"<= {r['max_hold_s']}s"))
            t+=delay
        if over>64:out.append(Finding(r["id"],"cadence","fail",f"Total overlong holds: {over}; only first results shown."))
    return out or [Finding(r["id"],"cadence","pass","Encoded frame cadence and loop settings match.")]
