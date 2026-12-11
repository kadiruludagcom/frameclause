"""Shot-scoped production gates for vertical clips; human realism review is mandatory."""
from __future__ import annotations

import re
from .core import InputError, allow, numeric, probe

NAME=re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}\Z")
POLICY={
 "hands":{("anatomy","signed_bend"),("contact","support_contact")},
 "face":{("performance","blink"),("performance","face_jitter")},
 "speech":{("performance","mouth_pose")},
 "feet":{("rig","foot_slide"),("rig","floor_penetration"),("contact","support_contact")},
 "body":{("anatomy","bilateral_symmetry"),("anatomy","segment_proportion"),("anatomy","signed_bend"),
         ("rig","bone_length"),("rig","joint_angle"),("rig","joint_jump")},
 "prop":{("rig","ballistic"),("rig","capsule_overlap"),("contact","support_contact")},
 "captions":{("text","text")},
 "reference":{("reference","reference")},
}
ACTIONS={
 "hands":"Inspect the hand/prop contact and signed hinge range. Re-bake the grasp with a moving contact anchor.",
 "face":"Review eyelid/head motion in the shot; verify the landmark sampling and regenerate the expression pass.",
 "speech":"Re-time the authored mouth cues against the narration. Re-check lip aperture and the cue interval.",
 "feet":"Re-plant the foot in the ground/platform frame and re-bake the contact interval.",
 "body":"Check left/right mapping and the approved rest pose; repair the limb ratio or reversed joint bend.",
 "prop":"Check the prop support, collisions or declared free-flight window and regenerate the motion track.",
 "captions":"Review the wording, safe area and reading time. Approve any text changes before exporting.",
 "reference":"Review the marked crop, then re-stage the frame or explicitly approve a different reference.",
 "review":"Review at real playback speed for hand shape, face continuity, weight and physical contact; attach local shot evidence.",
}

def _text(x,limit=100):
    if not isinstance(x,str) or not x.strip() or len(x)>limit:raise InputError("invalid production field")
    return x

def _covers(a,b,start,end,tol=.10):
    return isinstance(a,(int,float)) and isinstance(b,(int,float)) and a<=start+tol and b>=end-tol

def _matches(row,scope,focus,shot):
    s,e=shot["start"],shot["end"]
    code=(scope,row.get("kind"))
    if focus=="review":
        return scope=="brief" and row.get("kind")=="fact" and any(
            x.get("source")=="reviewer" and _covers(x.get("start"),x.get("end"),s,e)
            for x in row.get("evidence",[]))
    if code not in POLICY[focus]:return False
    if focus=="reference":
        at=row.get("actual_time_s",row.get("at_s"))
        return isinstance(at,(int,float)) and s<=at<=e
    if focus=="captions":
        # Each required cue must overlap this shot; its own timed readability result is checked.
        a,b=row.get("window_start"),row.get("window_end")
        return isinstance(a,(int,float)) and isinstance(b,(int,float)) and max(s,a)<min(e,b)
    return _covers(row.get("window_start"),row.get("window_end"),s,e)


def production_check(media, doc, project):
    if not isinstance(doc,dict) or type(doc.get("version")) is not int or doc["version"]!=1:
        raise InputError("production plan needs version 1")
    allow({"version","asset","profile","shots"},doc,"production plan")
    who=_text(doc.get("asset"),48)
    if not NAME.fullmatch(who):raise InputError("invalid production asset ID")
    profile=doc.get("profile")
    if profile not in ("shorts","reels"):raise InputError("profile must be shorts or reels")
    met=probe(media);rows=[]
    def add(id,stat,msg,window=None,action=None):
        rows.append({"rule":id,"kind":"production","status":stat,"message":msg,
                     "intervals":[window] if window else [],**({"action":action} if action else {})})
    ready=(met.width,met.height)==(1080,1920) and met.fps>0
    add("portrait-format","pass" if ready else "fail","Working preset: 1080 × 1920 portrait. Not a platform policy check.")
    shots=doc.get("shots")
    if not isinstance(shots,list) or not 1<=len(shots)<=64:raise InputError("production plan needs 1–64 shots")
    if not isinstance(project,dict) or not isinstance(project.get("findings"),list):raise InputError("invalid project report")
    index={(r["scope"],r["rule"]):r for r in project["findings"] if r.get("asset")==who}
    seen=set()
    cursor=0.
    for shot in shots:
        if not isinstance(shot,dict):raise InputError("production shot must be an object")
        allow({"id","start","end","focus","checks","windows","no_focus_reason"},shot,"production shot")
        id=_text(shot.get("id"),48)
        if id in seen or not NAME.fullmatch(id):raise InputError("invalid or duplicate shot ID")
        seen.add(id)
        start=numeric(shot.get("start"),"start",0,met.duration+.08)
        end=numeric(shot.get("end"),"end",start,met.duration+.08)
        if end-start<.05:raise InputError("shot needs at least .05 seconds")
        if abs(start-cursor)>.08:add(id+"/timeline","inconclusive","Shot declarations do not cover the timeline cleanly.",{"start":min(start,cursor),"end":max(start,cursor)})
        cursor=end
        focus=shot.get("focus")
        items=shot.get("checks")
        if not isinstance(focus,list) or len(focus)>len(POLICY) or any(not isinstance(x,str) or x not in POLICY for x in focus):
            raise InputError("declare visible/important focus categories for each shot")
        if len(set(focus))!=len(focus):raise InputError("duplicate production focus")
        if not focus and (not isinstance(shot.get("no_focus_reason"),str) or not shot["no_focus_reason"].strip() or len(shot["no_focus_reason"])>240):
            add(id+"/focus","inconclusive","Explain why no human, prop, caption or reference checks apply.",{"start":start,"end":end})
        if not isinstance(items,dict) or set(items)-set(focus)-{"review"}:raise InputError("checks must match declared focuses or reviewer gate")
        windows=shot.get("windows",{})
        if not isinstance(windows,dict) or set(windows)-set(focus):raise InputError("special focus windows must belong to declared focuses")
        for concern in [*focus,"review"]:
            cut=windows.get(concern,[start,end])
            if not isinstance(cut,list) or len(cut)!=2:raise InputError("focus window needs [start,end]")
            sa=numeric(cut[0],"focus start",start,end)
            sb=numeric(cut[1],"focus end",sa,end)
            if sb<=sa:raise InputError("focus window must have positive duration")
            window={"start":sa,"end":sb}
            refs=items.get(concern,[])
            key=id+"/"+concern
            if not isinstance(refs,list) or len(refs)>32:raise InputError("production checks must contain up to 32 rule refs")
            if not refs:
                add(key,"inconclusive","No suitable verification was declared.",window,ACTIONS[concern]);continue
            mismatched=[];failed=[]
            for ref in refs:
                if not isinstance(ref,dict):raise InputError("bad production rule reference")
                allow({"scope","rule"},ref,"production rule reference")
                scope=_text(ref.get("scope"),30);rid=_text(ref.get("rule"))
                r=index.get((scope,rid))
                if r is None or not _matches(r,scope,concern,window):
                    mismatched.append(rid);continue
                if r.get("status")=="fail":failed.append(rid)
                elif r.get("status")!="pass":mismatched.append(rid)
            if failed:add(key,"fail","Shot blocked by: "+", ".join(failed),window,ACTIONS[concern])
            elif mismatched:add(key,"inconclusive","Missing or insufficient shot evidence: "+", ".join(mismatched),window,ACTIONS[concern])
            else:add(key,"pass","Declared shot evidence passed.")
    if abs(cursor-met.duration)>.08:
        add("ending-coverage","inconclusive","The end of the deliverable is not covered by the shot plan.",
            {"start":min(cursor,met.duration),"end":max(cursor,met.duration)})
    code=2 if any(r["status"]=="inconclusive" for r in rows) else 1 if any(r["status"]=="fail" for r in rows) else 0
    return {"schema":1,"decision":("pass","fail","needs_review")[code],"exit_code":code,"asset":who,"profile":profile,
            "findings":rows,"repair_tasks":[r for r in rows if r["status"]!="pass"]}
