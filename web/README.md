# WinterGuard Simulation Lab · Day 1

This standalone host mounts the reusable Branch A pipe inspector at `/simulation-lab`. Playback is synthetic. The facility fixture supplies the asset ID, pipe diameters, elevation profile and low-point station. The inspection shell straightens the local profile to expose the bore. The water display accounts for the profile when showing the low-point pool.

## Open it on your laptop

1. Install Node.js 24 LTS from [nodejs.org](https://nodejs.org/). Open a terminal in this feature checkout, the directory that contains `web` and `physics`. Run `node --version` and `npm --version`.
2. Run `npm --prefix web ci`. This installs the tested versions in the local lockfile.
3. Run `npm --prefix web run dev`. Open [the lab](http://localhost:5173/simulation-lab) in Chrome. The generated GLB is included in the source checkout, so this step needs only Node.js and a browser.
4. Drag to orbit, right-drag or use two fingers to pan, and scroll or pinch to zoom. Choose an inspection view, select a scenario checkpoint and press Play. The readings, highlights and chart cursor use the corresponding recorded snapshot.

## Regenerate or inspect the Blender source

Install [Blender 4.3](https://www.blender.org/download/releases/4-3/) if you want to regenerate the model. No manual modelling is required.

1. In the repository root, run the command below. If your terminal cannot find `blender`, substitute the path to your installed Blender executable.
2. Open `web/assets-local/branch-a.blend` in Blender, then use the Outliner to select an individual pipe shell, flange or repeated fastener. Press the numeric keypad period key to frame the selection. Switch to Material Preview with Z, then M.
3. Reload the Lab to see the rebuilt `web/public/models/branch-a.glb`.

```sh
blender --background --factory-startup --python-exit-code 1 --python web/src/digital-twin/assets/blender/export_assets.py -- --blend web/assets-local/branch-a.blend
```

Blender writes procedural geometry and PBR materials to GLB. Three.js adds procedural surface grain and lights the scene using locally generated studio reflections. Day 1 uses no external texture downloads. Shared meshes and GPU instancing keep the repetitive hardware small.

## Test and measure

Run these commands from the repository root. The Playwright download is local and optional if you supply the full path to an installed Chromium with `WG_CHROMIUM`.

```sh
npm --prefix web exec -- playwright install chromium
npm --prefix web run build
npm --prefix web run test:e2e
npm --prefix web run preview -- --host 127.0.0.1 --port 5174
```

In a second terminal, run `npm --prefix web run test:performance`. It opens the production build, captures the three desktop views and the mobile cutaway, and measures consecutive WebGL render starts over a 6.5-second playback interval in each viewport. Results are written to `web/test-results/day1/performance.json`. Record the renderer, viewport and backing-buffer size with the median and 95th-percentile frame times. The displayed load time includes model and scene initialization plus the render-readiness reporting delay. Software renderers use a lower backing resolution during playback. Paused inspection and hardware rendering retain the regular device-pixel-ratio cap.

For a laptop GPU run, set `WG_HEADED=1` in the second terminal and leave `WG_SOFTWARE_GL` unset. On macOS or Linux, use `WG_HEADED=1 npm --prefix web run test:performance`. On PowerShell, run `$env:WG_HEADED="1"` followed by `npm --prefix web run test:performance`. Check the reported renderer to confirm which GPU or software renderer Chrome selected. The mobile result uses browser viewport and touch emulation. For physical phone measurements, use the phone browser's own performance tools.

## Embedding and team conventions

Import `PipeInspector`, `PipeAsset` and `ScenarioProvider` from `web/src/digital-twin`. The component owns local scenario state and scene resources. The host owns navigation, the authenticated session and selected asset. Pass a provider that returns a non-empty, chronological scenario run for the selected asset. The synthetic provider implements Branch A. The `onRenderReady` callback exposes renderer, draw calls and triangle count to the host.

The proposed conventions for the operator-panel developer are React with TypeScript, Vite, npm with a single checked-in lockfile for the shared app, host-owned navigation with `/simulation-lab` reserved for this feature, and shared colour, spacing, typography and status tokens. The initial tokens are in `web/src/shared/tokens.css`. The team still needs to confirm these conventions across its branches.

## Engineering boundaries

The accepted observation fields follow Phase 1 observation v1. The mock outlet pressure and ice mass belong to a lab-only frame. Unknown values remain unavailable and zero flow is a valid reading. Tracers and spatial ice shape are illustrative. A synthetic checkpoint can carry a restricted-state label; the renderer cannot infer hydraulic obstruction from ice. There is no gateway into operational forecasts, incidents, equipment or sign-off.

The next milestones retain scenarios for baseline, targeted and seeded-random intervention, uniform heating, insulation, additional sensors, suction equipment and hypothetical new pipelines. Comparative engineering outputs remain unavailable until the relevant model or explicitly identified fixture supplies them.

## Day 1 verification

- Local branch `feature/3d-digital-twin`, based on Phase 1 `0f681e6`. The implementation and runbook are under `web/`; backend and contracts were outside the diff. Rollback is removal of this frontend work from the feature branch.
- Blender 4.3.2 produced a 403,120-byte GLB, with identical SHA-256 on consecutive exports. TypeScript and the Vite production build passed. Vite reports large JavaScript chunks for the chart and 3D libraries.
- Phase 1 checks passed **48/48**. Chromium Playwright checks passed **4/4**, covering the production asset and view controls, synthetic playback and isolation, the mobile layout and the no-WebGL fallback.
- Browser evidence includes the desktop cutaway, transparent view, cross-section and mobile cutaway. Chromium 156 headless with SwiftShader recorded **3.1 rendered FPS** at a 1440×940 desktop viewport and **11.8 rendered FPS** at a 390×844 emulated mobile viewport. Playback used backing buffers of 658×241 and 222×134, respectively. This Cloud run did not have a hardware GPU or a physical mobile device. Paused inspection renders at the regular resolution.

## Day 1 · Iteration 2 · Spatial lab

From the extracted project root with Node 24, run these commands.

```sh
npm --prefix web ci
npm --prefix web run dev
```

Open http://localhost:5173/simulation-lab/spatial on that computer. Use the port Vite prints if 5173 is taken. No Blender installation is needed for playback. Replay opens the original inspector.

1. The lab initially shows the 180-minute restriction. Press Reset, select 240× and Play for a one-minute tour. Pause and step through a minute at a time. Select Cooling & pooling for unfrozen liquid or Heating unavailable to examine a failed intervention.
2. Drag the station slider, click the elevation strip or the distance chart, or jump to peak occupancy. Switch History to open area and click the plot to seek. The distance button switches the station readout to feet. The chart remains in SI.
3. Choose Gas temperature or Pressure. Rotate the cutaway, then switch to Cross-section. On slower hardware select Low for scalar slices and fewer particles. Missing values are unavailable.
4. Open Advanced configuration. Export JSON first. Change one input and leave the field, or edit the entire JSON. Valid edits rerun after 200 ms. Use Run Simulation to repeat, Import JSON to reload, or Reset to Defaults. Import only your own synthetic data. Inputs remain in browser memory until reload.
5. For methods, input units, limitations and measured results see [ENGINEERING.md](ENGINEERING.md).

### Reproduce the verification

From the project root, with Python available, run the following. The Playwright install downloads Chromium on your laptop.

```sh
python tools/check.py
cd web
npx playwright install chromium
npm run build
npm run test:e2e
npm run preview -- --host 127.0.0.1 --port 5175 --strictPort
```

Leave preview running. In another terminal at the project root, run the following. Keep the laptop powered and close other GPU-intensive apps. The second command saves PNGs and benchmark.json under web/test-results/spatial. Inspect the renderer string before comparing frame rates. The final optional command requires ffmpeg on PATH.

```sh
cd web
node tests/capture.mjs
node tests/record.mjs
```

Stop the local server with Ctrl+C. No preview service, cloud account, or backend connection is required.

## Day 2 · Iteration 2.1

Open [the landfill](http://localhost:5173/simulation-lab/landfill) using the same development server. See [the site runbook](LANDFILL.md) for visual acceptance, synthetic mapping boundaries and benchmark commands.

## Day 2 · Iteration 2.2

See [the network inspection guide](NETWORK.md) for the current landfill, synchronized Day 1 inspection, synthetic provider fields, portable build and reproduction commands. The older 2.1 note describes the previous site.
