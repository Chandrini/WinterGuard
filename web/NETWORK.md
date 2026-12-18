# WinterGuard · Day 2 · Iteration 2.2

## Run the portable build

Extract the entire portable ZIP. Install Node.js 24 LTS if needed. Open a terminal in the folder containing preview-local.mjs and dist. Run the command below and keep it running.

```sh
node preview-local.mjs
```

Open http://127.0.0.1:5173/simulation-lab/landfill on that computer. If the port is occupied, use `node preview-local.mjs 5190` and follow the printed link. Ctrl+C stops it. The server binds to loopback. The portable build does not need npm, Blender, a backend account or any external texture downloads.

## Manual acceptance

1. The saved inspection point is Branch A, station 4.12 m, minute 180. Choose Cutaway, drag Network time to zero and press Play. At 240× the four-hour scenario takes one minute. The speed button cycles 240×, 480× and 60×. Dragging the timeline pauses playback. The negative ambient condition is imposed at the start.
2. Observe gas movement from both arms into the header. Try Pipe focus to dim the section. Compare the seven overlays, each with its own scale. Flow mode adds warning colours to the signed gas-flow field. Operational risk shows the mock severity distribution separately. These risk colours have no operational meaning.
3. At minute 180 select the Branch A label. The front wall opens in place. Click the peak button to select the worst station or move the station slider. The light ring marks the current station. Compare the condensate trap under the sag, the independent secondary warning upstream and the neighboring connected pipes. Overview or Reset view restores the site camera.
4. Open Detailed Inspection. Verify the asset ID, timestamp and station. Select Cross-section and History. Resume to see delivered heat and drainage reduce ice after minute 180. Back to network returns with the same timeline. Changing views during playback does not pause time, so loading time can advance the timestamp. Pause first to compare a single frame.
5. Test Reverse, Stopped, Sealed and Missing data. Sealed closes Branch A while the other arm can still feed the header. Missing fields show Unavailable. Use the asset list on narrow screens. Select the pump or tank to view its mapping and available context.
6. Replay and Spatial lab remain independent Day 1 routes. Use Open Detailed Inspection inside Landfill to keep the network clock. The lab is isolated. There are no submissions, weather declarations, equipment commands, validated recovery decisions or incident closures.

## Build from source and repeat the checks

From the extracted source root run the following with Node 24 and Python installed.

```sh
npm --prefix web ci
npm --prefix web run dev
```

Visit the Vite URL with /simulation-lab/landfill appended. Stop Vite before the production checks below. Chromium installation is needed only for Playwright. FFmpeg on PATH is needed only for the recording.

```sh
python tools/check.py
cd web
npx playwright install chromium
npm run build
npm run test:e2e
node preview-local.mjs
```

In a second terminal from the project root run the following. Keep the browser workload isolated for performance comparisons.

```sh
cd web
node tests/network-capture.mjs
node tests/network-record.mjs
```

The output is under web/test-results/network. The first script records both viewport sizes during playback. The second captures actual Chromium compositor frames, timestamps them and encodes a variable-cadence recording in a 24 fps MP4. Encoded frame rate does not represent render speed.

## Frontend integration proposal

These are private frontend interfaces, separate from the protected observation contract. See web/src/landfill/network.ts and web/src/digital-twin/spatial/model.ts. Replace the adapter prop at the Landfill boundary. Load a synchronized scenario bundle in load(signal), respect aborts, and expose the selected cached network via scenario(base,name). The shipped adapter obtains Branch A's existing Day 1 solver result once in the existing worker. Opening detail injects the selected run and timeline directly into Replay. Only the detailed view mounts the full pipe renderer.

| Field group | Required interpretation |
|---|---|
| Geometry and identity | Asset.id is stable. backendId is nullable. position and route are illustrative metres with Y up. ends references directed nodes. Keep the existing two-arm join and downstream header for this renderer. Never infer authorization from asset selection. |
| Time | All series share the base clock, one timestamp per snapshot, 60 s intervals in the demo. Normalize gaps and resample externally before binding. UI state owns step, visual clock, playback speed, selection, pinned station and scenario. |
| PipeSeries.run | SpatialRun v1, existing fixture profile, ID, OD, centre stations in m and signed flow in m³/h. Supply Float64Array station values for wall and gas °C, gauge Pa, velocity m/s, liquid depth m, ice and liquid kg/cell, open m², occupied fraction, heat W and the radius and deposit heights in m. Supply delivered Wh and drainage kg where available. |
| Display values | icePercent is ice-only volumetric occupancy for each cell. The occupied bore includes water. Severity is a separate supplied 0–100 display score. limits contains warning, elevated and critical boundaries. The mock uses 30, 60 and 85. These are illustrative thresholds, not probability or operational limits. |
| Motion | travel is cumulative absolute visual displacement in scene metres for each edge. The renderer applies sign separately. Tracers share a junction crossing timestamp. Their position before and after it comes from the two edge travel histories. Zero, non-finite or sealed paths suppress movement. Supply consistent signed directions over each scenario interval. |
| Context | observations[assetId][step] can supply state, levelM, fault, forecast, timeToCriticalS, proposal, recovery and comparison strings or numbers as typed. intervention[step] is descriptive. Unsupported decisions stay unavailable. No prediction or ranking is computed here. |
| Missing or untrusted data | Convert missing numeric input to NaN internally, retaining finite zero. Preserve provenance and unit conversions in the adapter. Supply all expected arrays at the correct length. Missing network coverage requires explicit unavailable samples. Validate external schema, freshness, data classification and permissions before binding. |

## Rendering and limitations

- Cold snap uses unchanged Branch A reduced-order results. The two other profiles use deterministic dry illustrative fields, a fixed 82 m³/h Branch B stream and a header display sum. Pressure and velocity on those assets are authored examples. They are not a coupled hydraulic solution. Fault scenarios override synthetic fields for visual checks. The risk peaks are independently authored Gaussian profiles. Heating text describes the preset action window. Branch A can retain deposits away from the centre after heating. No sensor, CFD, prediction accuracy or recovery claim is implied.
- The inspection scene uses the existing exploded layout. Gas display OD is 1.55 × 1.44 times fixture OD. The solver still uses 0.20 m ID and 0.22 m OD. Normalized station maps engineering arc length into the displayed curve. The cutaway is a partial cylinder with sampled three-dimensional ice and liquid surfaces. It simplifies local slopes. It is not a mesh for fabrication.
- SVG arrows and in-place tracer dots follow the projected 3D routes. They are schematic overlays, so they can appear over hardware at an oblique camera angle. Particle count does not encode mass. The current transfer logic is specific to this converging topology and the reversible demonstration. Arbitrary loops and transient flow splitting are outside this milestone.
- Detailed ice uses deterministic object-space noise within the sampled envelope. Particle phase accumulates over previous snapshot transit times. The shader is still a visualization of a one-dimensional result. Coarse cells, very thin layers and software rendering can cause visible sampling artifacts. The scoped renderer uses on-demand 3D updates, shared projections, batched fittings, cached static shadows and reduced pixel ratio during software playback.
- No live backend connection or new numerical engine. The area owner must review provenance, valid ranges, permissions and data freshness before any real integration. See ENGINEERING.md for model assumptions and LANDFILL.md for the historical 2.1 registry.

## Performance evidence

Measured using Chromium ANGLE / SwiftShader (CPU rendering) on the portable production bundle. The 10-second playback window starts shortly after minute zero at 240×. The static lighting setup is reused. Counts come from the main scene's onAfterRender callback. An earlier diagnostic sampled the reflection pass and was discarded.

| Viewport | Playback buffer | Scene renders | Mean interval | SVG updates/s | Draw calls | JS heap |
|---|---|---:|---:|---:|---:|---:|
| 1440 × 970 | 897 × 460 | 19 (1.90/s) | 526.3 ms | 6.8 | 36 | 74.9 MiB |
| 390 × 844 | 304 × 210 | 31 (3.10/s) | 322.6 ms | 18.0 | 36 | 57.1 MiB |

The sampled main pass reported 332,584 triangles, 48 geometries and 7 textures. Counts exclude additional passes and DOM elements. Heap is a point sample, not peak, total process or GPU memory. Render interval is elapsed time divided by scene redraws, not GPU execution time. The SVG numbers count path updates rather than displayed frames. Playback redraws the 3D field on snapshot changes and interaction. Idle redraws are suppressed. No sustained 30 FPS claim is supported. The narrow result is a resized desktop viewport. Run the same script with hardware acceleration for laptop evidence.
