"""Check authored hand/foot contacts against point or oriented surface targets."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .anatomy import MAX_BYTES, _intervals, _name, _open_regular
from .core import InputError, allow, numeric


def read_contact(path: Path):
    try:
        with open(Path(path), "r", encoding="utf-8", opener=_open_regular) as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw.encode("utf-8")) > MAX_BYTES:
            raise InputError("contact trace exceeds 16 MiB")
        return json.loads(raw)
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise InputError(f"cannot read contact trace: {exc}") from exc
    except InputError as exc:
        raise InputError("contact trace must be a local regular file within 16 MiB") from exc


def _read_trace(doc):
    if not isinstance(doc, dict) or type(doc.get("version")) is not int or doc["version"] != 1:
        raise InputError("contact trace requires version: 1")
    allow({"version", "units", "up_axis", "samples", "rules"}, doc, "contact trace")
    if doc.get("units") != "m" or doc.get("up_axis") not in ("y", "z"):
        raise InputError("contact trace requires meters and Y-up or Z-up")
    samples, rules = doc.get("samples"), doc.get("rules")
    if not isinstance(samples,list) or not 2 <= len(samples) <= 10000:
        raise InputError("contact trace requires 2–10,000 timed samples")
    if not isinstance(rules,list) or not 1 <= len(rules) <= 32:
        raise InputError("contact trace requires 1–32 rules")
    ts, rows = [], []
    for entry in samples:
        if not isinstance(entry, dict):
            raise InputError("contact sample must be an object")
        allow({"time", "joints"}, entry, "contact sample")
        at = numeric(entry.get("time"), "sample time", 0, 3600)
        if ts and at-ts[-1] < .001-1e-8:
            raise InputError("contact sample timestamps must increase by at least 1 ms")
        points = entry.get("joints")
        if not isinstance(points, dict) or not 1 <= len(points) <= 128:
            raise InputError("contact sample requires 1–128 locators")
        for name, value in points.items():
            _name(name, "contact locator")
            if not isinstance(value,list) or len(value)!=3:
                raise InputError(f"{name}: coordinate must be [x,y,z]")
            for coord in value:
                numeric(coord,name,-100000,100000)
        ts.append(at)
        rows.append(points)
    return np.asarray(ts), rows, rules


def contact_check(doc):
    t, rows, rules = _read_trace(doc)
    findings, ids = [], set()
    for rule in rules:
        if not isinstance(rule,dict):
            raise InputError("contact rule must be an object")
        required = {"id","type","joint","target","start","end","max_gap_m","max_drift_m"}
        allow(required | {"max_gap_s","max_speed_mps","surface_axes","max_penetration_m"},rule,"contact rule")
        if not required <= rule.keys():
            raise InputError(f"missing contact rule fields: {', '.join(sorted(required-rule.keys()))}")
        rid = _name(rule["id"],"rule id")
        if rid in ids:
            raise InputError(f"{rid}: duplicate rule")
        ids.add(rid)
        if rule["type"] != "support_contact":
            raise InputError(f"{rid}: type must be support_contact")
        joint,target = (_name(rule[f],f) for f in ("joint","target"))
        axes = rule.get("surface_axes",[])
        if "surface_axes" in rule and (not isinstance(axes,list) or len(axes)!=2):
            raise InputError(f"{rid}: surface_axes must name two surface reference points")
        names = [joint,target,*(_name(x,"surface axis") for x in axes)]
        if len(set(names)) != len(names):
            raise InputError(f"{rid}: all named contact locators must be distinct")
        if "max_penetration_m" in rule and not axes:
            raise InputError(f"{rid}: max_penetration_m requires surface_axes")
        start,end = (numeric(rule[f],f,0,3600) for f in ("start","end"))
        if end <= start:
            raise InputError(f"{rid}: end must follow start")
        sample_gap = numeric(rule.get("max_gap_s",.125),"max_gap_s",.001,5)
        limit_gap = numeric(rule["max_gap_m"],"max_gap_m",0,1000)
        limit_drift = numeric(rule["max_drift_m"],"max_drift_m",0,1000)
        limit_speed = (numeric(rule["max_speed_mps"],"max_speed_mps",0,10000)
                       if "max_speed_mps" in rule else None)
        limit_depth = numeric(rule.get("max_penetration_m",.015),"max_penetration_m",0,1000)
        idx = np.flatnonzero((t >= start-1e-8) & (t <= end+1e-8))
        ts = t[idx]
        base = dict(rule=rid,kind="support_contact",joint=joint,target=target,
                    window_start=start,window_end=end,mode="surface" if axes else "point")
        needed = set(names)
        if (len(ts)<2 or max(ts[0]-start,end-ts[-1],float(np.diff(ts).max(initial=0)))>sample_gap+1e-8
                or any(not needed<=rows[i].keys() for i in idx)):
            findings.append(dict(base,status="inconclusive",severity="warning",intervals=[],interval_count=0,
                                 message="Missing contact locators or insufficient sample coverage."))
            continue
        coords = {name:np.asarray([rows[i][name] for i in idx]) for name in names}
        offset = coords[joint]-coords[target]
        if axes:
            A,B = (coords[name]-coords[target] for name in axes)
            nA = np.linalg.norm(A,axis=1)
            x = A / np.maximum(nA[:,None],1e-10)
            y = B-np.sum(B*x,axis=1)[:,None]*x
            ny = np.linalg.norm(y,axis=1)
            if np.any(nA<1e-8) or np.any(ny<np.maximum(1e-8,np.linalg.norm(B,axis=1)*1e-6)):
                findings.append(dict(base,status="inconclusive",severity="warning",intervals=[],interval_count=0,
                                     message="Surface frame is undefined: its axis locators coincide or are collinear."))
                continue
            y /= ny[:,None]
            z = np.cross(x,y)
            local = np.column_stack([np.sum(offset*v,axis=1) for v in (x,y,z)])
            metrics = [("separation_m",np.maximum(local[:,2],0),limit_gap),
                       ("penetration_m",np.maximum(-local[:,2],0),limit_depth)]
            tangent = local[:,:2]
        else:
            metrics = [("separation_m",np.linalg.norm(offset,axis=1),limit_gap)]
            local = tangent = offset
        metrics.append(("drift_m",np.linalg.norm(tangent-tangent[0],axis=1),limit_drift))
        if limit_speed is not None:
            metrics.append(("relative_speed_mps",np.r_[0.,np.linalg.norm(np.diff(local,axis=0),axis=1)/np.diff(ts)],limit_speed))
        violations = np.zeros(len(ts),dtype=bool)
        readings = {}
        for key, values, limit in metrics:
            failing = values>limit+1e-8
            violations |= failing
            intervals = _intervals(ts,failing)
            readings[key] = {"max":round(float(values.max()),8),"limit":limit,
                              "intervals":intervals[:64],"interval_count":len(intervals)}
        intervals = _intervals(ts,violations)
        findings.append(dict(base,status="fail" if intervals else "pass",severity="error" if intervals else None,
                             intervals=intervals[:64],interval_count=len(intervals),metrics=readings,
                             message=("Declared contact slipped, separated, or penetrated beyond its limits."
                                      if intervals else "Contact stayed within all authored limits.")))
    code = 1 if any(f["status"]=="fail" for f in findings) else 2 if any(f["status"]=="inconclusive" for f in findings) else 0
    return dict(schema=1,decision=("pass","fail","needs_review")[code],exit_code=code,findings=findings)

