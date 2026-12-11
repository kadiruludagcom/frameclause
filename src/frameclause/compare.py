"""Compare the same acceptance contract across two exported versions."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .core import InputError, Report, analyze, validate

LABELS = {
    ("pass", "pass"): "unchanged_pass",
    ("fail", "fail"): "still_failing",
    ("fail", "pass"): "fixed",
    ("pass", "fail"): "regression",
}


def summarize(a: Report, b: Report) -> dict[str, Any]:
    rows = []
    rules = dict.fromkeys(f.rule for report in (a,b) for f in report.findings)
    for rule in rules:
        left=[x for x in a.findings if x.rule==rule]
        right=[x for x in b.findings if x.rule==rule]
        def status(items):
            vals={x.status for x in items}
            return "inconclusive" if not items or "inconclusive" in vals else "fail" if "fail" in vals else "pass"
        sa,sb=status(left),status(right)
        def intervals(items, side):
            return [{"start":x.start, "end":x.end, "region":x.region, "status":x.status,
                     "evidence":[f"{side}/{p}" for p in x.evidence],
                     "clip":f"{side}/{x.evidence_clip}" if x.evidence_clip else None}
                    for x in items if x.status!="pass"]
        rows.append({"rule":rule,"kind":(right or left)[0].kind,"baseline":sa,"candidate":sb,"change":LABELS.get((sa,sb),"needs_review"),
                     "baseline_failures":sum(x.status=="fail" for x in left),
                     "candidate_failures":sum(x.status=="fail" for x in right),
                     "baseline_intervals":intervals(left,"baseline"),
                     "candidate_intervals":intervals(right,"candidate")})
    return {"schema":1,"baseline":a.path,"candidate":b.path,"candidate_exit_code":b.exit_code,
            "comparison_exit_code":2 if any(x["change"]=="needs_review" for x in rows) else b.exit_code,
            "rules":rows}


def comparable(a: dict, b: dict) -> bool:
    def definition(c):
        ignored = {"start", "end", "region"}
        return (c["sample_fps"], c["analysis_width"], {
            r["id"]: {k: v for k, v in r.items() if k not in ignored | {"anchor"}} | {"_anchor_used": "anchor" in r}
            for r in c["rules"]
        })
    return definition(validate(a)) == definition(validate(b))


def save_comparison(a_path: Path,b_path:Path,contract:dict[str,Any],root:Path,
                    candidate_contract:dict[str,Any]|None=None, clips:bool=False,
                    sequence_fps:float|None=None, candidate_sequence_fps:float|None=None) -> dict[str,Any]:
    from .cli import write_report
    if candidate_contract is not None and not comparable(contract, candidate_contract):
        raise InputError("Candidate shot list must keep the same check IDs, requirements, and thresholds. Only coordinates and times may change.")
    root.mkdir(parents=True,exist_ok=False)
    a=analyze(a_path,contract,root/"baseline",sequence_fps)
    b=analyze(b_path,candidate_contract if candidate_contract is not None else contract,root/"candidate",candidate_sequence_fps)
    clip_summary=None
    if clips:
        from .evidence import add_clips
        clip_summary={"baseline":add_clips(a_path,a,root/"baseline"),
                      "candidate":add_clips(b_path,b,root/"candidate")}
    write_report(a,root/"baseline")
    write_report(b,root/"candidate")
    combined=summarize(a,b)
    if candidate_contract is not None:combined["mapped_shots"]=True
    if clip_summary is not None:combined["clips"]=clip_summary
    (root/"compare.json").write_text(json.dumps(combined,ensure_ascii=False,allow_nan=False,indent=2)+"\n",encoding="utf-8")
    return combined
