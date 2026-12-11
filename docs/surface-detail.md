# Add detail to a Blender surface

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

The first command validates targets without saving a scene. The second copies each selected material, applies object-space procedural noise to bump, and optionally blends two subtle variations of an unconnected base color. It assigns the copy only to the named object slot. It does not alter topology, UVs, displacement, roughness or other objects sharing the same material. Existing connected normals, animated materials and material names that do not match the plan are refused. Set `color_variation` to zero to leave an existing base-color link alone.

The result is a new `surface.blend` and a JSON receipt. The original is hash-checked and the new scene is reopened to verify the assignments. Keep original linked assets available. Scale is relative to local object coordinates; judge the result at the actual camera distance and in motion. Render a short candidate and use [visual review](delivery-review.md) to check texture stability. Use the [pixel gate](manual.md#check-delivery-quality-before-releasing) for export loss relative to an approved master of the **same** look. Neither test can choose a historically correct material, generate a new human mesh, or judge artistic quality.
