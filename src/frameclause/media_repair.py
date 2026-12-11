"""Bounded, renderer-independent delivery repairs for an already rendered clip."""
from __future__ import annotations
from dataclasses import asdict
import json
from pathlib import Path
import subprocess

from .agent import file_hash, save_json
from .core import InputError, VIDEO_DEMUXERS, numeric, probe, tool
from .sound import evaluate_sound

MAX_DURATION = 300
CANVASES = {"portrait": (1080, 1920), "landscape": (1920, 1080), "square": (1080, 1080)}


def stream_types(path):
    args=[tool("ffprobe"),"-v","error","-protocol_whitelist","file","-format_whitelist",VIDEO_DEMUXERS,
          "-show_streams","-of","json",str(path.resolve())]
    try:
        d=json.loads(subprocess.run(args,capture_output=True,check=True,timeout=30).stdout)
        return d["streams"]
    except (subprocess.SubprocessError, OSError, ValueError, KeyError) as exc:
        raise InputError("Could not read the video stream layout.") from exc


def repair_media(src:Path,out:Path,*,canvas=None,peak=None,dry_run=False):
    """Apply a no-crop canvas and/or reduce peaks, keeping the original file."""
    if canvas not in CANVASES and canvas is not None:
        raise InputError("Choose portrait, landscape or square.")
    if canvas is None and peak is None:
        raise InputError("Choose a canvas, a peak ceiling, or both.")
    if peak is not None:
        peak=numeric(peak,"peak ceiling",-24,-.5)
    if not src.is_file() or src.is_symlink():
        raise InputError("Choose a regular local video file.")
    source=probe(src)
    if source.timing!="video" or not .25<=source.duration<=MAX_DURATION or not 1<=source.fps<=120:
        raise InputError("Media repair accepts ordinary video from 0.25 to 300 seconds.")
    streams=stream_types(src)
    video=[s for s in streams if s.get("codec_type")=="video"]
    audio=[s for s in streams if s.get("codec_type")=="audio"]
    if len(video)!=1 or len(audio)>1 or any(s.get("codec_type") not in {"video","audio"} for s in streams):
        raise InputError("This repair requires one video and at most one audio stream, without subtitles or attachments.")
    if video[0].get("disposition",{}).get("attached_pic") or video[0].get("sample_aspect_ratio") not in (None,"N/A","0:1","1:1"):
        raise InputError("Cover art and non-square pixels need manual review before repair.")
    if canvas and (video[0].get("pix_fmt") or "").startswith(("yuva","rgba","gbrap","argb","bgra","abgr")):
        raise InputError("An alpha-channel source needs manual review before padding.")
    if video[0].get("color_transfer") in {"smpte2084","arib-std-b67"}:
        raise InputError("HDR requires a managed conversion; this command does not tone-map it.")
    if peak is not None and not audio:
        raise InputError("The clip has no audio to adjust.")
    initial=evaluate_sound(src,{"required":True,"max_peak_dbfs":peak},max_media_duration=MAX_DURATION+.1) if peak is not None else None
    if initial and initial["exit_code"]==2:
        raise InputError("The source audio does not cover the video; review sync before applying a peak correction.")
    initial_peak=initial["metrics"]["sample_peak_dbfs"] if initial else None
    gain=min(0.,peak-initial_peak-1.25) if initial and initial_peak>peak else 0.
    w,h=CANVASES.get(canvas,(source.width,source.height))
    applied=bool((w,h)!=(source.width,source.height) or gain)
    if (w%2 or h%2) and not canvas:
        raise InputError("Odd source dimensions need an explicit target canvas.")
    info={"schema":1,"original_sha256":file_hash(src),"original":asdict(source),"target_canvas":[w,h],
          "input_sample_peak_dbfs":initial_peak,"peak_ceiling_dbfs":peak,"gain_db":round(gain,5),
          "delivery":None,"encoded_sample_peak_dbfs":None,"original_unchanged":True}
    out.mkdir(parents=True,exist_ok=False)
    def finish(decision,code,**extra):
        result={**info,"decision":decision,"exit_code":code,**extra}
        save_json(out/"repair-result.json",result)
        return result
    if not applied:
        return finish("no_changes_needed",0)
    if dry_run:
        return finish("planned",0)
    target=out/"repaired.mp4"
    staged=out/"candidate.mp4"
    cmd=[tool("ffmpeg"),"-v","error","-nostdin","-n","-xerror","-protocol_whitelist","file",
         "-format_whitelist",VIDEO_DEMUXERS,"-i",str(src.resolve()),"-map","0:V:0","-map","0:a:0?",
         "-map_metadata","-1","-map_chapters","-1","-threads","4","-filter_threads","2"]
    if (w,h)!=(source.width,source.height):
        cmd+=["-vf",f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                     f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1",
              "-c:v","libx264","-pix_fmt","yuv420p","-crf","18"]
    else:
        cmd+=["-c:v","copy"]
    if audio:
        if gain:
            cmd+=["-af",f"volume={gain:.6f}dB","-c:a","aac","-b:a","192k"]
        elif audio[0].get("codec_name")=="aac":
            cmd+=["-c:a","copy"]
        else:
            cmd+=["-c:a","aac","-b:a","192k"]
    try:
        subprocess.run(cmd+["-movflags","+faststart",str(staged.resolve())],stdin=subprocess.DEVNULL,
                       capture_output=True,check=True,timeout=600)
        result=probe(staged)
        if (result.width,result.height)!=(w,h) or abs(result.duration-source.duration)>.15 or result.audio!=source.audio:
            raise InputError("Encoded canvas, duration or audio did not match. Candidate withheld.")
        post=evaluate_sound(staged,{"required":True,"max_peak_dbfs":peak},max_media_duration=MAX_DURATION+.2) if peak is not None else None
        if post and post["exit_code"]:
            raise InputError("Encoded sample peak or coverage did not pass. Candidate withheld.")
        if file_hash(src)!=info["original_sha256"]:
            raise InputError("The source changed while processing. Candidate withheld.")
        staged.rename(target)
        return finish("repaired",0,delivery=target.name,encoded_sample_peak_dbfs=(
            post["metrics"]["sample_peak_dbfs"] if post else None))
    except (InputError, OSError, subprocess.SubprocessError) as exc:
        staged.unlink(missing_ok=True)
        return finish("needs_review",2,error=str(exc) if isinstance(exc,InputError) else
                      "FFmpeg could not encode this source. Check your FFmpeg build and input codecs.")
