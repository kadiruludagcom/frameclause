"""Native GIF timing and numbered PNG capture inputs."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import math
import re
import warnings
import numpy as np
from PIL import Image

MAX_FRAMES = 10000
MAX_PIXELS = 24_000_000
MAX_DECODE_PIXELS = 1_500_000_000
NUMBERED = re.compile(r"(.*?)(\d{1,9})\.png$", re.IGNORECASE)


@dataclass
class Source:
    size: tuple[int,int]
    intervals: list[float]
    files: list[Path]
    timing: str
    loop: int | None = None

    @property
    def duration(self):
        return math.fsum(self.intervals)


def _dimensions(image):
    if image.width*image.height>MAX_PIXELS:
        raise ValueError("animation frame exceeds the pixel limit")
    return image.size


def source(path:Path, fps:float|None=None) -> Source|None:
    from .core import InputError,numeric
    if not path.is_dir() and path.suffix.lower() != ".gif":
        if fps is not None: raise InputError("--sequence-fps applies only to a numbered PNG directory")
        return None
    try:
        if path.is_dir():
            fps=numeric(fps,"sequence_fps (required for PNG directories)",1,120)
            entries=[]
            for p in path.iterdir():
                if p.suffix.lower()!=".png": continue
                m=NUMBERED.fullmatch(p.name)
                if m is None or p.is_symlink() or not p.is_file():
                    raise ValueError("use regular numbered PNG files only; symlinks are not accepted")
                entries.append((m[1],int(m[2]),p))
                if len(entries)>MAX_FRAMES: raise ValueError("animation has too many frames")
            if not entries: raise ValueError("no numbered PNG frames")
            entries.sort()
            start=entries[0][1]
            paths=[]
            for k,(prefix,n,p) in enumerate(entries):
                if prefix!=entries[0][0] or n!=start+k:
                    raise ValueError(f"mixed, duplicate or missing PNG frame at index {start+k}")
                paths.append(p)
            with warnings.catch_warnings():
                warnings.simplefilter("error",Image.DecompressionBombWarning)
                with Image.open(paths[0],formats=("PNG",)) as im: size=_dimensions(im)
                _bound(size,len(paths))
                for p in paths[1:]:
                    with Image.open(p,formats=("PNG",)) as im:
                        if im.size!=size: raise ValueError(f"frame dimensions changed at {p.name}")
            return Source(size,[1/fps]*len(paths),paths,"numbered_png")
        if fps is not None: raise ValueError("GIF timing is embedded; do not override it with sequence FPS")
        with warnings.catch_warnings():
            warnings.simplefilter("error",Image.DecompressionBombWarning)
            with Image.open(path,formats=("GIF",)) as im:
                size=_dimensions(im); loop=im.info.get("loop"); intervals=[]
                i=0
                while True:
                    try: im.seek(i)
                    except EOFError: break
                    if i>=MAX_FRAMES: raise ValueError("animation has too many frames")
                    _bound(size,i+1)
                    duration=im.info.get("duration",0)
                    if duration<10: raise ValueError("GIF has a missing/zero delay; playback varies by viewer")
                    intervals.append(duration/1000.)
                    i+=1
        return Source(size,intervals,[path],"gif",loop)
    except (OSError,ValueError,Image.DecompressionBombError,Image.DecompressionBombWarning) as exc:
        raise InputError(f"animation input: {exc}") from exc


def _bound(size,n):
    if size[0]*size[1]*n>MAX_DECODE_PIXELS:
        raise ValueError("animation exceeds the native decode budget; split it or use a compressed video")


def _pixels(im,width,height,color=False):
    # Fixed neutral backdrop for transparency: visible appearance, not hidden RGB.
    rgba=im.convert("RGBA").resize((width,height),Image.Resampling.BOX)
    bg=Image.new("RGBA",rgba.size,(24,24,24,255))
    return np.asarray(Image.alpha_composite(bg,rgba).convert("RGB" if color else "L")).copy()


def decoded(s:Source,width:int,height:int,*,color:bool=False):
    from .core import InputError
    try:
        if s.timing=="gif":
            with Image.open(s.files[0],formats=("GIF",)) as im:
                for i,delay in enumerate(s.intervals):
                    im.seek(i)
                    yield delay,_pixels(im,width,height,color)
        else:
            for p,delay in zip(s.files,s.intervals):
                with Image.open(p,formats=("PNG",)) as im:
                    if im.size!=s.size: raise InputError("sequence dimensions changed while reading it")
                    yield delay,_pixels(im,width,height,color)
    except (OSError, ValueError, EOFError) as exc:
        raise InputError(f"animation decoding failed: {exc}") from exc


def sampled(s:Source,width:int,height:int,fps:int,end:float,*,color:bool=False):
    """Sample presentation intervals by timestamp; don't assume each GIF frame has the same delay."""
    i=0; boundary=0.
    for delay,img in decoded(s,width,height,color=color):
        boundary+=delay
        while i/fps<boundary-1e-8 and i/fps<end-1e-8:
            yield img
            i+=1
        if i/fps>=end-1e-8:return
