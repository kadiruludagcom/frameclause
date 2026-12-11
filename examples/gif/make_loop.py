"""Create one clean loop and one loop with an end jump, long hold and finite repeat."""
from pathlib import Path
from PIL import Image, ImageDraw
import argparse
import math


def frame(phase):
    im=Image.new("RGB",(360,240),"#0d2527"); d=ImageDraw.Draw(im)
    for x in range(8,360,16): d.line((x,0,x,240),fill="#193739")
    for y in range(8,240,16): d.line((0,y,360,y),fill="#193739")
    d.ellipse((82,22,278,218),outline="#52766a",width=1)
    d.ellipse((117,57,243,183),outline="#315649",width=1)
    d.ellipse((161,101,199,139),fill="#507b64")
    a=phase*math.pi*2
    for i in range(13):
        t=a-i*.09;x=180+78*math.cos(t);y=120+78*math.sin(t);r=14-i*.8
        d.ellipse((x-r,y-r,x+r,y+r),fill=(244-9*i,181-6*i,104-2*i))
    d.ellipse((x-r,y-r,x+r,y+r),fill="#c5a068")
    return im


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    for faulty in (True,False):
        frames=[frame(i/36) for i in range(24 if faulty else 36)]
        lengths=[70]*len(frames)
        if faulty:lengths[9]=720
        frames[0].save(args.out/("broken.gif" if faulty else "smooth.gif"),
                       save_all=True,append_images=frames[1:],duration=lengths,loop=1 if faulty else 0,disposal=2)
