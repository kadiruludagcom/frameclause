"""Offline subtitle and overlay QA; reviewable suggestions never rewrite the source."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from .core import InputError, allow, numeric

CODE=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
LOCKED=re.compile(r"https?://\S+|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?<!\w)[+-]?\d[\d.,:/-]*%?",re.IGNORECASE)
COLOR=re.compile(r"#[0-9a-fA-F]{6}\Z")
WORD=re.compile(r"[^\W_]+",re.UNICODE)


def read_text_trace(path:Path):
    try:
        if path.stat().st_size>4_194_304:raise InputError("text trace exceeds 4 MiB")
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,UnicodeError,ValueError) as e:raise InputError(f"cannot read text trace: {e}") from e


def _name(s,what):
    if not isinstance(s,str) or not CODE.fullmatch(s):raise InputError(f"{what} requires a short identifier")
    return s


def _text(s,what,size=600):
    if not isinstance(s,str) or not s.strip() or len(s)>size or any(ord(x)<32 and x not in "\n\t\r" for x in s):
        raise InputError(f"{what} must be nonempty text of up to {size} characters")
    return s


def _count(s):
    # Combining marks and ZWJ do not by themselves consume a displayed character.
    return sum(not unicodedata.combining(x) and x not in "\r\n\u200d\ufe0f" for x in s)


def _normalize(s):
    return unicodedata.normalize("NFC",s.replace("\r\n","\n")).strip()


def _canon(s):
    return " ".join(WORD.findall(unicodedata.normalize("NFKC",s).casefold()))


def _rect(r):
    if not isinstance(r,list) or len(r)!=4:raise InputError("text box requires [x,y,w,h]")
    x,y,w,h=[numeric(v,"text box",-1,2) for v in r]
    if min(w,h)<.001:raise InputError("text box width/height must be positive")
    return [x,y,w,h]


def _luma(h):
    if not isinstance(h,str) or not COLOR.fullmatch(h):raise InputError("contrast colors must be #RRGGBB")
    a=[int(h[i:i+2],16)/255 for i in (1,3,5)]
    a=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in a]
    return sum(w*v for w,v in zip((.2126,.7152,.0722),a))


def _overlap(a,b):
    return min(a["end"],b["end"])-max(a["start"],b["start"])


def _geometry(a,b):
    x,y,w,h=a;xx,yy,ww,hh=b
    z=max(0,min(x+w,xx+ww)-max(x,xx))*max(0,min(y+h,yy+hh)-max(y,yy))
    return z/min(w*h,ww*hh)


def _wrap_words(text,max_chars,max_lines):
    # Preserve token order and prefer a balanced split; never insert/remove words.
    words=text.split()
    if not words:return None
    if _count(" ".join(words))<=max_chars:return " ".join(words)
    if max_lines==1:return None
    if len(words)>140:return None
    states={(0,0):(0,[])}
    for line in range(max_lines):
        for begin in range(len(words)):
            old=states.get((line,begin))
            if old is None:continue
            for finish in range(begin+1,len(words)+1):
                content=" ".join(words[begin:finish]);size=_count(content)
                if size>max_chars:break
                cost=old[0]+(max_chars-size)**2
                new=(line+1,finish)
                if new not in states or cost<states[new][0]:states[new]=(cost,old[1]+[content])
    possible=[v for (n,j),v in states.items() if j==len(words) and n<=max_lines]
    return "\n".join(min(possible,key=lambda x:(len(x[1]),x[0]))[1]) if possible else None


def text_check(doc):
    if not isinstance(doc,dict) or type(doc.get("version")) is not int or doc.get("version")!=1:
        raise InputError("text trace requires version 1")
    allow({"version","duration","cues","profile","glossary","banned_phrases","protected_terms"},doc,"text trace")
    duration=numeric(doc.get("duration"),"duration",.01,14400)
    cues=doc.get("cues")
    if not isinstance(cues,list) or not 1<=len(cues)<=1000:raise InputError("text trace requires 1–1000 cues")
    p=doc.get("profile",{})
    if not isinstance(p,dict):raise InputError("text profile must be an object")
    defaults={"max_cps":18.,"max_chars_line":42,"max_lines":2,"min_seconds":.8,
              "safe_margin":.05,"min_contrast":4.5,"require_layout":False,"require_contrast":False,"max_overlap_fraction":.10}
    allow(set(defaults),p,"profile");p={**defaults,**p}
    for k,bounds in {"max_cps":(2,80),"min_seconds":(.05,20),"safe_margin":(0,.45),"min_contrast":(1,21),
                     "max_overlap_fraction":(0,1)}.items():p[k]=numeric(p[k],k,*bounds)
    for k,a,b in [("max_chars_line",8,150),("max_lines",1,8)]:
        if type(p[k]) is not int or not a<=p[k]<=b:raise InputError(f"{k} must be an integer in range")
    if any(type(p[x]) is not bool for x in ("require_layout","require_contrast")):raise InputError("require_* flags must be booleans")
    fixed=doc.get("glossary",{})
    if not isinstance(fixed,dict) or len(fixed)>80:raise InputError("glossary must be an object with up to 80 entries")
    mapping={}
    for word,value in fixed.items():
        word=_text(word,"glossary source",80);value=_text(value,"glossary target",100)
        if chr(92) in word+value or LOCKED.search(word) or LOCKED.search(value) or "\n" in word+value:
            raise InputError("glossary may not alter numbers, URLs or line structure")
        if word.casefold() in mapping:raise InputError("duplicate case-insensitive glossary entry")
        mapping[word.casefold()]=value
    blocked=doc.get("banned_phrases",[]); protected=doc.get("protected_terms",[])
    if not isinstance(blocked,list) or not isinstance(protected,list) or max(len(blocked),len(protected))>80:
        raise InputError("phrase lists must have at most 80 entries each")
    blocked=[_canon(_text(x,"banned phrase",120)) for x in blocked]
    if any(not x for x in blocked):raise InputError("banned phrases must contain words")
    protected=[_text(x,"protected term",120) for x in protected]
    pattern=re.compile(r"(?<!\w)(?:"+"|".join(re.escape(k) for k in sorted(mapping,key=len,reverse=True))+r")(?!\w)",re.IGNORECASE) if mapping else None
    results=[];normalized=[];suggestions=[];ids=set()
    for cue in cues:
        if not isinstance(cue,dict):raise InputError("cue must be an object")
        allow({"id","start","end","text","expected","track","kind","box","foreground","background"},cue,"cue")
        id=_name(cue.get("id"),"cue.id")
        if id in ids:raise InputError("cue IDs must be unique")
        ids.add(id)
        kind=cue.get("kind","subtitle")
        if kind not in ("subtitle","overlay","spoken"):raise InputError("unsupported text cue type")
        track=_name(cue.get("track",kind),"track")
        start=numeric(cue.get("start"),"cue.start",0,duration)
        end=numeric(cue.get("end"),"cue.end",start,duration+.001)
        if end<=start:raise InputError("cue end must follow start")
        before=_normalize(_text(cue.get("text"),"cue.text"))
        box=_rect(cue["box"]) if "box" in cue else None
        c={**cue,"id":id,"kind":kind,"track":track,"start":start,"end":end,"text":before,"box":box}
        normalized.append(c)
        def add(suffix,status,message,metrics=None):
            results.append({"rule":id+"/"+suffix,"kind":"text","status":status,
             "severity":{"pass":None,"fail":"error","inconclusive":"warning"}[status],"message":message,
             "metrics":metrics or {},"window_start":start,"window_end":end,"intervals":[{"start":start,"end":end}] if status!="pass" else []})
        if "expected" in cue:
            expected=_normalize(_text(cue["expected"],"cue.expected"))
            add("literal","pass" if before==expected else "fail","Authored line matches." if before==expected else "Text differs from the approved wording.")
        if kind!="spoken":
            cps=_count(before)/(end-start)
            hold=max(p["min_seconds"],_count(before)/p["max_cps"])
            if end-start>=hold-1e-8:add("read-time","pass","Cue reading time meets its configured profile.",{"cps":round(cps,2)})
            else:add("read-time","fail","Cue is too brief for its text; keep it longer or shorten it with approval.",
                     {"cps":round(cps,2),"recommended_min_duration_s":round(hold,3)})
            longest=max(map(_count,before.splitlines()))
            ok=len(before.splitlines())<=p["max_lines"] and longest<=p["max_chars_line"]
            add("line-length","pass" if ok else "fail","Checked authored line breaks.",{"max_line_chars":longest})
            if box:
                x,y,w,h=box;m=p["safe_margin"]
                ok=min(x,y)>=m-1e-8 and max(x+w,y+h)<=1-m+1e-8
                add("safe-area","pass" if ok else "fail","Inside the caption margin." if ok else "Text crosses the declared safe area.")
            elif p["require_layout"]:add("safe-area","inconclusive","No layout box was provided.")
            if {"foreground","background"}<=cue.keys():
                shades=sorted([_luma(cue["foreground"]),_luma(cue["background"])])
                ratio=(shades[1]+.05)/(shades[0]+.05)
                add("contrast","pass" if ratio>=p["min_contrast"] else "fail","Contrast uses the supplied colors, not the changing video background.",
                     {"contrast_ratio":round(ratio,3),"minimum":p["min_contrast"]})
            elif p["require_contrast"]:add("contrast","inconclusive","No foreground/background color pair was supplied.")
        if blocked:
            phrase=_canon(before)
            hit=any(f" {k} " in f" {phrase} " for k in blocked)
            add("filler","fail" if hit else "pass","Configured filler phrase found." if hit else "No configured filler phrase.")
        if "expected" in cue:
            if expected!=before:
                suggestions.append({"cue":id,"before":before,"proposed":expected,"reason":"Only the explicitly approved exact wording is suggested.",
                                    "requires_review":True,"source_mutated":False})
            continue
        after="\n".join(" ".join(z.split()) for z in before.splitlines())
        if pattern:
            protected_ranges=[m.span() for term in protected for m in re.finditer(re.escape(term),after,re.IGNORECASE)]
            locked_ranges=[m.span() for m in LOCKED.finditer(after)]
            def edit(m):
                if any(a<m.end() and b>m.start() for a,b in protected_ranges+locked_ranges):return m[0]
                return mapping.get(m[0].casefold(),m[0])
            after=pattern.sub(edit,after)
        if kind!="spoken":
            wrapped=_wrap_words(after,p["max_chars_line"],p["max_lines"])
            if wrapped is not None and (any(_count(z)>p["max_chars_line"] for z in after.splitlines()) or len(after.splitlines())>p["max_lines"]):
                after=wrapped
        if after!=before and LOCKED.findall(before)==LOCKED.findall(after) and all(before.count(t)==after.count(t) for t in protected):
            suggestions.append({"cue":id,"before":before,"proposed":after,"reason":"Glossary, whitespace or line breaks only; protected tokens unchanged.",
                                "requires_review":True,"source_mutated":False})
        if after!=before and any(k.casefold() in before.casefold() for k in mapping) and not any(e["cue"]==id for e in suggestions):
            add("glossary","inconclusive","Glossary suggestion touched a protected token and was withheld.")
        elif after!=before and any(e["cue"]==id for e in suggestions):
            add("edit","fail","A deterministic wording or wrapping suggestion is available.")
    active=[]
    for new in sorted(normalized,key=lambda f:(f["start"],f["id"])):
        active=[x for x in active if x["end"]>new["start"]+.001]
        for old in active:
            if new["kind"]=="spoken" or old["kind"]=="spoken":continue
            seconds=_overlap(old,new)
            if seconds<=.001:continue
            both=old["box"] is not None and new["box"] is not None
            collision=_geometry(old["box"],new["box"])>p["max_overlap_fraction"] if both else old["track"]==new["track"] and new["kind"]=="subtitle"
            if collision:
                results.append({"rule":old["id"]+"+"+new["id"]+"/overlap","kind":"text","status":"fail","severity":"error",
                  "message":"Text boxes collide." if both else "Subtitle cues overlap on one track.",
                  "metrics":{"seconds":round(seconds,4)},"intervals":[{"start":new["start"],"end":min(old["end"],new["end"])}]})
                if len(results)>10000:raise InputError("too many overlapping text findings; split your cue list")
        active.append(new)
    if not results:results.append({"rule":"coverage","kind":"text","status":"inconclusive","severity":"warning","message":"No measurable checks were specified for these spoken cues.","intervals":[]})
    code=2 if any(x["status"]=="inconclusive" for x in results) else 1 if any(x["status"]=="fail" for x in results) else 0
    return {"schema":1,"decision":("pass","fail","needs_review")[code],"exit_code":code,"profile":p,"findings":results,"suggestions":suggestions}


def repair_text(doc, *, apply_exact=False):
    """Apply bounded edits to a new trace; preserve timing and original input."""
    from copy import deepcopy
    before=text_check(doc)
    candidate=deepcopy(doc)
    cues={cue["id"]:cue for cue in candidate["cues"]}
    edits=[]
    for change in before["suggestions"]:
        cue=cues[change["cue"]]
        if cue.get("kind")=="spoken" or ("expected" in cue and not apply_exact):
            continue
        cue["text"]=change["proposed"]
        edits.append({k:change[k] for k in ("cue","before","proposed","reason")})
    after=text_check(candidate)
    return candidate, {**after,"applied":edits,"before_decision":before["decision"],
                       "source_mutated":False}
