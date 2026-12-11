# Hand and foot contact against moving objects

FrameClause checks declared interactions between world-space locators exported by the renderer. Use a sole point (not an ankle pivot) for planted feet and a palm or finger contact point for a grasp. Set `start` and `end` to the intended contact interval in seconds. This avoids penalizing intentional releases, airborne poses, or a hand reaching toward a handle before it touches.

- **Point contact:** set `joint` to the hand/foot locator and `target` to the actual moving contact point on a handle, prop, or floor. Separation is the 3D distance between those points. Drift and optional relative speed compare their world-frame offset, so a point correctly attached to a moving handle passes.
- **Oriented surface contact:** add two `surface_axes` locators parented to the platform. From the target origin, the first points along its tangent and the second supplies the other tangent. Cross them in that order so the resulting normal points out of the surface (usually toward the actor). Both the tangents and the normal follow the platform. This tests above-surface separation, below-surface penetration, in-plane drift, and optional speed in the platform's local frame. Distances are in meters. Use `max_penetration_m` to specify allowed compression; default 0.015 m.
- `max_gap_m` and `max_drift_m` are mandatory. Set `max_gap_s` if the trace is sampled at less than 8 Hz (default 0.125 seconds). Optional `max_speed_mps` checks changes in the relative position and is not the actor's world velocity.
- Example clean trace: the foot stays planted as a platform translates, rises, and turns; a grip follows a translating and rotating point. In the broken trace one sample lifts the sole 0.18 m and slips 0.32 m; the next pushes it 0.10 m through the platform. The finger loses its handle by 0.17 m. The report returns time intervals per metric and per declared contact.
- A surface is an infinite plane, not a finite mesh; it cannot detect a foot standing past the edge unless a point-target rule provides a second bounded check. This is not a force, friction, grip stability, collision-mesh, or gravity solver. Use the independent `ballistic` rig rule on authored free-flight intervals; this tool measures observable attachment and contact distances, not the cause. It requires evaluated renderer XYZ data; it cannot infer 3D contact from MP4.

## Check grip orientation

A hand can stay at the right position while facing backward. To also check
orientation, provide `surface_axes` on the independently authored prop contact
frame, and `joint_axes` on the animated palm. Each pair is two landmark positions,
not raw vectors; the other frame origin is `target` or `joint` respectively.

```json
{
  "id": "palm-on-rim",
  "type": "support_contact",
  "joint": "palm",
  "target": "rim",
  "surface_axes": ["rim_u", "rim_v"],
  "joint_axes": ["palm_u", "palm_v"],
  "normal_alignment": "opposed",
  "max_normal_error_deg": 30,
  "max_twist_error_deg": 40,
  "start": 17,
  "end": 20,
  "max_gap_m": 0.02,
  "max_drift_m": 0.025
}
```

Both normals use the ordered axes and the right-hand cross product.
`normal_alignment` states whether the normals should point in the same or opposite
direction. Optional twist compares the palm's first axis projected onto the
prop plane against the prop's first axis, regardless of normal alignment. Missing,
collinear, or twist-degenerate frames cannot pass. These measurements do not
certify finger contact, mesh intersection, or a natural elbow pose. Use rig
checks and visual close-ups for those.
