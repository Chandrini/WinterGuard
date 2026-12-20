# Digital twin integration interface (proposal, 2.3D)

Status: **proposal for review**. Nothing here is implemented on the backend or the
dashboard. It documents the twin's existing public seam and what the twin would
need. It does not define, change or assume the backend or dashboard contracts.
Base: `feature/digital-twin-2.3c` @ `332cf3f`, plus the 2.3D patches.

## 1. Public entry point (exists today)

`web/src/digital-twin/index.ts` exports `DigitalTwin` (default export of
`web/src/landfill/Landfill.tsx`) and its types. A host embeds the twin as a
component, never by importing `landfill/*` internals.

| Prop | Direction | Meaning |
|---|---|---|
| `provider?: NetworkProvider` | host → twin | Data source. Default: the local synthetic LAB provider (browser solver). |
| `selectedAssetId?: string` | host → twin | Scene asset ID, e.g. `branch-a`, `trap-a`. Unknown IDs show "Asset mapping unavailable". |
| `selectedIncidentId?` + `resolveIncident?(id)` | host → twin | Host maps an incident to a scene asset. Unmapped incidents show an alert; nothing is guessed. |
| `scenario?: Scenario` | host → twin | One of `Cold snap`, `Reverse`, `Stopped`, `Sealed`, `Missing data` (synthetic LAB teaching scenarios). |
| `playback?: {timestampS, playing, speed}` | host → twin | Shared clock. `timestampS` is elapsed simulation seconds, not wall-clock UTC. |
| `renderer?: 'enhanced' \| 'legacy'` | host → twin | **New in 2.3D.** Overrides the `?twin=` URL switch. |
| `onAssetSelect(id)`, `onScenarioChange(s)`, `onPlaybackChange(p)` | twin → host | Selection, scenario and clock events. |
| `onNavigate('incident' \| 'monitor', id?)` | twin → host | "Return to incident / monitor" button. |

Asset IDs, scene coordinates (Three.js Y-up display metres, exploded for
visibility) and the engineering datum are unchanged from 2.3B. See
`twin-2.3d-notes.md` §1.

## 2. Data seam (exists today)

```ts
interface NetworkProvider {
  load(signal: AbortSignal): Promise<SpatialRun>        // base run, per-cell arrays
  scenario(base: SpatialRun, name: Scenario): Network    // per-pipe series for one scenario
}
```

`SpatialRun` (`web/src/digital-twin/spatial/model.ts`) holds, per snapshot and per
cell: `wallC, gasC, pressurePa, velocity, waterKg, iceKg, depthM, areaM2,
fraction, heatW, iceHeight, radius`, plus `flowM3h, massFlowKgS, drainedKg,
heaterWh, massErrorKg, energyErrorJ`, `classification: 'SIMULATED'` and
`synthetic: true`. The detailed field list and missing-value rules are in
`docs/assets/vector-2.3c.1/inputs.md`.

## 3. What a backend-fed provider would need (open questions)

The twin draws per-cell phase geometry. Any backend provider must supply the
same per-cell arrays for a known pipe profile, or the twin must keep its local
solver for spatial detail and use backend data only for run-level context.

| Need | Twin side | Question for the backend owner |
|---|---|---|
| Per-cell arrays along a pipe with a known profile | Required for cross-section and 3D phases | Do LAB run records (`runs/{run}`) carry per-cell arrays, or summaries only? |
| Run identity and provenance per value | Required; never promote model or fallback values to observed | Which field carries provenance per value? |
| Intervention timeline | Shown as heater Wh, drained kg | Can `runs/{run}/interventions` map to the twin's playback time? |
| Sensor health | Shown as unknown, never substituted | Which LAB diagnostics should the rail show? |
| Session | Host only | Bearer session and same-origin proxy are the host's job. The twin never holds credentials. |

**Separation rules the twin keeps:** the Hansville 2024 archive is historical and
has no surveyed routes (`topology.state: INCOMPLETE`), so it is never drawn as
the live 3D network. Synthetic LAB runs and teaching scenarios stay labelled
SIMULATED / synthetic. No archive row is shown as a live reading.

## 4. Dashboard embedding (proposal)

1. The dashboard imports `DigitalTwin` from `web/src/digital-twin` and passes props
   from §1. It should not carry its own copy of `web/src/landfill/*`; the current
   `winterguard-dashboard` branch has unrelated history and an older copy.
2. The dashboard owns navigation, incidents and authentication. The twin owns the
   3D view, inspection and engineering analytics.
3. Integration happens later on an isolated integration branch, not on `main`.
