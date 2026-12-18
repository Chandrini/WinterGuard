# Methane Frost: web app

Desktop web app for a simulated landfill gas pipe-warming system, styled as a dark industrial operations console.
Screens: landing, globe location picker, operator login (demo, nothing is checked), 3D simulation. Pipe details open from "Edit pipes".
The pipes start empty. Flow begins only when you turn the pump on (button, or click a pump in the 3D view).
Drag to rotate the view, scroll to zoom.

## Run it
    cd web
    npm install
    npm run dev        # open the address it prints (usually http://localhost:5173)

## Deploy with AWS Amplify Hosting
1. Copy `web/`, `amplify.yml` and `.gitignore` to the root of your GitHub repo, commit and push.
2. Amplify console (Mumbai region) > Create new app > GitHub > authorise, pick the repo and `main`.
3. Tick "My app is a monorepo" and enter `web` as the root directory.
4. Check the build settings come from `amplify.yml`, then Save and deploy.
5. Every later push to `main` redeploys.

## Connect the backend later
Add the environment variable `VITE_API_URL` (your API Gateway address) in Amplify and redeploy.
The app then sends POST /simulate with { inputs, feature, step, pumpOn } and expects the shape returned by
`scenario()` in `web/src/sim/engine.js`. Enable CORS on the API for your Amplify address.

## What is computed and what is scripted
- Computed: pipe temperatures, heater levels, the extra-flow plan, the dead-sensor estimate, cascade times, the temperature gradient along each pipe, how much water condenses where, and how many of
  40 sampled weather and flow cases put each slice of pipe at or below 0 °C.
- Layout choices for the demo: where each low point (water trap) sits, the landfill shape, and the
  leachate pipe, pump and tank (leachate is drawn but not simulated).
- Scripted: which pipe fails, where the ice plug forms, and the flow, pressure and water readings
  in the false-recovery demo.
- Not in this app yet: the random forest, IoT Core / MQTT, Step Functions.

The model is a screening model, not validated on a real landfill.
Physics ported from the team's Python scripts. Weather: Open-Meteo.com (CC BY 4.0).
Earth imagery: NASA Blue Marble (file taken from the three-globe package, MIT). Borders: world-atlas (Natural Earth).
Globe: globe.gl. 3D view: three.js (MIT). Fonts: Inter and IBM Plex Mono (SIL Open Font License).
AI tools used: list them here (this starter was written with Claude).
