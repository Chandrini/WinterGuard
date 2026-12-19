# WinterGuard operator preview · 19 December 2026

Local feature/operator-dashboard from a088a64, with Phase 1 baseline 0f681e6.
No merge, push or deployment. The downloaded operator source and twin modules are unchanged.
Rollback: stop the preview and use the untouched source; this is a separate local checkout.

## Scope
Adapted the operator onboarding and globe, shared dependencies, read-only scene and synthetic incident workflow.
The scene consumes the twin's asset registry, equipment builder and Ground directly. No second solver.
The operator fixture snapshots the Phase 1 Demo outbox with acknowledgement deferred, plus a separate
precomputed review and a distinct branch-a contractual example. Weather and pipe inputs are not measurements.
No authentication, equipment controls, closure API, or delivery claims. Local records reset on exit.

## Evidence
Production build passed with large-chunk warnings. The first onboarding check failed on a missing React
import in copied JSX. Corrected it, rebuilt and reran: 19/19 Playwright checks passed under Chromium
software WebGL, including the three new operator checks. Phase 1 offline check: 48/48 passed.
Screenshots outside Git: desktop and mobile; Winnipeg forecast response intercepted with a fixture.
Run the build and the Playwright tests from the web folder using npm and the project browser configuration.

## Next
Confirm joint ownership of the entry, tokens and selection API. Lab automatic focus is not wired.
Verify the camera and materials on target hardware. Native Blender connection was blocked; no new Blender art.
Charts, live data and authorized review still need follow-up. No real incident closure.

## Working changes, including this progress log

M web/index.html
 M web/package-lock.json
 M web/package.json
 M web/tsconfig.json
?? web/src/operator/Dashboard.tsx
?? web/src/operator/FacilityViewport.tsx
?? web/src/operator/Locate.jsx
?? web/src/operator/Onboarding.jsx
?? web/src/operator/earth-blue-marble.jpg
?? web/src/operator/earth-topology.png
?? web/src/operator/entry.jsx
?? web/src/operator/operator.css
?? web/src/operator/replay.json
?? web/tests/operator.spec.ts
?? docs/progress/operator.md


## Metrics-first overview · 19 Dec 2026

Operator-only changes to Dashboard.tsx, operator.css, new Metrics.tsx and tests/operator.spec.ts.
Login opens metrics. View Simulation mounts the unchanged pipeline; Back to Dashboard unmounts it.
Search for CHANDRINI / NEXT AGENT at the integration point. Existing Lab navigation remains separate.
All readings are synthetic. Header samples come from the operations replay, with gaps left blank.
Branch A's dry gas and methane values are a separately dated contract fixture, not facility totals.
The production build passed with the prior chunk-size warning. The first browser check had an ambiguous
methane selector; after scoping it to the gas panel all three operator checks passed on Chromium.
Desktop, mobile, selection retention, review updates and no-WebGL fallback exercised. No backend edits.
Desktop overview evidence is outside Git. Next: coordinate live data and Lab selection with the team.


## P0 incident-to-twin preparation · winterguard-dashboard · 2635d58

Operator-only host changes in Dashboard.tsx, twinContext.ts, operator.css and operator.spec.ts.
Compared DigitalTwinProps at 332cf3f read-only. The host carries synthetic facility, asset, incident,
optional scenario and elapsed simulation seconds. Standalone links carry context but do not auto-focus.
Returning to a case restores its original selection and local draft. Human sign-off remains unavailable.
Initial repeat visits lost the legacy label. Keeping the read-only preview mounted after first use
fixed the issue. Production build passed (chunk warnings); all four operator checks passed with
software WebGL, desktop/mobile, fallback and context mapping. No test against a merged renderer.
Sharan handoff: confirm facility IDs, incident/asset and scenario mapping, elapsed-time origin,
provider/session and authenticated evidence, freshness, acknowledgement and sign-off APIs.
Do not infer a live site from onboarding. No backend writes, renderer changes, merge or push.
