import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';

const [baseline, candidate, evidence] = process.argv.slice(2);
if (!evidence) {
  console.error('node verify.mjs FREEZE_CAPTURE MOVE_CAPTURE COMPARE_JSON');
  process.exit(2);
}
const load = async p => JSON.parse(await readFile(p,'utf8'));
const [a,b,result] = await Promise.all([load(baseline+'/timeline.json'),load(candidate+'/timeline.json'),load(evidence)]);
assert.equal(a.frames,36);
assert.equal(b.frames,a.frames);
assert.equal(a.fps,12);
assert.equal(b.width,480);
assert.equal(b.height,320);
for(let i=0;i<a.frames;i++){
  assert.equal(a.trajectory[i].time,i/12);
  assert.equal(a.trajectory[i].time,b.trajectory[i].time);
  assert.deepEqual(a.trajectory[0].regions.courier,a.trajectory[i].regions.courier);
}
assert.notDeepEqual(a.trajectory[0].regions.signal,a.trajectory[25].regions.signal);
assert.notDeepEqual(b.trajectory[0].regions.courier,b.trajectory[25].regions.courier);
const byName=Object.fromEntries(result.rules.map(r=>[r.rule,r]));
assert.equal(result.candidate_exit_code,0);
assert.equal(byName.delivery.change,'unchanged_pass');
assert.equal(byName['three-shot/courier'].change,'fixed');
assert.equal(byName['three-shot/courier'].baseline,'fail');
assert.equal(byName['three-shot/courier'].candidate,'pass');
const interval=byName['three-shot/courier'].baseline_intervals[0];
assert.equal(interval.start,0);
assert.ok(Math.abs(interval.end-2.917)<.1);
assert.equal(byName['three-shot/signal'].change,'unchanged_pass');
console.log('Verified: only the courier froze, and the fixed rendering passed.');
