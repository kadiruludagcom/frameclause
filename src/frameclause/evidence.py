"""Optional, bounded local clips for failed temporal rules."""
from __future__ import annotations

import subprocess
from pathlib import Path

from .core import VIDEO_DEMUXERS, Report, tool


def add_clips(video: Path, report: Report, out: Path) -> dict:
    outcome = {"written": 0, "skipped": 0}
    if report.video.timing!="video":
        outcome["skipped"]=sum(x.status=="fail" and x.start is not None for x in report.findings)
        return outcome
    for index, item in enumerate(report.findings, 1):
        if item.status != "fail" or item.start is None or item.end is None:
            continue
        if outcome["written"] >= 4:
            outcome["skipped"] += 1
            continue
        start = max(0, item.start - .2)
        length = min(4., report.video.duration-start, max(.5,item.end-start+.2))
        name = f"finding-{index:03}-evidence.mp4"
        path = out/name
        if path.exists() or path.is_symlink():
            outcome["skipped"] += 1
            continue
        try:
            args = [tool("ffmpeg"), "-nostdin", "-v", "error", "-xerror", "-n",
                    "-ss", f"{start:.3f}", "-protocol_whitelist", "file", "-format_whitelist", VIDEO_DEMUXERS, "-i", str(video.resolve()),
                    "-t", f"{length:.3f}", "-map", "0:V:0", "-an", "-sn", "-dn", "-map_metadata", "-1",
                    "-vf", "scale=480:480:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1",
                    "-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                    str(path.resolve())]
            subprocess.run(args, check=True, capture_output=True, timeout=30)
            item.evidence_clip = name
            outcome["written"] += 1
        except (OSError, subprocess.SubprocessError):
            path.unlink(missing_ok=True)
            outcome["skipped"] += 1
    return outcome
