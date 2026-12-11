"""A deterministic first run that needs no user media or account."""
from pathlib import Path
import subprocess

from .agent import save_json
from .core import InputError, tool
from .doctor import doctor
from .media_repair import repair_media
from .visual_review import visual_review


def quickstart(out:Path):
    tools=doctor()
    if not tools["media_repair_ready"] or tools["exit_code"]:
        raise InputError("This demo needs FFmpeg, FFprobe, libx264 and AAC. Run frameclause doctor.")
    out.mkdir(parents=True,exist_ok=False)
    demo=out/"synthetic-draft.mp4"
    args=[tool("ffmpeg"),"-v","error","-nostdin","-n","-f","lavfi","-i","testsrc2=s=384x216:r=24:d=2",
          "-f","lavfi","-i","aevalsrc=0.80*sin(2*PI*440*t):s=48000:d=2","-c:v","libx264",
          "-pix_fmt","yuv420p","-c:a","aac","-threads","2",str(demo.resolve())]
    try:
        subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,check=True,timeout=45)
    except (OSError,subprocess.SubprocessError) as exc:
        raise InputError("Could not generate the local synthetic demo; run frameclause doctor.") from exc
    result=repair_media(demo,out/"delivery",canvas="portrait",peak=-8.)
    if result["exit_code"]:
        summary={"schema":1,"decision":"needs_review","exit_code":2,"repair":"delivery/repair-result.json"}
    else:
        visual_review(out/"delivery"/"repaired.mp4",out/"look")
        summary={"schema":1,"decision":"demo_complete","exit_code":0,"video":"delivery/repaired.mp4",
                 "repair":"delivery/repair-result.json","editorial_report":"look/visual-review.html"}
    save_json(out/"quickstart-result.json",summary)
    return summary
