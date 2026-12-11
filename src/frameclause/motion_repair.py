"""Deterministic, bounded blocking repair in world coordinates (meters)."""
from __future__ import annotations

from copy import deepcopy
from itertools import combinations
from math import hypot
from pathlib import Path
import json
import re

from .core import InputError


def number(value, lo, hi):
    if type(value) not in (float, int) or not lo <= value <= hi:
        raise InputError(f"Expected a number in [{lo}, {hi}].")
    return float(value)


def read_motion(path: Path):
    if path.stat().st_size > 4 * 1024 * 1024:
        raise InputError("Motion plan exceeds 4 MiB.")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError, RecursionError):
        raise InputError("Invalid motion plan JSON.") from None


def normalize(data):
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise InputError("Expected motion plan version 1.")
    times = data.get("times")
    tracks = data.get("tracks")
    if not isinstance(times, list) or not 2 <= len(times) <= 600:
        raise InputError("Supply 2–600 common sample times.")
    if not isinstance(tracks, list) or not 1 <= len(tracks) <= 24:
        raise InputError("Supply 1–24 motion tracks.")
    times = [number(t, 0, 120) for t in times]
    if any(a >= b for a, b in zip(times, times[1:])):
        raise InputError("Time must be strictly increasing.")
    clean = {}
    for row in tracks:
        name = row.get("id") if isinstance(row, dict) else None
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name) or name in clean:
            raise InputError("Track IDs must be unique alphanumeric/underscore/hyphen names.")
        points = row.get("points")
        if not isinstance(points, list) or len(points) != len(times) or any(not isinstance(p, list) or len(p) != 3 for p in points):
            raise InputError("Each track needs one XYZ point per sample.")
        radius = number(row.get("radius"), .001, 50)
        half_height = number(row.get("half_height"), .001, 50)
        base = dict(id=name, radius=radius, half_height=half_height,
                    points=[[number(v, -1e4, 1e4) for v in p] for p in points])
        if "lane_x" in row:
            lane = row["lane_x"]
            if not isinstance(lane, list) or len(lane) != 2:
                raise InputError("lane_x needs [min, max] center coordinates.")
            low, high = [number(v, -1e4, 1e4) for v in lane]
            if low > high or any(not low <= p[0] <= high for p in base["points"]):
                raise InputError("The authored track must start inside lane_x.")
            base["lane_x"] = [low, high]
        clean[name] = base
    contacts = data.get("allowed_contacts", [])
    if not isinstance(contacts, list) or len(contacts) > 64:
        raise InputError("Expected at most 64 intentional contact pairs.")
    allowed = set()
    for pair in contacts:
        if (not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(x, str) or x not in clean for x in pair)
                or pair[0] == pair[1]):
            raise InputError("Intentional contacts must name two distinct tracks.")
        allowed.add(tuple(sorted(pair)))
    return dict(version=1, times=times, tracks=list(clean.values()), allowed_contacts=[list(p) for p in sorted(allowed)],
                clearance=number(data.get("clearance", .025), 0, .5),
                max_shift=number(data.get("max_shift", .5), 0, 1))


def overlap(a, b, times, clearance):
    """Continuous closest approach of linearly interpolated upright cylinders."""
    required, h = a["radius"] + b["radius"] + clearance, a["half_height"] + b["half_height"]
    before = None
    deepest = None
    for i, (p, q) in enumerate(zip(a["points"], b["points"])):
        now = tuple(x-y for x, y in zip(p, q))
        if before is not None:
            x, y, z = before
            dx, dy, dz = (v-u for v, u in zip(now, before))
            lo, hi = 0., 1.
            if dz:
                l, r = sorted(((-h-z)/dz, (h-z)/dz))
                lo, hi = max(lo, l), min(hi, r)
            elif abs(z) >= h:
                lo, hi = 1., 0.
            if lo < hi:
                den = dx*dx + dy*dy
                u = max(lo, min(hi, -(x*dx+y*dy)/den)) if den else lo
                distance = hypot(x+u*dx, y+u*dy)
                lack = required-distance
                if lack > 1e-7 and (deepest is None or lack > deepest["clearance_shortfall_m"]):
                    deepest = dict(pair=sorted((a["id"], b["id"])),
                                   time_s=times[i-1]+(times[i]-times[i-1])*u,
                                   clearance_shortfall_m=lack)
        before = now
    return deepest


def repair_motion(data):
    base = normalize(data)
    repaired = deepcopy(base)
    ts = base["times"]
    tracks = repaired["tracks"]
    ignored = {tuple(p) for p in base["allowed_contacts"]}
    protected = {name for pair in ignored for name in pair}
    clearance = base["clearance"]

    def hit(a, b):
        return None if tuple(sorted((a["id"], b["id"]))) in ignored else overlap(a, b, ts, clearance)

    def all_hits():
        return [result for a, b in combinations(tracks, 2) if (result := hit(a, b))]

    before = all_hits()
    changes = []
    for track in tracks:
        others = [o for o in tracks if o is not track]
        if "lane_x" not in track or track["id"] in protected:
            continue
        if not any(hit(track, o) for o in others):
            continue
        original = track["points"]
        low, high = track["lane_x"]
        limit = base["max_shift"]
        offsets = set((max(-limit, low-min(p[0] for p in original)), min(limit, high-max(p[0] for p in original))))
        for cm in range(2, int(limit*100)+1, 2):
            offsets.update((cm/100, -cm/100))
        for offset in sorted(offsets, key=lambda x: (abs(x), x)):
            if not offset or abs(offset) > limit:
                continue
            points = [[p[0]+offset, p[1], p[2]] for p in original]
            if not all(low <= p[0] <= high for p in points):
                continue
            track["points"] = points
            if not any(hit(track, o) for o in others):
                changes.append(dict(track=track["id"], shift_x_m=offset))
                break
            track["points"] = original
    after = all_hits()
    return repaired, dict(schema=1, decision="needs_review" if after else "pass",
                          exit_code=2 if after else 0, before=before, after=after, applied=changes,
                          coverage="Continuous upright-cylinder proxies; no skin, mesh or finger verification.")
