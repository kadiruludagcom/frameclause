"""Apply explicit, bounded Blender surface detail without modifying the source."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from shutil import which
from subprocess import DEVNULL, PIPE, TimeoutExpired, run
from tempfile import TemporaryDirectory

from .core import InputError
from .motion_repair import number


def read_plan(path: Path) -> list[dict]:
    if path.stat().st_size > 64 * 1024:
        raise InputError("Surface detail plan exceeds 64 KiB.")
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError, RecursionError):
        raise InputError("Invalid surface plan JSON.") from None
    if (not isinstance(plan, dict) or set(plan) != {"version", "targets"}
            or type(plan["version"]) is not int or plan["version"] != 1):
        raise InputError("Expected surface plan version 1 and targets.")
    rows = plan["targets"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 24:
        raise InputError("Supply 1–24 explicit surface slots.")
    seen, result = set(), []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {
            "object", "slot", "expected_material", "scale", "strength", "distance", "color_variation"
        }:
            raise InputError("Expected object, slot, expected_material, scale, strength, distance, color_variation.")
        for key in ("object", "expected_material"):
            name = row[key]
            if not isinstance(name, str) or not 1 <= len(name) <= 128 or not name.isprintable():
                raise InputError(f"Invalid {key} name.")
        slot = row["slot"]
        if type(slot) is not int or not 0 <= slot <= 255:
            raise InputError("Slot indices must be integers from 0 to 255.")
        target = row["object"], slot
        if target in seen:
            raise InputError("Surface slot is listed more than once.")
        seen.add(target)
        result.append({**row, "scale":number(row["scale"], 2., 100.),
                       "strength":number(row["strength"], .01, .6),
                       "distance":number(row["distance"], .0001, .025),
                       "color_variation":number(row["color_variation"], 0., .2)})
    return result


def digest(path: Path) -> str:
    h = sha256()
    with path.open("rb") as data:
        for chunk in iter(lambda: data.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def surface_detail(scene: Path, plan: Path, out: Path, dry: bool = False) -> dict:
    scene, out = scene.resolve(strict=True), out.absolute()
    if not scene.is_file() or scene.suffix.lower() != ".blend":
        raise InputError("Supply a trusted local .blend file.")
    rows = read_plan(plan)
    blender = which("blender")
    if not blender:
        raise InputError("Blender is required for surface-detail.")
    if out.exists() or out.is_symlink():
        raise InputError("Choose a new output directory.")
    before = digest(scene)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".surface-", dir=out.parent) as temporary:
        tmp = Path(temporary)
        (tmp/"targets.json").write_text(json.dumps(rows), encoding="utf-8")
        command = [blender, "--background", "--factory-startup", "--disable-autoexec", str(scene),
                   "--threads", "4", "--python-exit-code", "3", "--python",
                   str(Path(__file__).with_name("blender_surface.py")), "--", str(tmp), str(int(dry))]
        try:
            child = run(command, stdin=DEVNULL, stdout=PIPE, stderr=PIPE, timeout=120)
        except TimeoutExpired:
            raise InputError("Blender timed out; no surface candidate was delivered.") from None
        if (tmp/"blocked.txt").exists():
            raise InputError((tmp/"blocked.txt").read_text(encoding="utf-8"))
        if child.returncode or not (tmp/"verified.json").is_file():
            raise InputError("Blender did not produce verified surface evidence.")
        if digest(scene) != before:
            raise InputError("Source changed during the run. Candidate withheld.")
        payload = {"schema":1, "decision":"planned" if dry else "applied", "exit_code":0,
                   "source_sha256":before, "source_unchanged":True,
                   "targets":json.loads((tmp/"verified.json").read_text(encoding="utf-8")),
                   "scene":None if dry else "surface.blend"}
        out.mkdir(exist_ok=False)
        if not dry:
            (tmp/"surface.blend").replace(out/"surface.blend")
        (out/"surface-result.json").write_text(json.dumps(payload, indent=2)+"\n", encoding="utf-8")
        return payload
