# Methane Frost: context for the next developer and their AI agent

Read this before changing anything. It says what this code is, how it works, what is real and what is pretend, and what to build next. Keep it up to date when you add to the project.

If your repo already has an `AGENTS.md`, merge this into it instead of overwriting it.

## What this is

A desktop web app for the AWS "Winter Hacks" 2026 student hackathon. It shows how winter freezing blocks landfill gas collection pipes and how a pipe-warming system could respond.

Problem: landfill gas is warm and full of water vapour. In cold weather the water condenses and freezes in the pipes, and ice blocks the gas.

The user picks a landfill on a globe, signs in as an operator, and sees a 3D landfill with gas pipes underground and above ground. They turn a pump on, watch gas flow through the pipes, and switch on four features to see how the system would react.

The four features (in `FEATURES` in `web/src/Simulation.jsx`):

| id | name | question it answers |
|---|---|---|
| `adaptive` | Adaptive automation | What if the planned action fails? It picks another. |
| `sensor` | Safe heating without a sensor | What if a sensor dies? Physics estimates the temperature and heating stays safe. |
| `cascade` | Freeze cascade prediction | What if one failure causes more? It shows which pipe freezes next and when. |
| `recovery` | False recovery detection | Warm pipes are not proof of recovery. It checks temperature, flow, pressure and water level. |

## Honest status: what is real and what is not

Be honest about this in anything you write or demo. Do not claim more than is true.

- **Physics is a screening model, not validated on a real landfill.** It computes pipe wall temperatures from saturated-gas cooling, thermal resistances (internal convection, insulation, external wind convection) and condensation. See `web/src/sim/physics.js`. No machine learning is used. The UI says "Simulated screening model. Not validated on a real landfill."
- **Computed:** pipe temperatures, heater levels, extra-flow plan, dead-sensor estimate, cascade times, temperature profile along each pipe, how much water condenses where, and how many of 40 sampled weather and flow cases put each pipe slice at or below 0 °C.
- **Scripted (not simulated):** which pipe fails in each feature, where the ice plug forms, and the flow, pressure and water readings in the false-recovery demo.
- **Layout choices for the demo:** where each water trap (low point) sits (`LOW_POINT` in `sim/engine.js`), the landfill shape, and the leachate pipe, pump and tank. Leachate is drawn but not simulated.
- **The operator login is fake.** `Login.jsx` accepts anything, including empty fields, and stores nothing. Never describe it as security. Real authentication must come from a backend.
- **Not built yet:** live sensor data (IoT Core / MQTT), sector operator alerts, human verification workflow, the Live Recovery Monitor line graph, incident history. The live weather and city search (Open-Meteo) could not be tested in the build environment because the network was blocked.
- **3D performance** was only tested on a machine with no GPU. Check it on a real laptop.
- **The backend (Lambda) has only been tested locally**, never on real AWS.

## Product direction (from the team)

- The main feature of the project is the **Live Recovery Monitor**: a **line graph** of observed readings (for example gas flow in m³/h) over time, with a dashed "illustrative normal baseline" and a marker where the operator recorded a corrective action. It answers "is the fix actually working?". Not built yet. Real recovery evidence should come from new sensor readings, not from a simulation result.
- The wider operator panel has six screens: Overview, My Workstation, Alert Centre, Incident Workspace, Live Recovery Monitor, Incident History. The hackathon priority is Alert Centre, Incident Workspace and Live Recovery Monitor. A teammate designs and builds those.
- A separate 3D digital twin (physics-based what-if simulation, using Blender, Three.js, React Three Fiber) is being built independently in the WinterGuard repo (`Chandrini/WinterGuard`). Do not duplicate it. This app's 3D scene is a simple demo view, not that digital twin. Both sides should share asset IDs, incident IDs and sensor data.
- **Human verification rules (do not break):** software must never close an incident by itself. A chart turning green, a pump reporting ON, the weather clearing, or a simulation predicting recovery is not recovery. The software stops at "ready for review" until an authorised human signs off. An acknowledgement is not a resolution.
- Do not invent universal temperature thresholds, alert limits, sensor readings or probabilities. Label synthetic data as synthetic.

## User flow

`landing` → `globe` (pick location) → `login` (fake operator login) → `sim` (3D simulation). From the simulation, "Edit pipes" opens `site` (pipe details form) and "Update simulation" returns. "Change location" returns to the globe. Page switching lives in `web/src/main.jsx` (a `page` state, no router yet).

## Tech and commands

React 19, Vite 8, three.js, globe.gl. Needs Node `^20.19.0 || >=22.12.0`.

```
cd web
npm install
npm run dev       # http://localhost:5173
npm run build     # output in web/dist
```

AWS Amplify Hosting: `amplify.yml` at the repo root (monorepo, app root `web`). See `README.md` for the steps.

## Files

```
web/src/
  main.jsx        app shell: page state, operator ID, passes props
  Landing.jsx     landing page
  Locate.jsx      globe location picker, weather fetch (Open-Meteo), city search
  Login.jsx       demo operator login (nothing checked)
  Site.jsx        pipe details form (size, insulation, lengths, flow, gas temperature)
  Simulation.jsx  simulation page: header, 3D stage, pump button, legend, feature switches, 8 reading cards
  Scene.jsx       React wrapper around the 3D world (one canvas, update() on changes)
  world3d.js      all three.js code: scenery, landfill, pipes, fluid shader, pumps, sensors, flare, condensate map, labels, marks
  colors.js       one continuous temperature colour scale used by 3D pipes, cards and legend
  api.js          runSimulation(): local model, or POST to VITE_API_URL
  sim/engine.js   network solver and the four feature scenarios
  sim/physics.js  heat and condensation physics
  styles.css      all styling and design tokens (CSS variables at the top)
```

## How the simulation works

- `scenario(inputs, feature, step, pumpOn = true)` in `sim/engine.js` returns `{ net, marks, text, warning, signals? }`.
  - `feature`: `null`, `"adaptive"`, `"sensor"`, `"cascade"` or `"recovery"`. `step`: `"problem"` or `"response"`.
  - `pumpOn` false means everything is empty: zero flow, wall temperature equals air temperature, text asks the user to turn the pump on.
  - `net` has 8 sections: branches `A B C D` (well to header) and header sections `H1..H4` (to the flare). Each: `{ id, kind, pipe, flow, tIn, length, heat, wall, tOut, temps[24], water[24], freeze[24], pool }`. `flow` is scfm, `heat` is W per metre, temperatures are °C.
  - `temps`, `water` (g/h per metre), `freeze` (share of sampled cases at or below 0 °C) are per slice along the pipe (`BINS = 24`).
  - `marks` tells the 3D view what to flag, for example `marks.C.heaterBroken`, `boost`, `crew`, `sensorDead`, `reading`, `marks.H2.plug`, `crew`, `marks.D.plugPartial`, `pump`, and `marks[id].badge` for cascade order.
- `Simulation.jsx` calls `runSimulation(...)` in a `useEffect` when inputs, feature, step or pump state change, and passes the result to `Scene`.
- `world3d.js` owns everything animated. React only calls `update({ net, marks, pumpOn })`. Fluid fills each pipe from the wells to the flare only while the pump is on; pipes are empty and glass-like otherwise.
- The condensate map (purple to pink on the landfill surface) is NOT a thermal map. It shows where water is forming and where it is likely to freeze. Colours of the pipes show wall temperature.
- `SAFE_C = 2` °C is the demo's "keep above" temperature used for colouring and text.

## Connecting a real backend

Set `VITE_API_URL` (API Gateway address, no trailing slash) and redeploy. The app then sends `POST /simulate` with `{ inputs, feature, step, pumpOn }` and expects the same shape `scenario()` returns. Enable CORS for the app's address.

A Lambda handler exists (`methane-frost-lambda`, handed over separately as a zip): `index.mjs` plus **copies** of `sim/engine.js` and `sim/physics.js`. If you change `engine.js`, `physics.js` or the `scenario()` contract here, copy the files into the Lambda, update `index.mjs` to pass any new fields, re-zip and retest. Otherwise the cloud and local results will differ.

Planned AWS services (region ap-south-1): IoT Core (MQTT), Lambda, DynamoDB, API Gateway, Amplify Hosting, Step Functions, S3, SNS, EventBridge Scheduler, CloudWatch, IAM. Only Amplify Hosting and the Lambda handler have been prepared. Do not create paid cloud resources without the team's approval.

## Design rules

- Industrial operations-console look: dark graphite and navy, muted blue accent, amber for warnings, red for critical, green for healthy, grey for unknown. Inter for text, IBM Plex Mono for numbers. Flat panels with thin borders and small corner radius. No glass, neon gradients, decorative illustrations or random animation. Tokens are the CSS variables at the top of `styles.css`.
- Keep the layout simple: one desktop screen for the simulation (3D stage, feature panel on the right, 8 reading cards below). It stacks on narrow screens.
- UI text: short, simple, plain English. Label units. Do not fill missing data with zero or connect missing values with a line.
- Respect `prefers-reduced-motion`. Keep the 3D light enough for a laptop (no heavy post-processing).

## Testing notes

- Playwright (Python) with Chromium works. For WebGL without a GPU launch with `args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"]`. Software rendering is slow, so for 3D checks pause the animation loop and render only the frames you want to look at (for example wrap `requestAnimationFrame` and step it manually).
- Click path: Get Started, Next: your pipes, Login, then in the simulation Turn pump on, switch a feature on and press "What the system does".
- Checked so far: build passes, all four features and the backend round trip run with no page errors, no horizontal overflow on a phone width. There are no automated tests in the repo yet.

## Suggested next steps

1. Build the Live Recovery Monitor line graph (observed flow vs dashed baseline, corrective-action marker, "awaiting stable recovery" evidence list). Use a chart library such as ECharts, agree it with the team first.
2. Add a router and the operator panel screens (Alert Centre, Incident Workspace) with an incident state machine that stops at "ready for review".
3. Share asset IDs (for example `A`, `B`, `C`, `D`, `H1..H4`) and incident IDs with the digital-twin developer.
4. Replace the fake login with real authentication from the backend.
5. Wire live sensor data (IoT Core to Lambda to DynamoDB) and add connection status and stale-data states.
6. Add automated browser tests.
