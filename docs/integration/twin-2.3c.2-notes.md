# Digital twin 2.3C.2: physical pipe profile (opt-in)

Base: `twin-2.3d-p0` (c03153e, tree 3bb6b365…), which already contains `feature/digital-twin-2.3c` @332cf3f.
2.3C.2 extends 2.3D; it does not re-implement the 2.3D enhanced renderer, phase cross-section, overfill flag,
marker rail or storyline.

## What changed

| Item | Implementation | Where |
|---|---|---|
| Switch | Detailed inspection gets a fourth view, **Physical profile · 2.3C.2 preview**, offered only in the enhanced renderer. `?pipe=profile` opens it by default. Without the query the verified straightened window stays the default. `?twin=legacy` never shows it. | `vector/mode.ts`, `spatial/Lab.tsx` |
| Profile, sag, stations | TS port of `stationMap` (Vector 2.3C.1). Authored Branch A profile (x 0/4/8 m, y 1/0/1 m), developed length 2√17 m, knots exact, cell centres from the solver grid, bisector miter at the sag. The same anchored map is used for the shell, phase solids, marks, pin, locator and picking (inverse). | `vector/profile.ts` |
| Local frame | Planar route: tangent per reach, in-plane normal = gravity-up projected perpendicular to the tangent. Gravity-up camera; no flattened reach. Half-section cut plane z = 0 facing the camera. | `profile.ts`, `ProfileView.tsx` |
| Shell | `cutShell` port, 180° retained (exact half-section), physical ID 200 mm / OD 220 mm at true scale, render rings at every cell edge plus the knot. `surfaceKind` tones exterior, interior and cut lips. | `profile.ts` |
| Hardware | `service-flange.glb` at identity scale, only at the two 2.3B procedural flange seats, mapped by station identity (same reach, same fraction) to s = 1.8866 m and 6.3597 m. Half-sectioned by the same cut plane. Illustrative, not surveyed. No neck collar or fusion seam in this view (no supported seat). | `seatStations`, `Flanges` |
| Phase geometry | One constant partition per numerical cell, split at the knot. Bottom ice, liquid and annular wall ice are swept half-solids built from the same `section()` result as the 2.3D cross-section. Gas is never drawn as a solid; an open-gas tint appears only for pressure, gas temperature or velocity. | `phaseMesh` |
| Gas marks | `ribbons` port (24 marks, 24 Hz throttle, scale 2). Bounds are horizontal slabs rebuilt from the current phase partition each frame; any slab touched by a conflict, sealed, unknown, closed or zero-gas cell is invalid. Marks are seeded only in connected, same-sign, finite, above-deadband runs and advanced by τ = ∫ds/|v| against the shared timeline (`visual`). No second clock: pause freezes, seek reconstructs, reverse reverses the trajectory. | `gasBounds`, `openRuns`, `marks` |
| Scalars | Wall temperature colours the wall only; pressure, gas temperature and velocity colour open gas only. Uses the Replay legend range and the 2.3B ramp. | `Shell`, `Phases` |
| Flags | Conflict (Severe min 180, cell 61): red translucent band, no geometry, no passage, solver unchanged. Sealed override: closure plug, inventory unknown. Missing data: grey band, nothing substituted, no marks. Stopped: known zero, no marks. | `ProfileView.tsx` |
| Locator | DOM SVG of the full profile (vertical ×2 in the locator only), pin, flagged cells, click-to-pin. | `Locator` |
| Preview server | `preview-local.mjs` now also serves `assets/vector-2.3c.1/*.glb`. Before this, the portable preview fell back to procedural flanges (pre-existing 2.3D gap). | `web/preview-local.mjs` |

Unchanged: solver, model, provider and `NetworkProvider` interface, `DigitalTwin` export and props, network view,
in-place view, four-well preview, spatial lab, Replay, backend, contracts, dashboard, dependencies.

## Decisions to review

* 180° retained sector instead of the 234° default, so the phase cut faces lie exactly on the shell lips.
* Liquid and ice surfaces use the projected (normal-section) basis, as the guide specifies. On the 25 % slope a
  true free surface would be horizontal; the solver gives normal-section depth only, so nothing else is drawn.
* Constant cell partitions produce visible steps. Continuous reconstruction was not attempted (guide: "initially").
* Marks are horizontal-frame ribbons whose vertices follow the sloped slab bounds, as in the reference helper.
* 0.02 m/s visual deadband is a display assumption, not a numerical threshold.

## Gates still open (not silently resolved)

1. Invert vs centreline datum: ordinates used as authored.
2. Severe 109.06 %: flagged, not drawn. Solver limitation remains.
3. Full 3D per-phase conservation at knots, ends and irregular surfaces: only analytic section areas are verified,
   not mesh volumes. Points on the sag miter plane sit at r / cos(14.04°) from the knot by construction.
4. No physical sensor coordinates: no 3D pins.
5. Trail clipping at arbitrary camera angles: marks sit 2 mm in front of the cut plane; depth-tested but not
   verified for every orbit.
6–7. Restriction localization and four-well topology: unchanged.
8. Hardware GPU, Windows and mobile devices: not measured. All numbers are SwiftShader in a Linux sandbox.

## Rollback

Remove `?pipe=profile` (or choose another view) to return to the verified window. Reverting the 2.3C.2 patch
restores 2.3D exactly; no data or contract migration.
