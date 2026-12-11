# İstiklal, 2008: before and after

The two panels show the same camera and time window from separate renders of a 3D reconstruction. Neither panel is archival footage. The comparison is cropped to the left sidewalk and pauses on frame 11 (0.46 s at 24 fps). The dashed guide stays at the same screen coordinate. Circles identify the same pedestrian; the 16 cm label is the measured world-space route edit, not a distance measured from the image.

| Measure | Before | After |
| --- | --- | --- |
| Pedestrian spacing at approximately 0.47 s | One pair missed the configured proxy clearance by approximately 15 cm | No remaining failure under the same rule |
| Route change | Original path | One walker moved sideways by 16 cm, within the permitted lane |

Clearance was measured using conservative upright bounds derived from the animated meshes. This flags a possible close pass; it is not a pixel-level diagnosis of body parts intersecting. The camera and original audio were kept. The revised video passed the configured opening movement, tram alignment, reference-crop and audio checks. Those checks do not certify the entire animation.

Only the comparison preview is included. Production assets, production prompts and raw reports are not part of the repository. Use the [synthetic fixture](verification-rc6.md) to run the same class of route repair locally.
