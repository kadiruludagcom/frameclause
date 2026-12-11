import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Bone } from 'three';
import { collectJointPositions, validJointSample } from './rig-telemetry.mjs';

test('real Three.js Bones are sampled in world space and converted to metres',()=>{
  const pelvis=new Bone(), knee=new Bone(), foot=new Bone();
  pelvis.add(knee); knee.add(foot);
  pelvis.position.set(20,120,-40); knee.position.y=-60; foot.position.y=-60;
  assert.deepEqual(collectJointPositions({pelvis,foot_l:foot},.01),
                   {pelvis:[.2,1.2,-.4],foot_l:[.2,0,-.4]});
  pelvis.position.x=52;
  assert.deepEqual(collectJointPositions({foot_l:foot},.01),{foot_l:[.52,0,-.4]});
});

test('missing or invalid joint coordinates are rejected',()=>{
  assert.equal(validJointSample({foot_l:[0,0,0]}),true);
  assert.equal(validJointSample({foot_l:[0,NaN,0]}),false);
  assert.equal(validJointSample({}),false);
  assert.throws(()=>collectJointPositions({foot_l:null}));
});
