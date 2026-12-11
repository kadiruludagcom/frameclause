"use strict";
const $=(id)=>document.getElementById(id);
const clip=$("video");
const labels={
 en:{local:"Local session",run:"Run checks",review:"REVIEW",candidate:"Candidate",baseline:"Baseline",rules:"Rules",findings:"Findings",compare:"Compare",contract:"Shot contract",addrule:"+ Rule",edit:"Edit rule",remove:"Remove",rulename:"Name",type:"Type",motion:"Expected movement",camera:"Camera drift",format:"Delivery format",draw:"Select region",drawanchor:"Select anchor",start:"Start (s)",end:"End (s)",setstart:"Use playhead",setend:"Use playhead",threshold:"Motion threshold",minimum:"Freeze (s)",drift:"Allowed drift (px)",anchoron:"Camera anchor set",clear:"Clear",aspect:"Aspect ratio",duration:"Duration (s)",tolerance:"Tolerance (s)",audio:"Audio",any:"Any",required:"Required",noaudio:"None",import:"Import JSON",export:"Export contract",report:"Report JSON",changes:"Revision changes",codec:"This codec cannot be played here. Analysis is still available.",timeline:"TIMELINE",ready:"Ready",empty:"Run the contract to see findings.",untitled:"New rule",drawReady:"Drag a rectangle on the video.",startAnalysis:"Running checks…",done:"Checking finished.",invalid:"This contract could not be opened.",regionSmall:"Select a larger region.",fixed:"Fixed",regression:"Regression",still_failing:"Still failing",unchanged_pass:"Unchanged pass",needs_review:"Needs review",pass:"Pass",fail:"Fail",inconclusive:"Inconclusive",jump:"Jump",badLink:"Studio session unavailable."},
 tr:{local:"Yerel oturum",run:"Kontrol et",review:"İNCELEME",candidate:"Yeni sürüm",baseline:"Önceki sürüm",rules:"Kurallar",findings:"Bulgular",compare:"Karşılaştır",contract:"Plan kuralları",addrule:"+ Kural",edit:"Kuralı düzenle",remove:"Kaldır",rulename:"Ad",type:"Tür",motion:"Beklenen hareket",camera:"Kamera kayması",format:"Teslim biçimi",draw:"Bölgeyi seç",drawanchor:"Referans bölge",start:"Başlangıç (sn)",end:"Bitiş (sn)",setstart:"Oynatma konumunu al",setend:"Oynatma konumunu al",threshold:"Hareket eşiği",minimum:"Donukluk (sn)",drift:"Kayma sınırı (px)",anchoron:"Kamera referansı seçildi",clear:"Temizle",aspect:"En-boy oranı",duration:"Süre (sn)",tolerance:"Tolerans (sn)",audio:"Ses",any:"Fark etmez",required:"Gerekli",noaudio:"Olmasın",import:"JSON içe aktar",export:"Kuralları indir",report:"Rapor JSON",changes:"Sürüm farkları",codec:"Tarayıcı bu kodeği oynatamıyor. Kontrol yine çalışır.",timeline:"ZAMAN ÇİZELGESİ",ready:"Hazır",empty:"Bulgular için kontrolü başlat.",untitled:"Yeni kural",drawReady:"Video üzerinde dikdörtgen çiz.",startAnalysis:"Kontrol ediliyor…",done:"Kontrol tamamlandı.",invalid:"Kural dosyası açılamadı.",regionSmall:"Daha büyük bir bölge seç.",fixed:"Düzeldi",regression:"Yeni sorun",still_failing:"Sorun sürüyor",unchanged_pass:"Sorun yok",needs_review:"İnceleme gerekli",pass:"Geçti",fail:"Sorun var",inconclusive:"Belirsiz",jump:"Videoda aç",badLink:"Studio oturumuna ulaşılamadı."}
};
let lang=(localStorage.getItem("fc-language")||navigator.language||"en").toLowerCase().startsWith("tr")?"tr":"en";
let token="",videos={},contract={version:1,sample_fps:6,analysis_width:320,rules:[]},selected=0,source="candidate",view="rules",job=null,drawMode=null,drag=null,inspected=null, busy=false,restoreTime=0;
const t=(s)=>labels[lang][s]||s;
const pnum=(v)=>Math.round(v*1000)/1000;
const focusRule=()=>contract.rules[selected];
const info=()=>videos[source]||{};
function status(s){$("status").textContent=s;}
function e(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function toggle(n,off){$(n).hidden=Boolean(off);}
function clock(x){if(!Number.isFinite(x))x=0; const ms=Math.round(Math.max(x,0)*1000),mm=String(Math.floor(ms/60000)).padStart(2,"0"),ss=String(Math.floor(ms/1000)%60).padStart(2,"0");return mm+":"+ss+"."+String(ms%1000).padStart(3,"0");}
function syncLang(refresh=true){
 document.documentElement.lang=lang;
 for(const node of document.querySelectorAll("[data-i]"))node.textContent=t(node.dataset.i);
 $("lang").textContent=lang==="tr"?"EN":"TR";
 if(refresh){refreshRules();drawResults();refreshTransport();changeView(view);}
}
$("lang").onclick=()=>{lang=lang==="tr"?"en":"tr";localStorage.setItem("fc-language",lang);syncLang();};
function setSize(){
 const s=$("viewport").getBoundingClientRect(),v=info();
 const ratio=(v.width||16)/(v.height||9);
 const h=Math.min(s.height-2,(s.width-2)/ratio);
 $("picture").style.width=Math.max(1,h*ratio)+"px";$("picture").style.height=Math.max(1,h)+"px";
}
new ResizeObserver(setSize).observe($("viewport"));
function box(node,coords){
 node.style.display=coords?"block":"none";
 if(!coords)return;
 const [x,y,w,h]=coords;
 node.style.left=x*100+"%";node.style.top=y*100+"%";node.style.width=w*100+"%";node.style.height=h*100+"%";
}
function overlay(){
 const r=focusRule();
 const current=view==="rules"&&r&&r.type!=="format"?r:null;
 box($("roi"),inspected?.region || current?.region);
 box($("anchor"),view==="rules"?current?.anchor:null);
}
function chooseSource(s,keep=true){
 if(!videos[s])return;
 restoreTime=keep?(clip.currentTime||restoreTime||0):0;
 source=s;
 const m=info();
 $("name").textContent=m.name||"";
 $("meta").textContent=m.width+" × "+m.height+"   ·   "+m.fps.toFixed(2)+" fps   ·   "+m.duration.toFixed(2)+" s";
 for(const b of $("sources").querySelectorAll("[data-source]"))b.classList.toggle("on",b.dataset.source===s);
 $("video-error").hidden=true;
 clip.src="/video/"+s;
 setSize();refreshTransport();drawResults();
}
for(const b of $("sources").querySelectorAll("[data-source]"))b.onclick=()=>chooseSource(b.dataset.source);
clip.onloadedmetadata=()=>{if(restoreTime>0)clip.currentTime=Math.min(restoreTime,Math.max(0,clip.duration-.018));restoreTime=0;setSize();refreshTransport();};
clip.onerror=()=>{$("video-error").hidden=false;};
function jump(s){if(!clip.src)return;const len=info().duration||0;clip.pause();try{clip.currentTime=Math.min(Math.max(0,s),Math.max(0,len-.01));}catch(_){restoreTime=s;}refreshTransport();}
$("play").onclick=()=>{if(clip.paused){clip.play().catch(()=>{});}else clip.pause();};
$("mute").onclick=()=>{clip.muted=!clip.muted;refreshTransport();};
$("seek").oninput=()=>{try{clip.currentTime=Number($("seek").value);}catch(_){}refreshTransport();};
clip.ontimeupdate=clip.onplay=clip.onpause=refreshTransport;
function refreshTransport(){
 const len=info().duration||0,now=clip.currentTime||0;
 $("clock").textContent=clock(now);$("length").textContent=clock(len);$("seek").max=String(len||1);$("seek").value=String(now);$("play").textContent=clip.paused?"▶":"Ⅱ";$("mute").textContent=clip.muted?"×":"♪";
 $("cursor").style.left=Math.min(100,100*now/(len||1))+"%";
}
$("timeline").onclick=(event)=>{if(event.target.closest("button"))return;const b=event.currentTarget.getBoundingClientRect();jump((event.clientX-b.left)/b.width*(info().duration||0));};
function changeView(name){
 if(name==="compare"&&!videos.baseline)name="rules";
 view=name;inspected=null;
 for(const k of ["rules","find","compare"]){
  const on=(name==="findings"?"find":name)===k;
  $(k+"-panel").hidden=!on;$(k+"-tab").classList.toggle("on",on);$(k+"-tab").setAttribute("aria-pressed",String(on));
 }
 endDraw();overlay();
}
$("rules-tab").onclick=()=>changeView("rules");$("find-tab").onclick=()=>changeView("findings");$("compare-tab").onclick=()=>changeView("compare");
function refreshRules(){
 const r=focusRule();
 $("rule-list").replaceChildren();
 for(let i=0;i<contract.rules.length;i++){
  const v=contract.rules[i],b=e("button",undefined,"rule"+(i===selected?" on":""));b.type="button";
  b.append(e("strong",v.id),e("small",t(v.type)));b.onclick=()=>{selected=i;refreshRules();};$("rule-list").append(b);
 }
 $("editor").hidden=!r;$("run").disabled=busy||!contract.rules.length;
 $("badge").textContent=String((job?.[source]?.findings||[]).filter(x=>x.status!=="pass").length);
 if(!r){overlay();return;}
 $("rid").value=r.id;$("kind").value=r.type;
 toggle("region-fields",r.type==="format");toggle("format-fields",r.type!=="format");
 toggle("motion-fields",r.type!=="motion");toggle("camera-fields",r.type!=="camera");toggle("draw-anchor",r.type!=="motion");toggle("anchor-state",!r.anchor);
 if(r.type==="format"){
  $("aspect").value=r.aspect??"";$("duration").value=r.duration??"";$("tolerance").value=r.tolerance??"";$("audio").value=r.audio===undefined?"":String(r.audio);
 }else{
  ["rx","ry","rw","rh"].forEach((v,i)=>{$(v).value=r.region[i];});
  $("start").value=r.start??0;$("end").value=r.end??"";$("threshold").value=r.threshold??.014;$("minimum").value=r.min_duration??1;$("drift").value=r.max_shift_px??4;
 }
 overlay();
}
function uniqueID(prefix="region"){let i=1;while(contract.rules.some(x=>x.id===prefix+"-"+i))i++;return prefix+"-"+i;}
function makeRule(kind,id){
 if(kind==="format")return {id,type:kind,aspect:info().width>info().height?"16:9":"9:16"};
 const v={id,type:kind,region:[.18,.35,.55,.42],start:0,end:pnum(info().duration||1)};
 if(kind==="motion"){v.threshold=.014;v.min_duration=1;}else v.max_shift_px=4;
 return v;
}
$("add").onclick=()=>{if(contract.rules.length>=32)return;contract.rules.push(makeRule("motion",uniqueID()));selected=contract.rules.length-1;refreshRules();};
$("remove").onclick=()=>{contract.rules.splice(selected,1);selected=Math.max(0,Math.min(selected,contract.rules.length-1));refreshRules();};
$("rid").onchange=()=>{const r=focusRule(),next=$("rid").value.trim();
 if(!next||contract.rules.some(x=>x!==r&&x.id===next)){refreshRules();return;}
 r.id=next;refreshRules();};
$("kind").onchange=()=>{contract.rules[selected]=makeRule($("kind").value,focusRule().id);refreshRules();};
for(const [id,key] of Object.entries({start:"start",end:"end",threshold:"threshold",minimum:"min_duration",drift:"max_shift_px",duration:"duration",tolerance:"tolerance"})){
 $(id).onchange=()=>{const r=focusRule();if(!r)return;const v=$(id).value.trim();if(!v)delete r[key];else r[key]=Number(v);};
}
$("aspect").onchange=()=>{const r=focusRule(),v=$("aspect").value.trim();if(v)r.aspect=v;else delete r.aspect;};
$("audio").onchange=()=>{const r=focusRule(),v=$("audio").value;if(v)r.audio=v==="true";else delete r.audio;};
["rx","ry","rw","rh"].forEach((v,i)=>{$(v).onchange=()=>{focusRule().region[i]=Number($(v).value);overlay();};});
for(const key of ["start","end"]){$("set-"+key).onclick=()=>{focusRule()[key]=pnum(clip.currentTime||0);refreshRules();};}
function endDraw(){drawMode=null;drag=null;$("overlay").classList.remove("drawing");$("draw").classList.remove("active");$("draw-anchor").classList.remove("active");}
function beginDraw(mode){
 if(drawMode===mode){endDraw();return;}
 drawMode=mode;clip.pause();$("overlay").classList.add("drawing");$("draw").classList.toggle("active",mode==="region");$("draw-anchor").classList.toggle("active",mode==="anchor");status(t("drawReady"));
}
$("draw").onclick=()=>beginDraw("region");$("draw-anchor").onclick=()=>beginDraw("anchor");
$("clear-anchor").onclick=()=>{delete focusRule().anchor;delete focusRule().min_confidence;refreshRules();};
function point(ev){const b=$("overlay").getBoundingClientRect();return [Math.max(0,Math.min(1,(ev.clientX-b.left)/b.width)),Math.max(0,Math.min(1,(ev.clientY-b.top)/b.height))];}
function rect(p,q){return [pnum(Math.min(p[0],q[0])),pnum(Math.min(p[1],q[1])),pnum(Math.abs(p[0]-q[0])),pnum(Math.abs(p[1]-q[1]))];}
$("overlay").onpointerdown=(ev)=>{if(!drawMode)return;ev.preventDefault();drag=point(ev);ev.currentTarget.setPointerCapture(ev.pointerId);};
$("overlay").onpointermove=(ev)=>{if(drag&&drawMode)box($(drawMode==="anchor"?"anchor":"roi"),rect(drag,point(ev)));};
$("overlay").onpointerup=(ev)=>{
 if(!drag||!drawMode)return;
 const region=rect(drag,point(ev)),mode=drawMode;endDraw();
 if(Math.min(region[2],region[3])<(mode==="anchor"?.05:.03)){status(t("regionSmall"));overlay();return;}
 focusRule()[mode]=region;status(t("ready"));refreshRules();
};
$("overlay").onpointercancel=()=>{endDraw();overlay();};
function download(fname,value){
 const a=e("a");a.href=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)+"\n"],{type:"application/json"}));a.download=fname;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
$("export").onclick=()=>download("frameclause-contract.json",contract);
$("import").onchange=async(ev)=>{
 const f=ev.target.files[0];if(!f)return;
 try{if(f.size>262144)throw Error();const v=JSON.parse(await f.text());
  if(v.version!==1||!Array.isArray(v.rules)||v.rules.length>32||v.rules.some(r=>!r||typeof r.id!=="string"||(!Array.isArray(r.region)&&r.type!=="format")))throw Error();
  contract=v;selected=0;refreshRules();status(t("ready"));
 }catch(_){status(t("invalid"));}finally{ev.target.value="";}
};
$("download").onclick=()=>{if(job?.[source])download("frameclause-report.json",job.comparison?{candidate:job.candidate,baseline:job.baseline,comparison:job.comparison}:job[source]);};
function finding(f){
 const nd=e("article",undefined,"finding"),head=e("div",undefined,"row");
 head.append(e("strong",f.rule),e("small",t(f.status),"status-"+f.status));nd.append(head);
 nd.append(e("p",f.message));
 if(f.start!==null&&f.start!==undefined){
  const row=e("div",undefined,"row");row.append(e("time",clock(f.start)+(f.end>f.start?" – "+clock(f.end):"")));
  const b=e("button",t("jump"),"outline");b.type="button";b.onclick=()=>{inspected=f;jump(f.start);overlay();};row.append(b);nd.append(row);
 }
 for(const file of f.evidence||[]){
  const link=e("a");link.href="/evidence/"+job.id+"/"+source+"/"+encodeURIComponent(file);link.target="_blank";link.rel="noopener";const im=e("img");im.src=link.href;im.alt=f.rule;link.append(im);nd.append(link);
 }
 return nd;
}
function drawResults(){
 const fl=$("finding-list"),cl=$("comparison-list"),markers=$("timeline"),ruleFindings=job?.[source]?.findings||[];
 fl.replaceChildren();cl.replaceChildren();markers.querySelectorAll(".mark").forEach(x=>x.remove());
 if(!ruleFindings.length)fl.append(e("p",t("empty"),"empty"));else for(const f of ruleFindings)fl.append(finding(f));
 for(const r of job?.comparison?.rules||[]){
  const nd=e("article",undefined,"finding"),row=e("div",undefined,"row");
  row.append(e("strong",r.rule),e("small",t(r.change),"status-"+r.change));nd.append(row);
  nd.append(e("p",t("baseline")+" "+t(r.baseline)+"  ·  "+t("candidate")+" "+t(r.candidate)));cl.append(nd);
 }
 if(!cl.children.length)cl.append(e("p",t("empty"),"empty"));
 const len=info().duration||1;
 const marks=ruleFindings.filter(x=>x.status==="fail"&&x.start!==null&&x.start!==undefined);
 for(const f of marks){
  const b=e("button",undefined,"mark");b.type="button";b.style.left=100*f.start/len+"%";b.style.width=Math.max(.9,100*((f.end??f.start)-f.start)/len)+"%";
  b.title=f.rule+" "+clock(f.start);b.setAttribute("aria-label",b.title);
  b.onclick=(ev)=>{ev.stopPropagation();changeView("findings");inspected=f;jump(f.start);overlay();};markers.append(b);
 }
 $("timeline-info").textContent=marks.length?String(marks.length):"";
 $("scale").replaceChildren(...[0,.25,.5,.75,1].map(f=>e("span",clock(f*len).split(".")[0])));
 $("download").disabled=!job?.[source];
 $("badge").textContent=String(ruleFindings.filter(x=>x.status!=="pass").length);
}
async function req(path,args){
 const response=await fetch(path,args);
 const v=await response.json();
 if(!response.ok)throw Error(v.error||"Request failed.");return v;
}
$("run").onclick=async()=>{
 if(busy)return;busy=true;refreshRules();endDraw();status(t("startAnalysis"));
 try{
  const r=await req("/api/run",{method:"POST",headers:{"Content-Type":"application/json","X-FrameClause-Token":token},body:JSON.stringify(contract)});
  while(true){
   const j=await req("/api/job");
   if(j.id!==r.id)throw Error(t("badLink"));
   if(j.status==="error")throw Error(j.error);
   if(j.status==="done"){job=j;drawResults();changeView("findings");status(t("done"));break;}
   await new Promise(resolve=>setTimeout(resolve,350));
  }
 }catch(err){status(err.message);}finally{busy=false;refreshRules();}
};
document.addEventListener("keydown",ev=>{if(ev.key==="Escape")endDraw();});
async function init(){
 syncLang(false);
 try{
  const s=await req("/api/session");token=s.token;videos=s.videos;contract=s.contract;
  $("base-btn").hidden=!videos.baseline;$("compare-tab").hidden=!videos.baseline;
  chooseSource("candidate",false);
  if(!contract.rules.length){
   const [w,h]=[info().width,info().height];let a=w,b=h;while(b){const c=a%b;a=b;b=c;}
   contract.rules.push({id:"delivery-format",type:"format",aspect:String(w/a)+":"+String(h/a),duration:pnum(info().duration),tolerance:.10,audio:info().audio});
  }
  changeView("rules");refreshRules();drawResults();status(t("ready"));
 }catch(err){status(t("badLink"));}
}
init();
