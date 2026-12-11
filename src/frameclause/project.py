"""Run a bounded, workspace-local QA project and compare stable rule identities."""
from __future__ import annotations

import hashlib
import html
import json
import re
from pathlib import Path, PureWindowsPath

from .agent import save_json
from .core import InputError, allow, analyze, probe, numeric, read_contract
from .rig import read_rig, rig_check
from .shotlist import read_shotlist
from .sound import evaluate_sound, validate_sound

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}\Z")

def read_project(path):
    try:
        if path.stat().st_size>262144:raise InputError("project manifest exceeds 256 KiB")
        x=json.loads(path.read_text(encoding="utf-8"))
    except (OSError,UnicodeError,ValueError) as e:
        raise InputError(f"cannot read project manifest: {e}") from e
    if not isinstance(x,dict) or type(x.get("version")) is not int or x["version"]!=1:
        raise InputError("project manifest must contain version: 1")
    allow({"version","assets"},x,"project")
    assets=x.get("assets")
    if not isinstance(assets,list) or not 1<=len(assets)<=16:
        raise InputError("project assets must contain 1–16 entries")
    seen=set()
    for spec in assets:
        if not isinstance(spec,dict):raise InputError("project asset must be an object")
        allow({"id","media","sequence_fps","contract","shot_list","rig","performance","audio","brief","brief_trace","text","anatomy","reference","contact","world"},spec,"project asset")
        id=spec.get("id")
        if not isinstance(id,str) or not _ID.fullmatch(id) or id in seen:
            raise InputError("assets need unique 1–48 character IDs (ASCII letters, digits, _ or -)")
        seen.add(id)
        if not spec.keys()&{"contract","shot_list","rig","performance","audio","brief","text","anatomy","reference","contact","world"} or {"contract","shot_list"}<=spec.keys():
            raise InputError(f"{id}: require a contract, shot_list, rig, performance trace or audio; choose at most one visual spec")
        if spec.keys()&{"contract","shot_list","audio","sequence_fps","brief","reference"} and "media" not in spec:
            raise InputError(f"{id}: visual and audio checks require media")
        if "sequence_fps" in spec:numeric(spec["sequence_fps"],"sequence_fps",1,120)
        if "brief_trace" in spec and "brief" not in spec:raise InputError(f"{id}: brief_trace requires a brief")
        if "audio" in spec:validate_sound(spec["audio"])
    return assets


def scoped(root,rel):
    if not isinstance(rel,str) or not rel or len(rel)>1000 or "\\" in rel:
        raise InputError("asset paths must be workspace-relative with forward slashes")
    p=Path(rel)
    if p.is_absolute() or PureWindowsPath(rel).drive or ".." in p.parts or rel.startswith("//"):
        raise InputError("asset paths may not traverse or be absolute")
    try:
        dest=(root/p).resolve(strict=True)
        dest.relative_to(root)
    except (ValueError,OSError,RuntimeError):raise InputError("asset path is missing or outside the project workspace") from None
    return dest


def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def _key(f):return f["asset"],f["scope"],f["rule"]

def _finish(findings):
    code=2 if any(f["status"]=="inconclusive" for f in findings) else 1 if any(f["status"]=="fail" for f in findings) else 0
    return {"schema":1,"decision":("pass","fail","needs_review")[code],"exit_code":code,"assets":len({f["asset"] for f in findings}),
            "counts":{s:sum(f["status"]==s for f in findings) for s in ("pass","fail","inconclusive")},"findings":findings}


def run_project(manifest:Path,root:Path,out:Path,*,limit=600):
    from .cli import write_report
    specs=read_project(manifest)
    root=root.resolve()
    if not root.is_dir():raise InputError("project root must be a directory")
    plan=[]
    # Resolve every reference first. No run is created if a path escapes.
    for spec in specs:
        resolved={k:scoped(root,spec[k]) for k in ("media","contract","shot_list","rig","performance","brief","brief_trace","text","anatomy","reference","contact","world") if k in spec}
        plan.append((spec,resolved))
    out.mkdir(parents=True,exist_ok=False)
    findings=[]
    for spec,p in plan:
        aid=spec["id"]; base=out/"assets"/aid
        base.mkdir(parents=True)
        def add(scope, row, policy):
            findings.append({**row,"asset":aid,"scope":scope,"policy_sha256":digest(policy)})
        def invalid(scope,error):
            add(scope,{"rule":"input","kind":"input","status":"inconclusive","message":str(error)}, {"input":scope})
        media=p.get("media")
        has_visual="contract" in p or "shot_list" in p
        if has_visual:
            dest=base/"visual"
            try:
                config=read_contract(p["contract"]) if "contract" in p else read_shotlist(p["shot_list"])
                if probe(media,spec.get("sequence_fps")).duration>limit:
                    raise InputError(f"project media may not exceed {limit} seconds")
                result=analyze(media,config,dest,spec.get("sequence_fps"))
                write_report(result,dest)
                by_name={r["id"]:r for r in config["rules"]}
                grouped={}
                for raw in result.export()["findings"]:
                    grouped.setdefault(raw["rule"],[]).append(raw)
                for rid,group in grouped.items():
                    status="inconclusive" if any(i["status"]=="inconclusive" for i in group) else "fail" if any(i["status"]=="fail" for i in group) else "pass"
                    items=[{"start":i["start"],"end":i["end"],"status":i["status"],
                           "evidence":[f"assets/{aid}/visual/{f}" for f in i["evidence"]]}
                          for i in group if i["status"]!="pass"]
                    rule={k:v for k,v in by_name[rid].items() if k not in {"region","anchor"}}
                    policy={"rule":rule,"uses_anchor":"anchor" in by_name[rid],"fps":config["sample_fps"],"width":config["analysis_width"]}
                    add("visual",{"rule":rid,"kind":group[0]["kind"],"status":status,
                        "message":next(i["message"] for i in group if i["status"]==status),"intervals":items},policy)
            except (InputError,OSError) as e:invalid("visual",e)
        if "rig" in p:
            try:
                doc=read_rig(p["rig"]);rig=rig_check(doc)
                save_json(base/"rig.json",rig)
                rules={r["id"]:r for r in doc["rules"]}
                for row in rig["findings"]:
                    add("rig",row,{"units":doc["units"],"axis":doc["up_axis"],"rule":rules[row["rule"]]})
            except (InputError,OSError) as e:invalid("rig",e)
        if "performance" in p:
            try:
                from .performance import performance_check,read_performance
                doc=read_performance(p["performance"]);result=performance_check(doc)
                save_json(base/"performance.json",result)
                rules={r["id"]:r for r in doc["rules"]}
                for row in result["findings"]:
                    add("performance",row,{"aspect":doc.get("aspect",1),"rule":rules[row["rule"]]})
            except (InputError,OSError) as e:invalid("performance",e)
        if "brief" in p:
            try:
                from .brief import check_brief,load
                document=load(p["brief"])
                result=check_brief(media,document,load(p["brief_trace"]) if "brief_trace" in p else None,root,max_duration=limit)
                save_json(base/"brief.json",result)
                checks={r["id"]:r for r in document["rules"]}
                for row in result["findings"]:
                    add("brief",row,{"prompt_sha256":result["prompt_sha256"],"rule":checks.get(row["rule"],"unmapped")})
            except (InputError,OSError) as e:invalid("brief",e)
        if "text" in p:
            try:
                from .textqa import text_check,read_text_trace
                doc=read_text_trace(p["text"]);data=text_check(doc)
                if media is not None and abs(probe(media,spec.get("sequence_fps")).duration-doc["duration"])>.1:
                    raise InputError("text timeline duration differs from media")
                save_json(base/"text.json",data)
                for row in data["findings"]:
                    add("text",row,{"profile":data["profile"],"glossary":doc.get("glossary",{}),
                                    "banned":doc.get("banned_phrases",[]),"protected":doc.get("protected_terms",[])})
            except (InputError,OSError) as e:invalid("text",e)
        if "anatomy" in p:
            try:
                from .anatomy import anatomy_check,read_anatomy
                doc=read_anatomy(p["anatomy"]);data=anatomy_check(doc)
                save_json(base/"anatomy.json",data)
                rules={r["id"]:r for r in doc["rules"]}
                for row in data["findings"]:
                    add("anatomy",row,{"units":doc["units"],"axis":doc["up_axis"],"rule":rules[row["rule"]]})
            except (InputError,OSError) as e:invalid("anatomy",e)
        if "contact" in p:
            try:
                from .contact import contact_check,read_contact
                doc=read_contact(p["contact"]);data=contact_check(doc)
                save_json(base/"contact.json",data)
                rules={r["id"]:r for r in doc["rules"]}
                for row in data["findings"]:
                    rule=rules[row["rule"]]
                    add("contact",{**row,"window_start":rule.get("start"),"window_end":rule.get("end")},
                        {"units":doc["units"],"axis":doc["up_axis"],"rule":rule})
            except (InputError,OSError) as e:invalid("contact",e)
        if "world" in p:
            try:
                from .motion_repair import read_motion
                from .world import world_check
                doc=read_motion(p["world"])
                _,data=world_check(doc)
                if media is not None:
                    native=probe(media,spec.get("sequence_fps"))
                    tail=1/max(native.fps,1)
                    if doc["samples"][0]["time"]>tail+.002 or abs(native.duration-doc["samples"][-1]["time"])>tail+.05:
                        raise InputError("World trace does not cover this media timeline.")
                save_json(base/"world.json",data)
                rules={r["id"]:r for r in doc["rules"]}
                for row in data["findings"]:
                    rule=rules[row["rule"]]
                    miss=row["missing_samples"]
                    time=row["worst_time_s"]
                    add("world",{**row,"message":f"{row['checked_samples']} observations; {miss} missing.",
                        "intervals":[] if time is None else [{"start":time,"end":time}]},rule)
            except (InputError,OSError) as e:invalid("world",e)
        if "reference" in p:
            try:
                from .reference import reference_check,read_reference
                from .agent import file_hash
                doc=read_reference(p["reference"])
                if probe(media,spec.get("sequence_fps")).duration>limit:raise InputError("reference media exceeds project duration limit")
                dest=base/"reference"
                data=reference_check(media,doc,root,dest,sequence_fps=spec.get("sequence_fps"))
                save_json(dest/"reference-result.json",data)
                checks={c["id"]:c for c in doc["checks"]}
                for row in data["findings"]:
                    rule=checks.get(row["rule"])
                    if rule:
                        ref=file_hash(scoped(root,rule["reference"]))
                    else:ref=None
                    def pics(values):return [f"assets/{aid}/reference/{x}" for x in values if isinstance(x,str)]
                    row={**row,"evidence":pics(row.get("evidence",[])),
                         "intervals":[{**i,"evidence":pics(i.get("evidence",[]))} for i in row.get("intervals",[])]}
                    add("reference",row,{"rule":rule,"reference_sha256":ref})
            except (InputError,OSError) as e:invalid("reference",e)
        if "audio" in spec:
            try:
                result=evaluate_sound(media,spec["audio"],max_media_duration=limit);save_json(base/"audio.json",result)
                for row in result["findings"]:add("audio",row,result["contract"])
            except (InputError,OSError) as e:invalid("audio",e)
    result=_finish(findings)
    save_json(out/"project-result.json",result)
    _html(out/"project-report.html",result)
    return result


def _html(path,result):
    escape=html.escape
    markup="""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>FrameClause project</title><style>
body{font:16px system-ui;background:#101613;color:#edf3ee;max-width:1040px;margin:36px auto;padding:0 18px}
h1{font-size:2.5em}section{margin:25px 0;padding:16px;border:1px solid #345344;border-radius:10px}
.fail,.regression{color:#ffc0a6}.inconclusive,.changed_policy{color:#ffdb95}.pass,.fixed{color:#a8e8a1}
small{color:#acc3b4}a{color:#b5eac9}article{padding:9px 0;border-top:1px solid #2b4338}
</style><h1>FrameClause</h1>"""
    markup+=f"<p>Decision: <b>{escape(result['decision'])}</b></p>"
    groups={}
    for f in result["findings"]:
        groups.setdefault(f["asset"],[]).append(f)
    for key,items in groups.items():
        markup+=f"<section><h2>{escape(key)}</h2>"
        for f in items:
            status=f.get("change",f.get("status",""))
            markup+=f'<article><b class="{escape(status)}">{escape(status.upper())}</b> · {escape(f["scope"])} / {escape(f["rule"])}<br>'
            if f.get("message"):markup+=f"<small>{escape(f['message'])}</small>"
            for i in f.get("intervals",[])[:4]:
                if i.get("start") is not None:
                    markup+=f"<br><small>{i['start']}–{i['end']} s</small>"
                for asset in i.get("evidence",[]):markup+=f' · <a href="{escape(asset,quote=True)}">evidence</a>'
            markup+="</article>"
        markup+="</section>"
    path.write_text(markup,encoding="utf-8")


def compare_projects(a,a_root,b,b_root,out):
    out.mkdir(parents=True,exist_ok=False)
    baseline=run_project(a,a_root,out/"baseline")
    candidate=run_project(b,b_root,out/"candidate")
    left={_key(f):f for f in baseline["findings"]};right={_key(f):f for f in candidate["findings"]}
    rows=[]
    mapping={("pass","pass"):"unchanged_pass",("fail","fail"):"still_failing",
             ("pass","fail"):"regression",("fail","pass"):"fixed"}
    for key in sorted(left.keys()|right.keys()):
        pa,pb=left.get(key),right.get(key)
        if not pa:change="new_check"
        elif not pb:change="removed_check"
        elif pa["policy_sha256"]!=pb["policy_sha256"]:change="changed_policy"
        else:change=mapping.get((pa["status"],pb["status"]),"needs_review")
        intervals=[]
        if pb:
            for i in pb.get("intervals",[]):
                intervals.append({**i,"evidence":[f"candidate/{f}" for f in i.get("evidence",[])]})
        rows.append({"asset":key[0],"scope":key[1],"rule":key[2],"change":change,
                     "baseline":pa["status"] if pa else None,"candidate":pb["status"] if pb else None,
                     "message":pb.get("message","") if pb else "Check was removed.","intervals":intervals})
    code=2 if candidate["exit_code"]==2 or any(r["change"] in {"changed_policy","new_check","removed_check","needs_review"} for r in rows) else candidate["exit_code"]
    result={"schema":1,"decision":("pass","fail","needs_review")[code],"exit_code":code,
            "baseline_exit_code":baseline["exit_code"],"candidate_exit_code":candidate["exit_code"],"findings":rows}
    save_json(out/"project-compare.json",result);_html(out/"project-compare.html",result)
    return result
