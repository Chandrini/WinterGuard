# Spatial lab v1 · engineering and integration notes

This isolated synthetic exercise consumes Branch A geometry from the existing fixture. All editable scenario values are assumptions. Outputs are reduced-order calculations. Graphics reconstruct the sampled results for inspection. No measured readings, validated predictions, CFD, ML, operational alerts, real equipment or incident closure are involved. Normal access to this sandbox cannot declare extreme weather or start operational forecasting.

## Parameter map

Edit Advanced configuration in the lab. The complete schema, bounds and defaults live in `src/digital-twin/spatial/model.ts` under defaults and validate. The UI offers scenario overrides. Export includes the entire version 1 configuration. Reject unknown keys, incompatible versions, impossible initial phase combinations and excessive grids. These checks bound demonstration inputs and do not certify physical plausibility.

| Fields | Units and origin | Replacement |
|---|---|---|
| version, assetId, profile, diameterM, outerM | v1, ID, pairs of horizontal distance and elevation in m, ID and OD in m. Branch A fixture or synthetic 100 ft case | Direct scenario geometry. Keep authorized IDs and topology on the backend. New networks require an adapter |
| cells, stepS, durationS, snapshotS | count, seconds, assumed numerical controls | Direct. Repeat refinement after changes |
| initialC, ambientC, inletC | °C, fixed initial wall, surroundings and upstream gas | Direct. Weather series, burial and soil coupling need thermal owner |
| insideH, outsideH, wallK, insulationK, insulationM, wallDensity, wallCp | W/(m² K), W/(m K), m, kg/m³, J/(kg K) by quantity | Direct effective properties. Calibrate against installation, material and exposure |
| inletPa, outletPa, atmospherePa | Pa gauge at ends and absolute ambient Pa for range check | Direct low-pressure case. Blower curve and junction pressures require network solve |
| gasDensity, gasCp, viscosity, roughnessM, lossK | kg/m³, J/(kg K), Pa s, m, dimensionless total | Direct. Composition, compressibility and fittings require calibration |
| feedStartS, feedEndS, feedKgS, drainKgS, initialWaterKg, initialIceKg | seconds, kg/s, kg | Direct prescribed liquid load and drainage capacity. Humidity, condensation rate and routing require backend calculations |
| poolSigmaM, wallDeposit | m, boolean | Assumed sag spread and wall versus bottom ice. Replace distribution with resolved storage calculations |
| waterDensity, iceDensity, waterCp, iceCp, latentJkg | kg/m³, J/(kg K), J/kg | Direct constant properties near pure water freezing at 0 °C. Other fluids need a different phase law |
| heaterStartS, heaterW, cutoffC | s, delivered W, °C | Direct. Drain becomes available at same time. No efficiency, electrical cost or safety inference |
| warningFraction, criticalFraction | fractions of occupied area | Display markers only. No alarm or blockage decision |
| seed, particles, lifetimeS, bandwidthM | integer, count, visual seconds, m | Renderer only. Gaussian bandwidth has no effect on solver |

## Calculation and display

- Divide polyline arc length into equal cells. Distribute initial inventory, specified 0 °C liquid feed, heat and drain capacity by normalized exp(−Δs²/(2σ²)) around interior minima. This substitutes for transport and drainage between pools. No vapour balance. Overfilled cells retain excess mass in the ledger with capped occupancy. Overflow routing is unavailable.
- Open area A = πD²/4 − (mᵢ/ρᵢ + mₗ/ρₗ)/Δs, limited below by zero. Invert circular segment area r²(θ − sin θ cos θ) to find height r(1 − cos θ). Wall frost reduces radius before adding liquid. Hydraulic diameter is 4A divided by exposed perimeter.
- Solve signed Q by bisection using Δp − ρgΔz = sign(Q) Σ(f Δs/Dh + K/N)ρ(Q/A)²/2. Darcy friction blends 64/Re with Swamee–Jain across Re 2300–4000. Pressure includes elevation and half-cell loss. Sealed passage stops flow and removes pressure support. Constant density, quasi-steady friction and no local velocity-head recovery limit accuracy near severe restrictions.
- Thermal resistances use ln(Do/Di)/(2πkΔs) and 1/(hπDΔs). Split wall resistance equally. For gas heat-capacity rate C, the upstream exchange conductance is C(1 − exp(−UA/C)). March in flow direction using previous-step flow. Solve backward Euler on wall and water enthalpy E = (Cwall + mₗcₗ + mᵢcᵢ)T + mₗL. Between zero and mL, T stays at 0 °C. Limit delivered heat by cutoff, subtract discharged liquid enthalpy and solve flow again. Heat is delivered energy, not electrical consumption.
- The GLB window straightens the pinned reach and scales local lengths by bore diameter. Shell thickness follows OD/ID. Fittings remain illustrative. The profile and station strip retain elevation and physical length. Near endpoints the window clamps to the nearest sample. A 256-texel profile drives ice and water surfaces. The volume shader integrates 20/48/88 samples or four for a slice. Gas temperature and pressure are Gaussian-smoothed along connected open cells within 3σ and extended uniformly across the gas core. No resolved radial gradients. The colour range follows each frame. Charts and readings use raw cells.
- Seeded tracers use integrated transit time from local speed, signed direction and the open segment. Playback scales the visual clock by 1/240 of simulated time. These are illustrative paths, with replenishment at window edges, not molecular counts or tracked material histories. The renderer caps counts by quality and reduces resolution on software GL.

## Backend handoff for review

Mount SpatialLab with a stable SpatialProvider implementing run(config, AbortSignal) returning a Promise of SpatialRun. The local worker is disposable. Replace it at injection, never combine two model outputs. Return v1 synthetic snapshots in elapsed seconds, signed m³/h and kg/s, equal-length Float64Array fields in increasing arc length, gauge Pa, °C, m/s, kg per cell, m, m², occupied fraction and W. Map unavailable scalar values to NaN internally, never to zero. Supply xyz in m with y up and cumulative station distinct from horizontal location. Preserve source and classification. No shared observation schema changes.

Before integration the network and thermal owners should agree on provenance, sample positions, wet versus dry flow basis, drain timing, boundary conditions, and a common reference case. A sparse observation alone cannot supply spatial fields. NetworkFrame, centreline and advance support sampled curves, shared endpoints and signed flow-weighted transfers with leftover travel time. Only the single-edge provider and window are connected to the UI. Network solving, full curved scene, calibrated leakage, risk, strategy costs, sensor inference and operational verification remain unavailable.

## Verification evidence

Default synthetic case at 0, 180 and 240 minutes gave 116.502, 109.178 and 116.103 m³/h. Central occupancy reached 60.97% at 180 minutes and cleared locally by 240 minutes with 591.1 Wh delivered. Residual material elsewhere limits flow recovery. This is no indication of verified operational recovery.

Peak absolute ledger residuals across snapshots were 7.82 × 10⁻¹⁴ kg and 3.50 × 10⁻⁸ J or less. At 180 minutes 121 cells / 10 s gave 109.178335 m³/h and 241 cells / 5 s gave 109.176906 m³/h. These are consistency checks on one case. They cannot establish model validity.

Production build passed with a Vite large-chunk warning. All 10 Playwright checks passed in 49.6 s, including five numerical/network tests, four original inspector checks and the new interactive regression. All 48 Phase 1 checks passed. The first recording exposed a negative first animation delta after Reset. Clamping it to zero fixed playback. The successful 480× recording contains 120 compositor frames over 32.83 s. Capture and recording scripts reproduce the evidence separately.

| Chromium SwiftShader, medium | Buffer | Render callbacks / elapsed | FPS |
|---|---|---|---|
| 1360 × 1080 | 610 × 279 | 18 / 6.5004 s | 2.77 |
| 390 × 844 emulation | 222 × 134 | 64 / 6.5011 s | 9.84 |

Software playback is choppy. These are browser render callbacks, not GPU timing or measurements on a phone. A hardware-accelerated laptop check and visual acceptance against the industrial reference remain open. The 3D window uses procedural ice shading and simplified particles. Further material refinement and hardware profiling should precede any performance claim.
