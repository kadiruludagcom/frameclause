/**
 * Apply a bounded RC8 surface plan to a Three.js WebGL scene.
 *
 * The scene owner supplies the already-loaded root. No file access, texture
 * downloads, shader patching, application callbacks, or geometry edits occur.
 */
const FIELDS = ["object", "slot", "expected_material", "scale", "strength", "distance", "color_variation"];
const SIDE = 128;
function exact(value, keys) {
  return value !== null && typeof value === "object" && !Array.isArray(value) &&
    Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
}
function name(value) {
  return typeof value === "string" && Array.from(value).length >= 1 &&
    Array.from(value).length <= 128 && !/[^\P{C} ]|[^\P{Z} ]/u.test(value);
}
function bounded(value, min, max) {
  return Number.isFinite(value) && value >= min && value <= max;
}
export function validateSurfacePlan(plan) {
  if (!exact(plan, ["version", "targets"]) || plan.version !== 1 ||
      !Array.isArray(plan.targets) || plan.targets.length < 1 || plan.targets.length > 24)
    throw new TypeError("Expected surface plan version 1 with 1–24 explicit slots.");
  const seen = new Set();
  return plan.targets.map(row => {
    if (!exact(row, FIELDS) || !name(row.object) || !name(row.expected_material) ||
        !Number.isInteger(row.slot) || row.slot < 0 || row.slot > 255 ||
        !bounded(row.scale, 2, 100) || !bounded(row.strength, .01, .6) ||
        !bounded(row.distance, .0001, .025) || !bounded(row.color_variation, 0, .2))
      throw new TypeError("Invalid target name, slot, or surface limits.");
    const key = JSON.stringify([row.object, row.slot]);
    if (seen.has(key)) throw new TypeError("Surface slot is listed more than once.");
    seen.add(key);
    return Object.fromEntries(FIELDS.map(field => [field, row[field]]));
  });
}

function hash(x, y) {
  let n = Math.imul(x + 1, 374761393) ^ Math.imul(y + 1, 668265263);
  n = Math.imul(n ^ (n >>> 13), 1274126177);
  return ((n ^ (n >>> 16)) >>> 0) / 4294967295;
}
function noise(x, y, grid) {
  const i = Math.floor(x), j = Math.floor(y);
  const s = x - i, t = y - j;
  const u = s * s * (3 - 2 * s), v = t * t * (3 - 2 * t);
  const a = hash(i % grid, j % grid), b = hash((i + 1) % grid, j % grid);
  const c = hash(i % grid, (j + 1) % grid), d = hash((i + 1) % grid, (j + 1) % grid);
  return (a + (b - a) * u) * (1 - v) + (c + (d - c) * u) * v;
}
function makeTexture(THREE, repeats, variation = 0) {
  const bytes = new Uint8Array(SIDE * SIDE * 4);
  for (let y = 0; y < SIDE; y++) for (let x = 0; x < SIDE; x++) {
    const px = (x + .5) / SIDE, py = (y + .5) / SIDE;
    const shade = .62 * noise(px * 8, py * 8, 8) + .38 * noise(px * 16, py * 16, 16);
    const value = variation ? (1 + variation * (2 * shade - 1)) / (1 + variation) : shade;
    const i = 4 * (y * SIDE + x);
    bytes[i] = bytes[i + 1] = bytes[i + 2] = Math.round(value * 255);
    bytes[i + 3] = 255;
  }
  const texture = new THREE.DataTexture(bytes, SIDE, SIDE, THREE.RGBAFormat);
  texture.name = variation ? "FrameClause diffuse tint (linear)" : "FrameClause height (linear)";
  texture.colorSpace = THREE.NoColorSpace;
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.repeat.set(repeats, repeats);
  texture.minFilter = THREE.LinearMipmapLinearFilter;
  texture.magFilter = THREE.LinearFilter;
  texture.generateMipmaps = true;
  texture.needsUpdate = true;
  return texture;
}

function targetFor(THREE, named, row) {
  const matches = named.get(row.object) ?? [];
  const mesh = matches[0];
  if (matches.length !== 1 || !mesh?.isMesh)
    throw new Error(`Expected one named mesh: ${row.object}.`);
  const uv = mesh.geometry?.getAttribute("uv"), position = mesh.geometry?.getAttribute("position");
  if (!uv || !position || uv.itemSize !== 2 || uv.count !== position.count || uv.count < 3)
    throw new Error(`Surface needs a matching UV attribute: ${row.object}.`);
  const materials = mesh.material;
  const material = Array.isArray(materials) ? materials[row.slot] : row.slot === 0 ? materials : undefined;
  if (!material || material.name !== row.expected_material || !(
      material.type === "MeshStandardMaterial" || material.type === "MeshPhysicalMaterial"
    ) || material.onBeforeCompile !== THREE.Material.prototype.onBeforeCompile)
    throw new Error(`Expected a supported, unmodified material at ${row.object}[${row.slot}].`);
  if (Array.isArray(materials) && !mesh.geometry.groups.some(group =>
      group.materialIndex === row.slot && group.count > 0))
    throw new Error(`Surface slot is not assigned to a geometry group: ${row.object}[${row.slot}].`);
  if (material.bumpMap || material.normalMap || material.displacementMap || (row.color_variation && material.map))
    throw new Error(`Existing material maps would need review: ${material.name}.`);
  return {mesh, material, row};
}

export function applySurfaceDetail(THREE, root, plan, {dryRun = false} = {}) {
  if (!root?.isObject3D) throw new TypeError("Expected a Three.js scene or object root.");
  if (typeof dryRun !== "boolean") throw new TypeError("dryRun must be a boolean.");
  const rows = validateSurfacePlan(plan);
  const named = new Map(rows.map(row => [row.object, []]));
  root.traverse(object => named.get(object.name)?.push(object));
  const targets = rows.map(row => targetFor(THREE, named, row));
  const report = {schema:1, renderer:"three-webgl", decision:dryRun ? "planned" : "applied",
    targets:rows.map(row => ({...row, uv_repeat:row.scale / 8, bump_scale:row.distance * row.strength}))};
  if (dryRun) return {report, restore:() => 0};
  const state = new Map(), created = [];
  const dispose = () => {
    for (let i = created.length - 1; i >= 0; i--) created[i].dispose();
  };
  try {
    for (const {mesh, material, row} of targets) {
      const replacement = material.clone();
      created.push(replacement);
      replacement.name = `${material.name} · FrameClause detail`;
      replacement.bumpMap = makeTexture(THREE, row.scale / 8);
      created.push(replacement.bumpMap);
      replacement.bumpScale = row.distance * row.strength;
      if (row.color_variation) {
        replacement.map = makeTexture(THREE, row.scale / 8, row.color_variation);
        created.push(replacement.map);
        replacement.color.multiplyScalar(1 + row.color_variation);
      }
      if (!state.has(mesh)) {
        state.set(mesh, {original:mesh.material,
          replacement:Array.isArray(mesh.material) ? mesh.material.slice() : null, slots:new Map()});
      }
      const item = state.get(mesh);
      item.slots.set(row.slot, replacement);
      if (Array.isArray(item.replacement)) item.replacement[row.slot] = replacement;
      else item.replacement = replacement;
    }
  } catch (err) {
    dispose();
    throw err;
  }
  for (const [mesh, item] of state) mesh.material = item.replacement;
  let restored = false;
  return {report, restore() {
    if (restored) return 0;
    restored = true;
    let count = 0;
    for (const [mesh, item] of state) {
      if (mesh.material !== item.replacement) continue;
      if (Array.isArray(item.replacement)) {
        // Preserve later edits to unrelated slots.
        const current = mesh.material.slice();
        for (const [slot, replacement] of item.slots)
          if (current[slot] === replacement) current[slot] = item.original[slot];
        mesh.material = current.every((material, i) => material === item.original[i]) ? item.original : current;
      } else mesh.material = item.original;
      count++;
    }
    dispose();
    return count;
  }};
}
