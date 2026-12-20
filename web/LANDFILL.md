# WinterGuard · Day 2 · Iteration 2.1

## Local visual acceptance

Install Node 24 LTS. Extract the source ZIP to a separate folder. From the directory containing web and physics run the following commands.

```sh
npm --prefix web ci
npm --prefix web run dev
```

Open http://localhost:5173/simulation-lab/landfill on this same machine. Follow the port printed by Vite if it differs. No Blender, cloud services, credentials or running backend are required to view this scene.

1. In Cutaway, follow the two well casings to the junction, header and blower. Check the separate condensate trap beneath Branch A. The header runs in front of Well B at a different Z. The crossing is not a second junction.
2. Follow the perforated drain above the liner into the sump and through suction, transfer pump, riser and storage tank. Orange identifies the liquid line. Selection highlights the chosen asset. No flow or sensor data is implied.
3. Click the pipe or machine itself, a label or the Selected asset list. Try Focus asset, drag to orbit, right-drag to pan and wheel to zoom. On touch use one finger for orbit and two for pan and pinch. Reset view restores framing. The camera stays within the front hemisphere to keep the cut face accessible.
4. Switch to Surface. Underground-only assets leave the list. The header and discharge riser still have exposed ends. Focusing those assets opens the cutaway. Use the list in narrow layouts where scene labels are hidden.
5. Open Replay for the Day 1 standalone inspector or Spatial lab for Iteration 2. These tools retain their own asset and scenario selection. A site selection never starts a calculation.

## Scene data and provenance

The frontend registry in `web/src/landfill/site.ts` defines 14 selectable assets with stable IDs, kind, network, model origin, size, visibility and nullable fixture key. World coordinates use metres, Y up, X across the section and positive Z toward the front. Position is a modelling anchor. Size is the nominal module scale, excluding ancillary hardware. For pipes change the absolute route in metres and the first size component for visible diameter. Keep the origin at the first route vertex. Edit connected endpoints together and review label anchors and drain bedding after layout changes. The station housing and its hardware belong to the same selectable assembly. The terrain, safety rails, liner, stone bed, forest and snow stakes are scene dressing.

The fixture supplies well-a, well-b, join, blower, trap-a, branch-a, branch-b and header. Gas endpoints follow the fixture. The displayed OD uses a 1.55 enlargement. All placements and elevations are synthetic. The exploded section shows Branch A below the snow line for inspection even though its engineering exposure remains exposed. Refer to the Phase 1 fixture for exposure, grade and length. The leachate system has six local IDs with null mappings. Its infiltration source denotes distributed collection. It never connects to the gas condensate trap. No site survey, telemetry, backend interface, physics, forecasting trigger or operational action is added.

`equipment.ts` generates swept elbows, gaskets, flanges, valve stems, screens, gauges, ribbed motors, housings, railings and other details in Three.js. Geometry is merged by material within each asset for picking. `Ground.tsx` builds the terraced cover, stratified faces, aggregate bedding and tree cards. The textures are generated locally with seed 210. To regenerate them in an environment with Python, NumPy and Pillow, run `python web/src/landfill/textures.py` from the project root. The generated images are included. No downloaded material packs or new runtime packages are required.

Limitations include a fixed section plane, stylized snow cover and aggregate, flat tree cards and approximate assembly clearances. The render is an interactive illustration. Visual acceptance against the supplied reference and hardware performance on the target laptop remain pending.

## Reproduce checks and browser evidence

Run these commands from the project root after installing the locked dependencies. Playwright's Chromium installation is only needed for browser automation.

```sh
python tools/check.py
cd web
npx playwright install chromium
npm run build
npm run test:e2e
npm run preview -- --host 127.0.0.1 --port 5175 --strictPort
```

In a second terminal at the project root run the following.

```sh
cd web
node tests/site-capture.mjs
```

Inspect web/test-results/site for screenshots and benchmark.json. The benchmark sends alternating wheel input over at least 6.5 seconds per viewport. It counts scene render callbacks during movement. The scene draws on demand and caches static shadows. Idle frame rates are intentionally excluded. The 390 px test resizes desktop Chromium and cannot establish real phone performance. Check the renderer string to distinguish software from hardware acceleration. Stop local servers with Ctrl+C.

## Portable build

If you downloaded the portable archive, extract it first and open a terminal beside preview-local.mjs and the dist folder. With Node 24 installed, run `node preview-local.mjs`. Use http://127.0.0.1:5173/simulation-lab/landfill exactly as printed. If that port is occupied use `node preview-local.mjs 5190` and follow the new URL. No npm install is needed in this archive. For a fresh source build use `npm --prefix web run build` and then `node web/preview-local.mjs` from the project root.

## Verification record

Production TypeScript/Vite build passed with a large bundle warning for the existing analytics and shared 3D dependencies. The lazy-loaded site module itself is 24.06 kB minified, 9.62 kB gzip. Local site textures total about 2.3 MiB. No new npm dependencies. The automated run passed all 12 frontend checks including the scene registry and navigation tests, and all 48 Phase 1 Python checks.

| Chromium SwiftShader | Drawing buffer | Camera frames | Elapsed | Render rate |
|---|---|---:|---:|---:|
| 1440 × 960 | 1440 × 699 | 7 | 7.077 s | 0.99 FPS |
| 390 × 844 | 390 × 270 | 19 | 6.500 s | 2.92 FPS |

Software rendering is too slow for fluid interaction. These short samples measure application render callbacks under synthetic zoom input. They do not measure GPU presentation or predict laptop results. The browser screenshot archive contains both section modes, unlabelled terrain, equipment focus, viewport checks and the raw benchmark JSON.
