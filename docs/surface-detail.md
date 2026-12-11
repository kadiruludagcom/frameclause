# Add surface detail in Blender or Three.js

Use this for a flat wall, stone, or other simple material that needs subtle grain. Choose the object and slot yourself or have the production agent identify them from the scene. Run the command only on trusted local Blender projects; Blender is not sandboxed. No images are downloaded or created. This is a source material edit, not sharpening on a rendered MP4.

```sh
frameclause surface-detail draft.blend --plan surface.json --out surface-preview --dry-run --json
frameclause surface-detail draft.blend --plan surface.json --out surface-pass --json
```

```json
{
  "version": 1,
  "targets": [
    {
      "object": "Facade",
      "slot": 0,
      "expected_material": "Limestone",
      "scale": 26,
      "strength": 0.25,
      "distance": 0.008,
      "color_variation": 0.11
    }
  ]
}
```

In Blender, the first command validates targets without saving a scene. The second copies each selected material, applies object-space procedural noise to bump, and optionally blends two subtle variations of an unconnected base color. It assigns the copy only to the named object slot. It does not alter topology, UVs, displacement, roughness or other objects sharing the same material. Existing connected normals, animated materials and material names that do not match the plan are refused. Set `color_variation` to zero to leave an existing base-color link alone.

The result is a new `surface.blend` and a JSON receipt. The original is hash-checked and the new scene is reopened to verify the assignments. Keep original linked assets available. Scale is relative to local object coordinates; judge the result at the actual camera distance and in motion. Render a short candidate and use [visual review](delivery-review.md) to check texture stability. Use the [pixel gate](manual.md#check-delivery-quality-before-releasing) for export loss relative to an approved master of the **same** look. Neither test can choose a historically correct material, generate a new human mesh, or judge artistic quality.


## Three.js WebGL

The [surface plan schema](../contracts/surface-detail-v1.schema.json) is shared by both adapters. Three.js works on an already-loaded scene with a UV-mapped mesh and a named MeshStandardMaterial or MeshPhysicalMaterial. Use slot 0 for a single material or a material-group index for a mesh with multiple materials.

```js
import * as THREE from "three";
import {applySurfaceDetail} from "./frameclause/integrations/threejs/surface-detail.mjs";

const preview = applySurfaceDetail(THREE, scene, plan, {dryRun: true});
console.log(preview.report);
const edit = applySurfaceDetail(THREE, scene, plan);
try {
  // Render and capture with your existing Three.js pipeline.
} finally {
  edit.restore();
}
```

The adapter validates all targets before assigning anything. It clones only selected materials, creates tiled and mipmapped linear data textures, and applies height through Three.js bump mapping. The optional tint uses the original material color. Original materials and geometry remain unchanged; restore the live scene and dispose the generated maps when you finish. It does not save a scene or edit a model on disk. Existing bump, normal and displacement maps are refused; a color map can be retained only with zero color variation. No replacement is attempted for custom shaders.

The two engines interpret the bounded controls in their own coordinate systems. Blender uses object-space noise. Three.js uses the existing UVs (`scale / 8` texture repeats) and a combined bump scale (`distance × strength`), so the same plan is **not** a promise of identical pixels. This adapter is verified with Three.js r187 and WebGL; other renderers can consume the plan as data but still need their own material implementation.

## Evidence from an existing export

No 3D renderer is needed to build a color review sheet from a video, an animated GIF, or a numbered PNG render.

```sh
frameclause visual-review render.mp4 --out video-review
frameclause visual-review render.gif --out gif-review
frameclause visual-review frames --sequence-fps 24 --out frame-review
```

GIF evidence follows its encoded frame delays, and transparent GIF/PNG pixels are composited on a neutral background for sampling. These reports help review visible detail and stability. They do not infer editable materials from pixels or automatically repair old GIFs.
