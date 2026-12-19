# WinterGuard 2.3B | Local review

This frontend uses the two-well synthetic fixture. The four-well view is a static design study. Neither mode constitutes operational forecasting, a measurement, a validated engineering prediction, or incident closure evidence.

## Run the local build

Extract the portable ZIP, open a terminal in the folder containing preview-local.mjs and use Node 24.

```sh
node preview-local.mjs
```

Open http://127.0.0.1:5173/simulation-lab/landfill on that same machine. Stop with Ctrl+C. The server listens on loopback only. No Blender, AWS, npm install or external assets are needed with the portable build.

For source development use the existing lockfile in web with Node 24. Run npm ci only in a fresh checkout where registry access is authorized.

```sh
cd web
npm ci
npm run build
node preview-local.mjs
```

1. Start at minute 180. Select Labels to see the scene unobstructed. Compare Surface and Cutaway, then pick the transfer pump and Focus asset. Orbit, zoom and reset. Choose Branch A in the asset list to expose its bore.
2. Scrub backward to minute zero, then play forward. Inspect the low point with the station slider. Switch among gas flow, wall temperature, gauge pressure, velocity, ice, liquid and risk. Check Reverse, Stopped, Sealed and Missing data. Return to Cold snap.
3. At minute 180, open Detailed Inspection and step forward through heating. Observe changing liquid and ice profiles until minute 240. Return to the network and confirm station and time. Spatial lab and Replay remain independently accessible.
4. Open Four-well preview from the site. Select West and Central. No timeline, readings, forecasts, flow, simulated deposits or risk colours appear. Return to two wells to resume the previous selection, camera, scenario, display, station, clock and speed. A previously paused clock remains paused. A resized viewport preserves relative zoom. Exit detailed inspection before entering the concept.

## Resource and geometry decisions

The approved commit d764ce8865cd86a492b2a07804f9a27b8c59189e is a direct child of a088a64f284a65da2e632728351f830a7bb54987. See docs/assets/vector-2.3a-manifest.md in the source tree. All nine resources are unchanged. The six models are local Y-up metres placed at the existing pivots once. Display dimensions in the registry are nominal. Detailed bounds include accessories. Shared well buffers have independent selection materials. Each GLB replaces its procedural root after loading. A failure keeps that root procedural. Terrain colour, snow and vegetation load independently with their original image fallbacks. Both crossed planes use the same quarter of the spruce atlas per tree. Original fir UVs return on atlas failure.

Only the site display paths in layout.ts and equipment.ts change. The solver, registry, interpolation inputs, station arrays and fixture do not. Header particles and fittings follow the same adjusted render path. The visible gas OD of 0.49104 m is exaggerated. Branch A's physical OD remains 0.22 m. The sag at horizontal 4 m is distinct from the displayed arc station near 4.12 m.

### Measured alignment

The GLBs have no semantic port nodes. The offline verifier welds mesh vertices at 0.01 mm precision and checks connected component bounds. The browser suite checks rendered centreline coordinates against those features. Dimensions below are illustrative metres. Acceptance limits of 5 mm for axis offsets and 20 mm for unrelated crossing clearances are visual checks only.

| Feature | Prior display | Integrated display |
|---|---|---|
| Header passing Well B | Separation 0.35, radii 0.24552 and 0.21, overlap 0.10552 | Header Z 1.20, separation 0.77, body gap 0.31448. Conservative flange gap 0.77 − 0.3633696 − 0.3256 = 0.0810304 |
| Pump suction along X | Axis Y/Z −9.57 / 0.76, radial error 0.07616, endpoint 0.98 past mouth | Mouth (−12.52, −9.54, 0.69), zero centre error, short sleeve |
| Pump discharge along Y | X/Z −13.50 / 0.76, projected axis error 0.07616, bend below mouth | Mouth (−13.53, −8.70, 0.69), zero centre error, short sleeve. Horizontal centre Y −8.56, roof underside −8.36, gap ≥0.0377 including bands |
| Branches and trap | Casings X −7 and 10, Z 0.43. Trap at (−3, −2.55, 0.43) | Unchanged casing axes. Smoothed low point enters the neck with 0.118 radius. No leachate connection |
| Blower | Horizontal stub from X 13.07 to 14.39 at Y 1.05 and Z −1.3 | Header end X 14 lies within stub, zero transverse error |
| Tank and sump | No designated ports | Tank endpoint 1.2 from axis, inside shell. Drain ends 0.57 inside east inner wall. Suction begins 1.22 inside west inner wall. Wall crossings represent penetrations |

No fabrication tolerances, holes, flange bolt compatibility or hydraulic fit are certified. The compact discharge bend and casing intersections are schematic. Sump liquid and gauge faces are decorative. This is a local connection check, not a whole-plant collision analysis.

## Embedding one twin

The public export in web/src/digital-twin/index.ts is the same DigitalTwin component the standalone host loads lazily. Integration requires the existing React, React DOM, Three, Fiber and Drei singletons, CSS tokens, Vite public assets and worker support. Serve public/assets/vector-2.3a, public/models and public/site at the application root for the current standalone paths. Reconcile dependency versions in a separate integration review. The independent operator branch has not been edited. The test harness in tests/embed.html is development-only.

```tsx
import {DigitalTwin, type DigitalTwinProps} from './digital-twin'

export function TwinRoute(props: DigitalTwinProps) {
  return <DigitalTwin {...props} />
}
```

| Input or event | Contract |
|---|---|
| No props | On-demand isolated two-well exploration, local worker, Cold snap |
| selectedAssetId | Existing scene ID, explicit asset takes precedence. Unknown IDs show unavailable |
| selectedIncidentId, resolveIncident | Host supplies an opaque incident key and resolves it to an existing scene ID when no explicit asset is supplied. No incident fetch or inferred mapping |
| scenario | Cold snap, Reverse, Stopped, Sealed or Missing data |
| playback | Object with timestampS in elapsed simulation seconds, playing boolean and positive speed multiplier. The UI reports whole snapshots. Use 60, 240 or 480 for matching presets |
| provider | Stable NetworkProvider with abortable load(signal) returning SpatialRun and synchronous scenario(base, name) returning Network. Supply the same two-arm topology, station grid, units, timeline and missing-data semantics. Keep the adapter identity stable until the data source changes |
| onAssetSelect, onScenarioChange, onPlaybackChange | Selection, scenario and snapshot playback notifications. Input changes synchronize local state. The twin owns animation between host commands. Avoid a second clock or writing host commands during concept review |
| onNavigate | Host return destination monitor or incident and optional incident key. No router, authentication or operator application dependency |

The host owns authorization, incident evidence, safe navigation and all operational policy. Only inject synthetic simulation data here. Keep measured evidence in the operator workflow. No forecast trigger, command, acknowledgement or recovery mutation is exported. Layout-only keys stay outside the adapter and asset callbacks. No changes to shared contracts are proposed in this branch.

## Verification

From the source tree with the locked tools and a compatible Chromium installed, run the following. The optional offline GLB audit uses existing NumPy, SciPy and Pillow. The recording script also needs ffmpeg.

```sh
python tools/check.py
cd web
python tests/vector-assets.py
npm run build
npm run test:e2e
npm run test:e2e -- tests/spatial.spec.ts --repeat-each=2
node preview-local.mjs
```

In a second terminal in web, point WG_CHROMIUM at your Chrome or Chromium executable if Playwright has no local browser. For hardware testing, enable browser graphics acceleration, check chrome://gpu and run on the laptop with a visible desktop.

```sh
export WG_CHROMIUM=/usr/bin/chromium
unset WG_SOFTWARE_GL
WG_HEADED=1 WG_REQUIRE_HARDWARE=1 WG_EVIDENCE_DIR=test-results/gpu node tests/network-capture.mjs
node tests/vector-capture.mjs
node tests/network-record.mjs
```

In Windows PowerShell use the following for a standard Chrome installation.

```powershell
$env:WG_CHROMIUM = "C:\Program Files\Google\Chrome\Application\chrome.exe"
$env:WG_SOFTWARE_GL = "0"
$env:WG_HEADED = "1"
$env:WG_REQUIRE_HARDWARE = "1"
$env:WG_EVIDENCE_DIR = "test-results/gpu"
node tests/network-capture.mjs
```

Record browser version, GPU and power mode. Compare benchmark.json against the same script run on a separately extracted 2.2 portable build at the same URL, with a different output directory. Use the same viewport, monitor scaling and power mode for both. Check the renderer string manually. The hardware guard rejects software and unrecognized renderers. It cannot certify a physical GPU. Each 10 s window counts main-scene submissions after warmup, independently of SVG updates. JS heap excludes GPU memory. The 390 px run emulates viewport size only. Software rendering uses the existing reduced playback resolution. For low sample counts repeat runs before making performance decisions.

## Review boundary

2.3C can refine Vector pipe surfaces, fasteners and fittings, followed by dynamic deposit, flow and field rendering. Preserve the Day 1 inspector and shared timeline. Before any 2.4 topology work, obtain backend and domain approval of West and Central IDs, manifold and junction arrangement, connection clearances, pressure boundaries, contributions, sectors, missing-signal handling and an updated transfer model. Agree on the host adapter, incident mapping, dependency versions and recovery evidence separation with the operator developer. Hardware results and human visual acceptance remain outstanding. Roll back locally by using the unchanged 2.2 baseline in a separate checkout. No engineering data migration is needed.

### Local measurements from the 2.3B review

Chromium 156.0.8078.79, ANGLE Vulkan SwiftShader, two CPU cores, one 10-second replay window per size and version. Both used the same capture sequence and feature branch fixture. The baseline came from the 2.2 runtime before the integration. The 2.3B render had 42 draw calls and 339,036 triangles versus 36 and 332,584. The geometry count rose from 48 to 51. Both reported seven textures. These counts describe a main scene pass.

| Viewport and buffer | Version | Frames | Main FPS | Mean interval ms | SVG updates/s | JS heap MiB |
|---|---|---:|---:|---:|---:|---:|
| 1440 × 970, 897 × 460 | 2.2 | 8 | 0.80 | 1250 | 2.90 | 52.64 |
| 1440 × 970, 897 × 460 | 2.3B | 7 | 0.70 | 1429 | 2.70 | 55.58 |
| 390 × 844, 304 × 210 | 2.2 | 14 | 1.40 | 714 | 6.60 | 53.42 |
| 390 × 844, 304 × 210 | 2.3B | 12 | 1.20 | 834 | 5.30 | 57.10 |

This cloud renderer was visibly slow. A one- or two-frame difference in these small samples cannot establish a hardware regression rate. A separate Chromium launch without forced software still reported SwiftShader and failed the hardware-only gate. Hardware acceptance is pending.
