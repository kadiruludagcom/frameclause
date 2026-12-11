import { Vector3 } from 'three';

const validName = /^[A-Za-z][A-Za-z0-9_-]{0,39}$/;
const reserved = new Set(['prototype','constructor','__proto__']);

/**
 * Sample world-space positions from Box3-independent Three.js objects/bones.
 * Pass {pelvis: pelvisBone, foot_l: leftFootBone, ...}. The caller sets
 * the animation to the requested presentation timestamp before sampling.
 * metersPerUnit explicitly converts scene units to metres, Y up.
 */
export function collectJointPositions(objects, metersPerUnit = 1) {
  if (!Number.isFinite(metersPerUnit) || metersPerUnit <= 0 || metersPerUnit > 10000) {
    throw new Error('metersPerUnit must be positive and finite');
  }
  const samples = {};
  for (const [name, obj] of Object.entries(objects)) {
    if (!validName.test(name) || reserved.has(name) || obj?.isObject3D !== true) {
      throw new Error(`Invalid Three.js joint binding: ${name}`);
    }
    const xyz = obj.getWorldPosition(new Vector3()).multiplyScalar(metersPerUnit).toArray();
    if (!xyz.every(Number.isFinite)) throw new Error(`Non-finite joint: ${name}`);
    samples[name] = xyz;
  }
  if (Object.keys(samples).length === 0) throw new Error('No joints selected');
  return samples;
}

export function validJointSample(joints) {
  if (!joints || Array.isArray(joints) || typeof joints !== 'object') return false;
  const entries=Object.entries(joints);
  return entries.length>0 && entries.length<=64 &&
    entries.every(([k,v]) => validName.test(k) && !reserved.has(k) &&
      Array.isArray(v) && v.length===3 && v.every(x=>Number.isFinite(x)));
}
