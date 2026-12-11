"""Generate original, redistributable six-second demo fixtures. No external media."""
import argparse
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def generate(destination: Path, variant: str, seconds: int=6) -> None:
    W,H,fps=640,360,24
    rng=np.random.default_rng(34)
    bg=Image.new("RGB",(W,H),(40,52,66))
    d=ImageDraw.Draw(bg)
    for _ in range(185):
        x,y=(int(j) for j in rng.integers([0,0],[W,H]))
        a=int(rng.integers(2,13));b=int(rng.integers(2,16))
        d.rectangle((x,y,x+a,y+b),fill=tuple(int(c) for c in rng.integers([58,65,76],[109,119,131])))
    d.rectangle((0,289,W,360),fill=(59,66,79))
    d.line((0,323,W,323),fill=(134,141,153),width=2)
    f=subprocess.Popen(["ffmpeg","-hide_banner","-v","error","-y","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(fps),"-i","-","-an","-c:v","libx264","-pix_fmt","yuv420p","-preset","veryfast",str(destination)],stdin=subprocess.PIPE)
    try:
        assert f.stdin is not None
        for i in range(seconds*fps):
            t=i/fps
            canvas=bg.copy();d=ImageDraw.Draw(canvas)
            left=57+68*(.5-.5*np.cos(t*3.6)) if variant!="freeze" else 74
            right=275+205*(.5-.5*np.cos(t*2.2))
            for x,col,y in [(left,(246,168,98),185),(right,(131,169,218),220)]:
                d.rounded_rectangle((x,y,x+51,y+67),radius=9,fill=col)
                d.ellipse((x+12,y-21,x+39,y+6),fill=col)
            if variant=="drift":
                moved=Image.new("RGB",canvas.size)
                moved.paste(canvas,(int(25*t/seconds),0));canvas=moved
            f.stdin.write(canvas.tobytes())
        f.stdin.close()
        if f.wait(timeout=30):
            raise RuntimeError("ffmpeg could not write fixture")
    finally:
        if f.poll() is None:
            f.kill();f.wait()


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("destination",type=Path)
    p.add_argument("--variant",choices=["freeze","pass","drift"],default="freeze")
    a=p.parse_args()
    generate(a.destination,a.variant)
