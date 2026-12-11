import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";
import {applySurfaceDetail,validateSurfacePlan} from "./surface-detail.mjs";

const make = () => {
  const scene = new THREE.Scene(), g = new THREE.BoxGeometry(), m = new THREE.MeshStandardMaterial({color:0xa3744f});
  m.name = "Limestone";
  const mesh = new THREE.Mesh(g,m), shared = new THREE.Mesh(g,m);
  mesh.name = "Target"; shared.name = "Shared"; scene.add(mesh, shared);
  const row = {object:mesh.name, slot:0, expected_material:m.name, scale:26, strength:.25, distance:.008,
    color_variation:.11};
  return {scene,g,m,mesh,shared,row,plan:{version:1,targets:[row]}};
};

test("pinned Three.js clones the target, leaves shared materials untouched, and restores", () => {
  assert.equal(THREE.REVISION,"187");
  const {scene,m,mesh,shared,plan} = make();
  const dry = applySurfaceDetail(THREE,scene,plan,{dryRun:true});
  assert.equal(dry.report.decision,"planned");
  assert.equal(mesh.material,m);
  const repair = applySurfaceDetail(THREE,scene,plan);
  const modified = mesh.material;
  assert.notEqual(modified,m); assert.equal(shared.material,m); assert.equal(m.bumpMap,null); assert.equal(m.map,null);
  assert.equal(modified.bumpScale,.002);
  assert.equal(modified.bumpMap.image.data.length,128*128*4);
  assert.equal(modified.bumpMap.repeat.x,3.25);
  assert.equal(modified.bumpMap.colorSpace,THREE.NoColorSpace);
  assert.equal(modified.map.colorSpace,THREE.NoColorSpace);
  assert.ok(modified.bumpMap.image.data.some(x=>x<64));
  let disposed = 0;
  modified.bumpMap.addEventListener("dispose", () => disposed++);
  modified.map.addEventListener("dispose", () => disposed++);
  assert.equal(repair.restore(),1); assert.equal(mesh.material,m);
  assert.equal(repair.restore(),0); assert.equal(disposed,2);
});

test("rejects overlapping plan rows, nonfinite values and expected-material mismatch without partial edits", () => {
  const {scene,m,mesh,row,shared} = make();
  assert.throws(() => validateSurfacePlan({version:1,targets:[row,row]}), /listed more than once/);
  assert.throws(() => validateSurfacePlan({version:1,targets:[{...row,distance:Infinity}]}), /limits/);
  assert.throws(() => validateSurfacePlan({version:1,targets:[{...row,object:"Bad\nName"}]}), /name/);
  assert.throws(() => applySurfaceDetail(THREE,scene,{version:1,targets:[row,{...row,
    object:shared.name,expected_material:"Wrong"}]}), /supported/);
  assert.equal(mesh.material,m);
  assert.equal(shared.material,m);
});

test("requires usable UV and refuses existing normal and custom shader changes", () => {
  const {scene,g,m,plan} = make();
  const uv = g.getAttribute("uv");
  g.deleteAttribute("uv");
  assert.throws(()=>applySurfaceDetail(THREE,scene,plan), /matching UV/);
  g.setAttribute("uv",uv);
  m.normalMap = new THREE.Texture();
  assert.throws(()=>applySurfaceDetail(THREE,scene,plan), /Existing material maps/);
  m.normalMap = null;
  m.onBeforeCompile = () => {};
  assert.throws(()=>applySurfaceDetail(THREE,scene,plan), /unmodified material/);
});

test("array slots are separately cloned and restore preserves external changes to other slots", () => {
  const {scene,mesh,m,row} = make(), other = new THREE.MeshStandardMaterial();
  other.name = "Paint";
  const original = [m,other];
  mesh.material = original;
  const r = applySurfaceDetail(THREE,scene,{version:1,targets:[row]});
  assert.equal(original[0],m);
  assert.notEqual(mesh.material[0],m);
  assert.equal(mesh.material[1],other);
  const changed = new THREE.MeshStandardMaterial();
  mesh.material[1] = changed;
  r.restore();
  assert.equal(mesh.material[0],m);
  assert.equal(mesh.material[1],changed);
});
