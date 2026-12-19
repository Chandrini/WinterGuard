# 2.3A — approved four-well composition, proposed topology only

**Do not register West or Central, create edges, assign readings or enable four-well flow in 2.2.** Both are proposed topology extensions requiring explicit backend and frontend coordination. The current synthetic network still has two wells, two branches and one header. This document is not an executable fixture.

## Placement specification

Illustrative Three.js metres, Y up, positive Z toward the viewer. All use the [same well mesh](../../web/public/assets/vector-2.3a/well-a.glb) at unit scale and identity rotation. Origins are ground-level anchors, not the centres of the exported bounds. In Blender, map site coordinates \( (x,y,z) \) to \( (x,-z,y) \); the glTF is already Y up.

| West to east | Anchor XYZ (m) | Gas connection XYZ (m) | Mapping |
|---|---|---|---|
| West | (-11.80, 0, 0.43) | (-11.80, -1.05, 0.43) | Proposal only; no assigned ID |
| Well A | (-7.00, 0, 0.43) | (-7.00, -1.55, 0.43) | Existing `well-a` |
| Central | (1.00, 0, 0.43) | (1.00, -1.55, 0.43) | Proposal only; no assigned ID |
| Well B | (10.00, 0, 0.43) | (10.00, -0.55, 0.43) | Existing `well-b` |

- **West:** a review-only feeder from its connection to the present upstream end of Branch A. Its illustrative outside diameter is 0.49104 m. A connection at a source node is not an approved manifold design. Have the model owner decide whether a separate junction is needed.
- **Central:** casing terminates the proposed gas connection at the existing `join` axis. Confirm fitting clearance, port arrangement and whether a separate edge is required. Never reuse `join` as a well ID.
- Keep `well-a` → `branch-a` → `join`, `well-b` → `branch-b` → `join`, and `join` → `header` → `blower` unchanged. The header passes in front of Well B without connecting there. The original sag control and `trap-a` stay at (-3, -2.55, 0.43). The condensate path to collection remains separate from all leachate lines.

## Before any topology work

1. Backend and domain owners approve IDs, edge directions, units, dimensions, well contributions, pressure boundaries, condensation/drain assumptions, sector ownership and monitoring. Do not derive operational quantities from the render.
2. Agree on a synchronized provider snapshot and rules for missing signals, reverse, sealed and stopped cases. Do not duplicate existing branch readings or assign synthetic readings to new wells without explicit modelling approval.
3. Coordinate changes to the current two-arm transfer assumption, sample mapping, picking, label anchors, camera focus and inspection. Validate old fixtures and the proposed network separately. This requires a separate reviewed task, not the asset swap.

For the original two-well view, hide collection D in the four-well Blender study. No extra well models or feeder GLB were exported.
