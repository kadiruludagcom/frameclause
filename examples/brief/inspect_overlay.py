"""Collect *positive* OCR observations from explicit timestamps and an image area."""
import argparse
import json
import re
import subprocess
from pathlib import Path

from frameclause.agent import file_hash
from frameclause.brief import prompt_hash
from frameclause.core import probe


def collect(media,brief,out,times,crop):
    assert len(times)<=12
    width,height,left,top=crop
    meta=probe(media)
    if min(width,height)<16 or min(left,top)<0 or width+left>meta.width or height+top>meta.height:
        raise ValueError("crop outside frame dimensions")
    out.mkdir(parents=True,exist_ok=False)
    observations=[]
    for i,t in enumerate(times):
        if not 0<=t<meta.duration:raise ValueError("requested time outside the video")
        frame=out/f"ocr-{i:02}.png"
        subprocess.run(["ffmpeg","-v","error","-nostdin","-ss",str(t),"-i",str(media),"-frames:v","1",
                        "-vf",f"crop={width}:{height}:{left}:{top}",str(frame)],check=True,timeout=20)
        result=subprocess.run(["tesseract",str(frame),"stdout","--psm","7","tsv"],
                              capture_output=True,check=True,text=True,timeout=15).stdout.splitlines()[1:]
        tokens=[]
        for line in result:
            fields=line.split("\t")
            if len(fields)>11 and fields[0]=="5" and float(fields[10])>=70 and re.search(r"\w",fields[11]):
                tokens.append(fields[11])
        if not tokens:continue
        ref={"path":frame.name,"sha256":file_hash(frame)}
        observations.extend([
            {"id":f"ocr-text-{i}","fact":"overlay.text","source":"ocr","start":t,"value":" ".join(tokens),"evidence":ref},
            {"id":f"ocr-visible-{i}","fact":"overlay.visible","source":"ocr","start":t,"value":True,"evidence":ref}])
    (out/"trace.json").write_text(json.dumps({"version":1,"media_sha256":file_hash(media),
        "prompt_sha256":prompt_hash(json.loads(brief.read_text(encoding="utf-8"))["prompt"]),
        "observations":observations},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("media",type=Path);p.add_argument("brief",type=Path);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--at",type=float,nargs="+",required=True)
    p.add_argument("--crop",type=int,nargs=4,required=True,metavar=("W","H","X","Y"))
    a=p.parse_args();collect(a.media,a.brief,a.output,a.at,a.crop)
