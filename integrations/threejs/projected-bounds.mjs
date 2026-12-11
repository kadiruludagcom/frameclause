import { Box3, Vector3 } from 'three';

/**
 * Upper-left-origin [x, y, width, height], based on a world bounding box.
 * Uses only the camera frustum; this deliberately does not infer occlusion.
 * A partially cropped bound is clipped; a missing / behind-camera bound is null.
 */
export function projectedBounds(object, camera) {
  camera.updateWorldMatrix(true, false);
  object.updateWorldMatrix(true, true);
  const box = new Box3().setFromObject(object, true);
  if (box.isEmpty()) return null;
  const points = [];
  for (const x of [box.min.x, box.max.x])
    for (const y of [box.min.y, box.max.y])
      for (const z of [box.min.z, box.max.z]) {
        const p = new Vector3(x, y, z);
        const view = p.clone().applyMatrix4(camera.matrixWorldInverse);
        // Do not synthesize a rectangle for geometry straddling the near plane.
        if (-view.z <= camera.near || -view.z >= camera.far) return null;
        p.project(camera);
        if (![p.x, p.y, p.z].every(Number.isFinite)) return null;
        points.push([.5*(p.x+1), .5*(1-p.y)]);
      }
  const pixels = points.map(p => p[0]);
  const lines = points.map(p => p[1]);
  const x0 = Math.max(0, Math.min(...pixels));
  const y0 = Math.max(0, Math.min(...lines));
  const x1 = Math.min(1, Math.max(...pixels));
  const y1 = Math.min(1, Math.max(...lines));
  return x1 > x0 && y1 > y0 ? [x0, y0, x1-x0, y1-y0] : null;
}
