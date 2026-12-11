"""Run one delivery gate, preserve input hashes, and verify the delivered bytes later."""
from __future__ import annotations

import re
from pathlib import Path

from .agent import file_hash,save_json
from .brief import load
from .core import InputError, allow
from .project import read_project, run_project, scoped
from .quality import compare_quality

NAME=re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}\Z")


def _id(x):
    if not isinstance(x,str) or not NAME.fullmatch(x):raise InputError("expected a short release ID")
    return x


def _files(root,names):
    result={}
    for n in sorted(set(names)):
        f=scoped(root,n)
        if not f.is_file() or f.stat().st_size>1_073_741_824:raise InputError("release may hash only local files up to 1 GiB each")
        result[n]=file_hash(f)
    return result


def run_release(manifest:Path,root:Path,out:Path,*,limit=600):
    root=root.resolve(); doc=load(manifest)
    if not isinstance(doc,dict) or type(doc.get("version")) is not int or doc["version"]!=1:
        raise InputError("release manifest needs version 1")
    allow({"version","project","exports","required","quality","production"},doc,"release")
    try: anchor=manifest.resolve().relative_to(root).as_posix()
    except ValueError:raise InputError("release manifest must be within the root") from None
    project_in=doc.get("project"); project_path=scoped(root,project_in)
    assets=read_project(project_path)
    exposed=doc.get("exports")
    required=doc.get("required")
    quality=doc.get("quality",[])
    if not isinstance(exposed,list) or not 1<=len(exposed)<=16:raise InputError("release needs 1–16 named exports")
    if not isinstance(required,list) or not 1<=len(required)<=64:raise InputError("release needs 1–64 explicit required rules")
    if not isinstance(quality,list) or len(quality)>8:raise InputError("release supports up to eight pixel comparisons")
    refs={anchor,project_in}
    for file in exposed:scoped(root,file);refs.add(file)
    if len(set(exposed))!=len(exposed):raise InputError("duplicate release export")
    links={a.get("media"):a.get("id") for a in assets if "media" in a}
    for x in exposed:
        if x not in links:raise InputError("every export must be a media asset in the audited project")
    by_asset=set(links.values())
    keys=set()
    for row in required:
        if not isinstance(row,dict):raise InputError("required rule must be an object")
        allow({"asset","scope","rule"},row,"required rule")
        a=_id(row.get("asset"));p=row.get("scope");r=row.get("rule")
        if not isinstance(p,str) or p not in {"visual","audio","rig","performance","brief","text","anatomy","reference","contact","world"} or not isinstance(r,str) or not r or len(r)>100:
            raise InputError("invalid required scope or rule ID")
        if (a,p,r) in keys:raise InputError("duplicate required check")
        keys.add((a,p,r))
    for x in exposed:
        asset=links[x]
        if not any(a==asset and s in {"visual","brief"} for a,s,r in keys):
            raise InputError("each export needs a direct visual or brief requirement")
    qchecks=[];seen=set()
    for q in quality:
        if not isinstance(q,dict):raise InputError("quality check must be an object")
        allow({"id","master","candidate","contract"},q,"quality check")
        id=_id(q.get("id"))
        if id in seen:raise InputError("duplicate quality check ID")
        seen.add(id)
        for n in ("master","candidate","contract"):scoped(root,q.get(n));refs.add(q[n])
        if q["candidate"] not in exposed:raise InputError("quality candidate must be a named export")
        if scoped(root,q["master"])==scoped(root,q["candidate"]):
            raise InputError("quality master and delivery must refer to distinct files")
        qchecks.append(q)
    production=doc.get("production")
    if production is not None:
        plan=load(scoped(root,production));refs.add(production)
        if not isinstance(plan,dict) or not isinstance(plan.get("asset"),str) or plan["asset"] not in by_asset:
            raise InputError("production cannot reference an unknown video asset")
        matches=[x for x in exposed if links[x]==plan["asset"]]
        if len(matches)!=1:raise InputError("production plan asset must identify exactly one release export")
    for a in assets:
        for k in ("media","contract","shot_list","rig","performance","brief","brief_trace","text","anatomy","reference","contact","world"):
            if k in a:scoped(root,a[k]);refs.add(a[k])
        if "reference" in a:
            from .reference import read_reference
            config=read_reference(scoped(root,a["reference"]))
            if not isinstance(config,dict) or not isinstance(config.get("checks"),list):
                raise InputError("malformed release reference contract")
            for c in config["checks"]:
                if not isinstance(c,dict):raise InputError("malformed release reference check")
                ref=c.get("reference");scoped(root,ref);refs.add(ref)
        if "brief_trace" in a:
            tr=load(scoped(root,a["brief_trace"]))
            if not isinstance(tr,dict) or not isinstance(tr.get("observations"),list):
                raise InputError("malformed release brief trace")
            for o in tr["observations"]:
                if isinstance(o,dict) and isinstance(o.get("evidence"),dict):
                    n=o["evidence"].get("path");scoped(root,n);refs.add(n)
    if len(refs)>256:raise InputError("release input graph exceeds 256 files")
    initial=_files(root,refs)
    out.mkdir(parents=True,exist_ok=False)
    project=run_project(project_path,root,out/"project",limit=limit)
    rows=project["findings"]
    lookup={(x["asset"],x["scope"],x["rule"]):x for x in rows}
    missing=[{"asset":a,"scope":s,"rule":k} for a,s,k in sorted(keys) if (a,s,k) not in lookup]
    quality_status={}
    repairs=[]
    for a in rows:
        if a["status"]=="pass":continue
        ints=a.get("intervals",[]) or [{"start":None,"end":None}]
        # Brief observations carry their own authoritative time interval.
        if a["scope"]=="brief" and a.get("evidence"):
            ints=[{"start":e["start"],"end":e["end"]} for e in a["evidence"]]
        for r in ints[:12]:
            repairs.append({"asset":a["asset"],"scope":a["scope"],"rule":a["rule"],"status":a["status"],
                            "start":r.get("start"),"end":r.get("end"),"message":a.get("message","Review measured evidence.")})
    for q in qchecks:
        where=out/"quality"/q["id"]
        try:
            m=scoped(root,q["master"]);c=scoped(root,q["candidate"])
            report=compare_quality(m,c,load(scoped(root,q["contract"])),where)
            save_json(where/"quality-result.json",report)
            quality_status[q["id"]]=report["exit_code"]
            for item in report["findings"]:
                if item["status"]=="pass":continue
                for span in (item.get("intervals") or [{}])[:12]:
                    repairs.append({"asset":links[q["candidate"]],"scope":"quality","rule":item["rule"],"status":item["status"],
                                    "start":span.get("start"),"end":span.get("end"),"message":item["message"]})
        except (OSError,InputError) as e:
            quality_status[q["id"]]=2
            repairs.append({"asset":links[q["candidate"]],"scope":"quality","rule":q["id"],"status":"inconclusive","message":str(e),"start":None,"end":None})
    for m in missing:repairs.append({**m,"status":"inconclusive","message":"Required result is missing.","start":None,"end":None})
    codes=[project["exit_code"],*quality_status.values(),2 if missing else 0]
    production_code=None
    if production is not None:
        from .production import production_check
        prod=production_check(scoped(root,matches[0]),plan,project)
        save_json(out/"production-result.json",prod)
        production_code=prod["exit_code"];codes.append(production_code)
        for sub in prod["repair_tasks"]:
            for i in sub.get("intervals",[]) or [{}]:
                repairs.append({"asset":prod["asset"],"scope":"production","rule":sub["rule"],"status":sub["status"],
                                "start":i.get("start"),"end":i.get("end"),"message":sub.get("action",sub["message"])})
    if _files(root,refs)!=initial:
        codes.append(2)
        repairs.append({"asset":"release","scope":"integrity","rule":"changed-input","status":"inconclusive",
                        "start":None,"end":None,"message":"Inputs changed during the run. Run the gate again."})
    report_paths=["project/project-result.json"]+[f"quality/{q['id']}/quality-result.json" for q in qchecks if (out/"quality"/q["id"]/"quality-result.json").is_file()]
    if production_code is not None:report_paths.append("production-result.json")
    reports=_files(out.resolve(),report_paths)
    code=max(codes)
    result={"schema":1,"decision":("ready","blocked","needs_review")[code],"exit_code":code,
            "exports":exposed,"required":required,"missing":missing,"project_exit_code":project["exit_code"],
            "quality_exit_codes":quality_status,"production_exit_code":production_code,"inputs_sha256":initial,"reports_sha256":reports,"repair_items":len(repairs)}
    save_json(out/"release-receipt.json",result)
    save_json(out/"repair-queue.json",{"schema":1,"items":repairs})
    return result


def verify_release(receipt:Path,root:Path):
    root=root.resolve();d=load(receipt)
    if not isinstance(d,dict) or type(d.get("schema")) is not int or d["schema"]!=1 or d.get("decision")!="ready" or d.get("exit_code")!=0:
        return {"schema":1,"decision":"blocked","exit_code":1,"message":"Receipt does not describe a ready release."}
    inputs=d.get("inputs_sha256");reports=d.get("reports_sha256");exposed=d.get("exports")
    if not isinstance(inputs,dict) or not isinstance(reports,dict) or not reports or len(inputs)>256 or len(reports)>16 or not isinstance(exposed,list) or not exposed:
        raise InputError("invalid receipt structure")
    if any(not isinstance(x,str) or x not in inputs for x in exposed):raise InputError("invalid receipt exports")
    if any(not isinstance(v,str) or not re.fullmatch(r"[0-9a-f]{64}",v) for v in (*inputs.values(),*reports.values())):
        raise InputError("invalid receipt digest")
    changed=[]
    for label,expected,base in [("input",inputs,root),("report",reports,receipt.resolve().parent)]:
        for n,h in expected.items():
            try:new=_files(base,[n])[n]
            except (InputError,OSError):new=None
            if new!=h:changed.append({"scope":label,"path":n})
    return {"schema":1,"decision":"blocked" if changed else "verified","exit_code":1 if changed else 0,
            "changed":changed,"exports":exposed}
