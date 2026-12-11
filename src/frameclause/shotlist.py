"""Compile explicit, versioned shot intent into a deterministic contract."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .core import InputError, allow, numeric, validate

_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,30}\Z")


def _id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise InputError(f"{label} must be 1–31 ASCII letters, digits, underscores or hyphens")
    return value


def compile_shotlist(doc: Any) -> dict:
    if not isinstance(doc, dict) or type(doc.get("version")) is not int or doc["version"] != 1:
        raise InputError("shot list must contain version: 1")
    allow({"version", "sample_fps", "analysis_width", "delivery", "check_black", "check_loop", "cadence", "shots"}, doc, "shot list")
    rules = []
    if "delivery" in doc:
        delivery = doc["delivery"]
        if not isinstance(delivery, dict):
            raise InputError("delivery must be an object")
        allow({"aspect", "duration", "tolerance", "audio", "fps", "width", "height", "fps_tolerance"}, delivery, "delivery")
        rules.append({"id": "delivery", "type": "format", **delivery})
    if "check_black" in doc:
        black = doc["check_black"]
        if type(black) is not bool and not isinstance(black, dict):
            raise InputError("check_black must be a boolean or an options object")
        if black is not False:
            options = black if isinstance(black, dict) else {}
            allow({"start", "end", "min_duration", "black_level", "min_dark_fraction"}, options, "check_black")
            rules.append({"id": "black-screen", "type": "black", **options})
    if "check_loop" in doc:
        opts=doc["check_loop"]
        if type(opts) is not bool and not isinstance(opts,dict):raise InputError("check_loop must be a boolean or an options object")
        if opts is not False:
            opts=opts if isinstance(opts,dict) else {}
            allow({"max_seam_delta","max_ratio","min_step_delta"},opts,"check_loop")
            rules.append({"id":"loop-seam","type":"loop",**opts})
    if "cadence" in doc:
        opts=doc["cadence"]
        if not isinstance(opts,dict):raise InputError("cadence must be an object")
        allow({"max_hold_s","min_frames","infinite_loop"},opts,"cadence")
        rules.append({"id":"frame-cadence","type":"cadence",**opts})
    seen = set()
    shots = doc.get("shots", [])
    if not isinstance(shots, list) or len(shots) > 32:
        raise InputError("shots must be an array with at most 32 entries")
    for shot in shots:
        if not isinstance(shot, dict):
            raise InputError("each shot must be an object")
        allow({"id", "start", "end", "subjects"}, shot, "shot")
        name = _id(shot.get("id"), "shot ID")
        if name in seen:
            raise InputError(f"{name}: repeated shot ID")
        seen.add(name)
        start = numeric(shot.get("start"), f"{name}.start", 0, 14400)
        end = numeric(shot.get("end"), f"{name}.end", .01, 14400)
        if end <= start:
            raise InputError(f"{name}: end must follow start")
        subjects = shot.get("subjects")
        if not isinstance(subjects, list) or not 1 <= len(subjects) <= 32:
            raise InputError(f"{name}: subjects must contain 1–32 entries")
        for subject in subjects:
            if not isinstance(subject, dict):
                raise InputError(f"{name}: each subject must be an object")
            allow({"id", "expect", "region", "anchor", "threshold", "min_duration", "min_confidence"}, subject, name)
            subject_id = _id(subject.get("id"), f"{name} subject ID")
            expect = subject.get("expect")
            if expect not in ("move", "hold"):
                raise InputError(f"{name}/{subject_id}: expect must be move or hold")
            rule = {k:v for k,v in subject.items() if k not in {"id", "expect"}}
            rules.append({**rule, "id": f"{name}/{subject_id}", "type": "motion",
                          "expect": expect, "start": start, "end": end})
    return validate({"version": 1, "rules": rules,
                     **{k:doc[k] for k in ("sample_fps", "analysis_width") if k in doc}})


def read_shotlist(path: Path) -> dict:
    try:
        if path.stat().st_size > 262144:
            raise InputError("shot list is larger than 256 KiB")
        return compile_shotlist(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeError, ValueError) as exc:
        raise InputError(f"cannot read shot list: {exc}") from exc
