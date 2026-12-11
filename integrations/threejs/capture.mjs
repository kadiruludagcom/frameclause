import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, realpath, rm, stat, writeFile } from 'node:fs/promises';
import { basename, dirname, join, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { validJointSample } from './rig-telemetry.mjs';

const here=dirname(fileURLToPath(import.meta.url));
const pngSignature=Buffer.from([137,80,78,71,13,10,26,10]);

class BrowserPipe {
  constructor(bin, profile, extra) {
    this.next=0;
    this.pending=new Map();
    this.buffer=Buffer.alloc(0);
    this.proc=spawn(bin,[
      '--headless','--no-first-run','--no-default-browser-check',
      '--disable-background-networking','--disable-extensions',
      '--disable-component-update','--disable-sync','--mute-audio',
      '--use-angle=swiftshader','--enable-unsafe-swiftshader',
      '--allow-file-access-from-files','--remote-debugging-pipe',
      `--user-data-dir=${profile}`,...extra,
    ],{stdio:['ignore','ignore','ignore','pipe','pipe']});
    this.sendPipe=this.proc.stdio[3];
    this.sendPipe.on('error',e=>this.rejectAll(e));
    this.proc.stdio[4].on('data',b=>this.accept(b));
    this.proc.on('error',e=>this.rejectAll(e));
    this.proc.on('exit',code=>this.rejectAll(new Error(`Chrome closed (exit ${code})`)));
  }
  rejectAll(reason){
    this.closed=true;
    for (const handler of this.pending.values()) handler.reject(reason);
    this.pending.clear();
  }
  accept(buf) {
    this.buffer=Buffer.concat([this.buffer,buf]);
    if (this.buffer.length > 24*1024*1024) {
      this.rejectAll(new Error('Chrome reply is too large'));
      this.proc.kill();
      return;
    }
    for(let i; (i=this.buffer.indexOf(0))>=0;) {
      const obj=JSON.parse(this.buffer.subarray(0,i).toString('utf8'));
      this.buffer=this.buffer.subarray(i+1);
      const handler=this.pending.get(obj.id);
      if (!handler) continue;
      this.pending.delete(obj.id);
      if(obj.error) handler.reject(new Error(obj.error.message));
      else handler.resolve(obj.result);
    }
  }
  call(method,params={},sessionId) {
    if(this.closed) return Promise.reject(new Error('Chrome pipe closed'));
    const id=++this.next;
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>{
        this.pending.delete(id);
        reject(new Error(`Timeout from Chrome: ${method}`));
      },20000);
      this.pending.set(id,{resolve:x=>{clearTimeout(timer);resolve(x)},reject:e=>{clearTimeout(timer);reject(e)}});
      this.sendPipe.write(JSON.stringify({id,method,params,...(sessionId?{sessionId}:{})})+'\0');
    });
  }
  async stop() {
    if(this.proc.exitCode!==null || this.proc.signalCode!==null) return;
    await new Promise(resolve=>{
      const timer=setTimeout(()=>{this.proc.kill('SIGKILL');resolve()},2000);
      this.proc.once('exit',()=>{clearTimeout(timer);resolve()});
      this.proc.kill();
    });
  }
}
function boundedInt(s,name,min,max){
  const n=Number(s);
  if(!Number.isInteger(n)||n<min||n>max) throw new Error(`${name} must be an integer from ${min} to ${max}`);
  return n;
}
function safeRegion(value) {
  return Array.isArray(value) && value.length===4 && value.every(Number.isFinite) &&
    value[0]>=0 && value[1]>=0 && value[2]>0 && value[3]>0 &&
    value[0]+value[2]<=1+1e-8 && value[1]+value[3]<=1+1e-8;
}
function union(rects) {
  const lowX=Math.max(0,Math.min(...rects.map(r=>r[0]))-.02);
  const lowY=Math.max(0,Math.min(...rects.map(r=>r[1]))-.02);
  const highX=Math.min(1,Math.max(...rects.map(r=>r[0]+r[2]))+.02);
  const highY=Math.min(1,Math.max(...rects.map(r=>r[1]+r[3]))+.02);
  return [lowX,lowY,highX-lowX,highY-lowY];
}
async function main(){
  const {values:v}=parseArgs({options:{
    out:{type:'string'},chrome:{type:'string'},scene:{type:'string'},
    fps:{type:'string',default:'12'},frames:{type:'string',default:'36'},
    variant:{type:'string',default:'move'},
    threshold:{type:'string',default:'0.003'},
    subject:{type:'string',multiple:true,default:[]},'rig-rules':{type:'string'},'no-sandbox':{type:'boolean'},
    help:{type:'boolean'},
  }});
  if(v.help){
    console.log('node capture.mjs --out NEW_DIR [--chrome /path/to/chrome] [--fps 12] [--frames 36] [--variant move|freeze] [--subject courier] [--scene local.html] [--rig-rules local.json]');
    return;
  }
  const chrome=v.chrome||process.env.CHROME_PATH;
  if(!chrome || !v.out)throw new Error('Provide --chrome (or CHROME_PATH) and --out; use --help');
  const fps=boundedInt(v.fps,'fps',2,24);
  const n=boundedInt(v.frames,'frames',5,300);
  if(n/fps<1.5 || n/fps>30) throw new Error('The capture must span 1.5–30 seconds');
  const threshold=Number(v.threshold);
  if(!Number.isFinite(threshold)||threshold<.001||threshold>.5)throw new Error('threshold must be between 0.001 and 0.5');
  if(!['move','freeze'].includes(v.variant))throw new Error('variant must be move or freeze');
  const subjects=v.subject.length?v.subject:['courier','signal'];
  if(subjects.length>8 || new Set(subjects).size!==subjects.length || subjects.some(s=>!/^[A-Za-z0-9][A-Za-z0-9_-]{0,28}$/.test(s)))throw new Error('Use 1–8 unique ASCII subject IDs');
  let rigRules;
  if(v['rig-rules']){
    const path=await realpath(v['rig-rules']);
    const st=await stat(path);
    if(!st.isFile()||st.size>128*1024)throw new Error('rig-rules must be a local JSON file under 128 KiB');
    rigRules=JSON.parse(await readFile(path,'utf8'));
    if(!Array.isArray(rigRules)||rigRules.length===0||rigRules.length>32)throw new Error('rig-rules must contain a JSON array of 1 to 32 rule objects');
    if(rigRules.some(r=>!r||Array.isArray(r)||typeof r!=='object'))throw new Error('Invalid rig rule');
  }
  const page=await realpath(v.scene||join(here,'fixture','index.html'));
  if(!['.html','.htm'].some(ext=>page.endsWith(ext)) || !(await stat(page)).isFile())throw new Error('scene must be a trusted local HTML file');
  const dest=resolve(v.out);
  await mkdir(dest,{recursive:false});
  const pictureDir=join(dest,'frames'); await mkdir(pictureDir);
  const profile=await mkdtemp(join(tmpdir(),'frameclause-three-'));
  const browser=new BrowserPipe(chrome,profile,v['no-sandbox']?['--no-sandbox']:[]);
  try {
    const {targetId}=await browser.call('Target.createTarget',{url:'about:blank'});
    const {sessionId}=await browser.call('Target.attachToTarget',{targetId,flatten:true});
    const pageURL=pathToFileURL(page);
    pageURL.searchParams.set('variant',v.variant);
    const nav=await browser.call('Page.navigate',{url:pageURL.toString()},sessionId);
    if(nav.errorText)throw new Error(nav.errorText);
    const evalScript=async expression=>{
      const {result,exceptionDetails}=await browser.call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true},sessionId);
      if(exceptionDetails)throw new Error(result.description||exceptionDetails.text);
      return result.value;
    };
    const deadline=Date.now()+12000;
    while(await evalScript('typeof window.frameClauseRender')!=='function'){
      if(Date.now()>deadline)throw new Error('Missing frameClauseRender(t) in local scene');
      await new Promise(r=>setTimeout(r,150));
    }
    const trajectory=[], rigSamples=[]; let width,height, jointNames;
    for(let i=0;i<n;i++){
      const t=i/fps;
      const data=await evalScript(`window.frameClauseRender(${JSON.stringify(t)})`);
      if(data==null || typeof data.png!=='string'||!data.png.startsWith('data:image/png;base64,'))throw new Error('Scene hook returned no PNG');
      const png=Buffer.from(data.png.slice(22),'base64');
      if(png.length<33 || png.length>16*1024*1024 || !png.subarray(0,8).equals(pngSignature))throw new Error('Scene hook returned invalid PNG');
      const w=png.readUInt32BE(16),h=png.readUInt32BE(20);
      if(w<16||h<16||w>4096||h>4096||w%2||h%2)throw new Error('Use a fixed canvas with even dimensions from 16px to 4096px');
      if(i===0){width=w;height=h;}
      if(w!==width||h!==height)throw new Error('Canvas size changed in mid-capture');
      const regions=Object.fromEntries(subjects.map(name=>{
        const r=data.regions?.[name];
        if(!safeRegion(r))throw new Error(`${name} lacks a valid projection at frame ${i}; split the shot or correct staging`);
        return [name,r];
      }));
      trajectory.push({frame:i,time:t,regions});
      if(rigRules){
        if(!validJointSample(data.joints))throw new Error(`Invalid or missing joint positions at frame ${i}`);
        const names=Object.keys(data.joints).sort().join(',');
        if(i===0)jointNames=names;
        if(names!==jointNames)throw new Error(`Joint set changed at frame ${i}`);
        rigSamples.push({time:t,joints:data.joints});
      }
      await writeFile(join(pictureDir,`frame-${String(i).padStart(6,'0')}.png`),png,{flag:'wx'});
    }
    const manifest={
      version:1,sample_fps:fps,analysis_width:384,
      delivery:{width,height,fps,duration:n/fps,audio:false},
      shots:[{id:'three-shot',start:0,end:n/fps,
        subjects:subjects.map(id=>({id,expect:'move',region:union(trajectory.map(x=>x.regions[id])),threshold,min_duration:1}))}],
    };
    await writeFile(join(dest,'timeline.json'),JSON.stringify({version:1,scene:basename(page),fps,frames:n,width,height,trajectory},null,2)+'\n',{flag:'wx'});
    await writeFile(join(dest,'shots.json'),JSON.stringify(manifest,null,2)+'\n',{flag:'wx'});
    if(rigRules)await writeFile(join(dest,'rig.json'),JSON.stringify({
      version:1,units:'m',up_axis:'y',samples:rigSamples,rules:rigRules,
    },null,2)+'\n',{flag:'wx'});
    console.log(JSON.stringify({frames:n,fps,width,height,subjects,manifest:join(dest,'shots.json'),...(rigRules?{rig:join(dest,'rig.json')}:{})}));
  } finally {
    await browser.stop();
    await rm(profile,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e.message);process.exitCode=1;});
