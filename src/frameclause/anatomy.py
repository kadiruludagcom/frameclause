"""Opt-in authored anatomy checks for renderer-provided joint traces."""
from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import numpy as np

from .core import InputError, allow, numeric

MAX_BYTES = 16 * 1024**2
RULE_FIELDS = {
    "bilateral_symmetry": {"left", "right", "rest_ratio", "max_deviation_ratio"},
    "segment_proportion": {"joints", "rest_ratio", "max_deviation_ratio"},
    "signed_bend": {"joints", "normal", "min_deg", "max_deg"},
}


def read_anatomy(path: Path):
    """Read one bounded local JSON file, never a pipe or remote URL."""
    try:
        with open(Path(path), "r", encoding="utf-8", opener=_open_regular) as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw.encode("utf-8")) > MAX_BYTES:
            raise InputError("anatomy trace exceeds 16 MiB")
        return json.loads(raw)
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise InputError(f"cannot read anatomy trace: {exc}") from exc


def _open_regular(path, flags):
    fd = os.open(path, flags | getattr(os, "O_NONBLOCK", 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_BYTES:
            raise InputError("anatomy trace must be a regular file within 16 MiB")
        return fd
    except BaseException:
        os.close(fd)
        raise


def _name(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 80:
        raise InputError(f"{label} requires a name (1–80 characters)")
    return value


def _names(rule, key, count):
    value = rule[key]
    if not isinstance(value, list) or len(value) != count:
        raise InputError(f"{key} requires {count} joint names")
    names = tuple(_name(name, key) for name in value)
    if len(set(names)) != count:
        raise InputError(f"{key} requires distinct joints")
    return names


def _prepare(doc):
    if not isinstance(doc, dict) or type(doc.get("version")) is not int or doc["version"] != 1:
        raise InputError("anatomy trace must contain version: 1")
    allow({"version", "units", "up_axis", "samples", "rules"}, doc, "anatomy trace")
    if doc.get("units") != "m" or doc.get("up_axis") not in ("y", "z"):
        raise InputError("anatomy trace requires meters and Y-up or Z-up")
    samples, rules = doc.get("samples"), doc.get("rules")
    if not isinstance(samples, list) or not 2 <= len(samples) <= 10000:
        raise InputError("anatomy trace requires 2–10,000 timed samples")
    if not isinstance(rules, list) or not 1 <= len(rules) <= 32:
        raise InputError("anatomy trace requires 1–32 rules")
    times, rows = [], []
    for sample in samples:
        if not isinstance(sample, dict):
            raise InputError("anatomy sample must be an object")
        allow({"time", "joints"}, sample, "anatomy sample")
        at = numeric(sample.get("time"), "sample time", 0, 3600)
        if times and at - times[-1] < .001 - 1e-8:
            raise InputError("anatomy samples must increase by at least 1 ms")
        joints = sample.get("joints")
        if not isinstance(joints, dict) or not 1 <= len(joints) <= 128:
            raise InputError("anatomy sample needs 1–128 joints")
        for name, xyz in joints.items():
            _name(name, "joint")
            if not isinstance(xyz, list) or len(xyz) != 3:
                raise InputError(f"{name}: coordinate must be [x,y,z]")
            for coord in xyz:
                numeric(coord, name, -100000, 100000)
        times.append(at)
        rows.append(joints)
    return np.asarray(times), rows, rules


def _intervals(times, mask):
    groups = []
    begin = end = None
    for at, active in zip(times, mask):
        if active:
            if begin is None:
                begin = float(at)
            end = float(at)
        elif begin is not None:
            groups.append({"start": round(begin, 6), "end": round(end, 6)})
            begin = end = None
    if begin is not None:
        groups.append({"start": round(begin, 6), "end": round(end, 6)})
    return groups


def anatomy_check(doc):
    times, rows, rules = _prepare(doc)
    findings, ids = [], set()
    for rule in rules:
        if not isinstance(rule, dict):
            raise InputError("anatomy rule must be an object")
        rid = _name(rule.get("id"), "rule id")
        kind = rule.get("type")
        if not isinstance(kind, str) or kind not in RULE_FIELDS:
            raise InputError(f"{rid}: unsupported anatomy rule")
        required = RULE_FIELDS[kind]
        allow({"id", "type", "start", "end", "max_gap_s"} | required, rule, rid)
        if not required <= rule.keys():
            raise InputError(f"{rid}: missing {', '.join(sorted(required - rule.keys()))}")
        if rid in ids:
            raise InputError(f"{rid}: duplicate rule")
        ids.add(rid)
        lo = numeric(rule.get("start", float(times[0])), "start", 0, 3600)
        hi = numeric(rule.get("end", float(times[-1])), "end", 0, 3600)
        gap = numeric(rule.get("max_gap_s", .125), "max_gap_s", .001, 5)
        if hi <= lo:
            raise InputError(f"{rid}: end must follow start")
        if kind == "bilateral_symmetry":
            left, right = _names(rule, "left", 2), _names(rule, "right", 2)
            if set(left) == set(right):
                raise InputError(f"{rid}: bilateral segments must differ")
        else:
            chain = _names(rule, "joints", 3)
            left, right = chain[:2], chain[1:]
        if kind == "signed_bend":
            normal = _names(rule, "normal", 2)
            low = numeric(rule["min_deg"], "min_deg", -180, 180)
            high = numeric(rule["max_deg"], "max_deg", -180, 180)
            if low > high:
                raise InputError(f"{rid}: min_deg must not exceed max_deg")
        else:
            normal = ()
            rest = numeric(rule["rest_ratio"], "rest_ratio", .0001, 1000)
            deviation = numeric(rule["max_deviation_ratio"], "max_deviation_ratio", 0, 2)
        candidates = np.flatnonzero((times >= lo - 1e-8) & (times <= hi + 1e-8))
        ts = times[candidates]
        needed = set(left + right + normal)
        rec = dict(rule=rid, kind=kind, window_start=lo, window_end=hi)
        if (len(ts) < 2 or max(ts[0] - lo, hi - ts[-1], float(np.diff(ts).max(initial=0))) > gap + 1e-8
                or any(not needed <= rows[i].keys() for i in candidates)):
            findings.append(dict(rec, status="inconclusive", severity="warning", intervals=[], interval_count=0,
                                 message="Missing required joints or insufficient sample coverage."))
            continue
        points = {name: np.asarray([rows[i][name] for i in candidates]) for name in needed}
        a = points[left[1]] - points[left[0]]
        b = points[right[1]] - points[right[0]]
        na, nb = np.linalg.norm(a, axis=1), np.linalg.norm(b, axis=1)
        eps = 1e-8
        undefined = (na < eps) | (nb < eps)
        if kind == "signed_bend":
            n = points[normal[1]] - points[normal[0]]
            length = np.linalg.norm(n, axis=1)
            n = n / np.maximum(length[:, None], eps)
            A = a - np.sum(a * n, axis=1)[:, None] * n
            B = b - np.sum(b * n, axis=1)[:, None] * n
            undefined |= (length < eps) | (np.linalg.norm(A, axis=1) < na * 1e-6) | (np.linalg.norm(B, axis=1) < nb * 1e-6)
            angles = np.degrees(np.arctan2(np.sum(np.cross(A, B) * n, axis=1), np.sum(A * B, axis=1)))
            values = angles
            # At a folded 180-degree pose the sign is mathematically ambiguous.
            # Neither endpoint may silently certify one side of a signed bound.
            folded = np.abs(np.abs(angles) - 180) < 1e-7
            if (low <= -180.) != (high >= 180.):
                undefined |= folded
            fail = (angles < low - 1e-8) | (angles > high + 1e-8)
            metrics = {"signed_degrees": {"min_limit": low, "max_limit": high}}
            metric = "signed_degrees"
            message = "Joint bend is outside the declared signed angular range."
        else:
            ratios = na / np.maximum(nb, eps)
            values = np.abs(ratios / rest - 1)
            fail = values > deviation + 1e-9
            metrics = {"relative_ratio_error": {"limit": deviation, "rest_ratio": rest}}
            metric = "relative_ratio_error"
            message = "Segment-length ratio differs from the authored rest ratio."
        valid = values[~undefined]
        if len(valid):
            metrics[metric].update(min=round(float(valid.min()), 8), max=round(float(valid.max()), 8))
        broken = _intervals(ts, fail & ~undefined)
        unknown = _intervals(ts, undefined)
        status = "fail" if broken else "inconclusive" if unknown else "pass"
        findings.append(dict(
            rec, status=status, severity={"pass": None, "fail": "error", "inconclusive": "warning"}[status],
            message=message if broken else "Joint geometry is degenerate or the bend sign is ambiguous." if unknown else "Within authored limits.",
            intervals=broken[:64], interval_count=len(broken), metrics=metrics,
            inconclusive_intervals=unknown[:64], inconclusive_interval_count=len(unknown),
        ))
    code = 1 if any(f["status"] == "fail" for f in findings) else 2 if any(f["status"] == "inconclusive" for f in findings) else 0
    return dict(schema=1, decision=("pass", "fail", "needs_review")[code], exit_code=code, findings=findings)

