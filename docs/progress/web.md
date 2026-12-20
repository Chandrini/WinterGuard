# web progress

Owner and backup to assign. Append one entry per milestone.

- Date, issue, branch and commit
- Contract consumed and produced
- Files changed and reason
- Tests actually run, evidence and failures
- Risks, decisions, blockers and next reproducible action

## 18 Dec 2026 · Day 1 iteration 2 · feature/3d-digital-twin

Local work based on 8be25bf. Frontend role, synthetic spatial pipe lab. Consumes Branch A fixture, produces browser-only SpatialRun v1. No shared schema, backend, dependencies or deployment changes. New web/src/digital-twin/spatial modules, scene, exports, fixture import, host navigation, styles, tests, capture scripts, README and ENGINEERING notes. Rollback by omitting this local iteration and using the original inspector at 8be25bf.

Production build passed with large chunks. Phase 1 passed 48/48 and Playwright passed 10/10 after fixing paused redraw and playback from zero. Captured desktop, mobile and 32.83 s video outside git. Software GL measured 2.77 and 9.84 FPS respectively. See web/ENGINEERING.md for numerical results, limitations and pending backend review. Next run npm --prefix web run dev and open /simulation-lab/spatial for hardware testing. No operational use or integration approval.

## 18 Dec 2026 · Day 2 iteration 2.1 · feature/3d-digital-twin

Local frontend on top of the uncommitted Day 1 iteration 2 snapshot based on 8be25bf. Adds the lazy landfill route in web/src/main.tsx, web/src/landfill, web/public/site, tests/landfill.spec.ts, tests/site-capture.mjs, preview-local.mjs, README and LANDFILL runbook. Uses the unchanged synthetic facility fixture for eight gas IDs and six local liquid assets with null mappings. No backend, shared contracts, new packages or operational impact. Roll back by omitting this iteration's additions and restoring the Day 1 navigation from the saved Day 1 archive.

Resolved label unmount error and pump chamber occlusion. Production build passed with large chunk warnings. All 12 frontend and 48 Phase 1 checks passed. Browser evidence saved outside git. SwiftShader camera callbacks reached 0.99 FPS desktop and 2.92 FPS narrow. Manual visual and hardware acceptance outstanding. Run node web/preview-local.mjs after building and open /simulation-lab/landfill on the printed address. No subsequent iteration, push or deployment.

## 18 Dec 2026 · Day 2 iteration 2.2 · feature/3d-digital-twin

Frontend only. Local changes over the 2.1 archive on 8be25bf. Added network, clock, panel and pipe modules in web/src/landfill, adjusted the existing equipment, ground, styles, texture generator, section texture and web/src/digital-twin/spatial replay, passage and interior. Added web/tests/network* scripts, web/NETWORK.md and README pointer. Reuses existing solver and synthetic facility. No new dependencies, schema, backend, authorization, operational or release changes. Roll back by using the saved 2.1 source archive in a separate folder.

The initial snapshot identity check caught a shallow copy. Corrected the adapter. An overlapping build temporarily interrupted the WebGL fallback test. Reran after build completion. Corrected instrumentation to sample the main scene instead of the environment pass. Production build passed with chunk warnings. All 16 frontend and 48 Phase 1 checks passed. The packaged server returned all three routes and byte-matched all compiled assets. Chromium screenshots, recording, logs and benchmark JSON are outside Git. SwiftShader playback measured 1.90 and 3.10 main redraws/s, 36 draws, 74.9 and 57.1 MiB used JS heap. See NETWORK.md for methodology, synthetic thresholds and limitations. Hardware performance, owner review and manual acceptance remain open. Extract the portable package and run node preview-local.mjs before reviewing the landfill route. No 2.3, push, merge or deployment.

## 19 Dec 2026 · Iteration 2.3B · feature/digital-twin-2.3b

Frontend role. Local working changes on approved Vector d764ce8865cd86a492b2a07804f9a27b8c59189e, verified direct child of 2.2 a088a64f284a65da2e632728351f830a7bb54987. No push, deployment or operator changes. Consumes the unchanged synthetic two-well fixture and NetworkProvider. No shared output contract or engineering changes.

- web/src/landfill/Vector.tsx, Ground.tsx, layout.ts and equipment.ts integrate the six GLBs, three textures, atlas UVs, independent selection, fallbacks, local port sleeves and crossing offset. The conceptual preview is render-only and has no hydraulic values or backend mappings.
- web/src/landfill/Landfill.tsx, clock.ts and site.css, web/src/digital-twin/index.ts and spatial/Lab.tsx, web/src/main.tsx and web/preview-local.mjs support host inputs, pausing and restoring the simulation, worker readiness, standalone lazy loading and local assets. web/VECTOR.md documents integration, measured geometry, laptop verification and rollback.
- web/tests adds vector-assets.py, vector.spec.ts, vector-capture.mjs and the embed.html / embed.tsx harness. Updated network-capture.mjs to distinguish hardware from software and the landfill, pipe and spatial specs to wait for actual readiness. No original assertions removed.
- Production build passed with large-chunk warnings. Phase 1 passed 48/48. All nine digests, three image dimensions and six GLB component checks passed. The full Playwright run passed 18/20 initially. The site and standalone pipe initially timed out at first WebGL readiness. Both passed on targeted rerun after explicit resource waits. The earlier spatial test exceeded the original 45 s total under load even after solving. It now waits for matching worker results and uses the same 120 s test budget as network inspection.
- Chromium SwiftShader recordings and paired 10 s measurements are under /workspace/vector23. Main-scene FPS was 0.80 to 0.70 desktop and 1.40 to 1.20 narrow. Hardware-only verification rejected the cloud software renderer. Local acceptance still needs a GPU laptop and human visual review. Extract the portable ZIP and run node preview-local.mjs. Revert by using the 2.2 baseline in a separate checkout. Hold 2.3C and operator / 2.4 integration for review and approved topology mappings.
- Final rerun passed all seven targeted cases, covering both initial failures. All 20 unique cases passed across runs. Two additional sequential spatial repetitions passed in 33.4 and 37.3 seconds. The extracted portable build served four routes and 21 files byte-for-byte.

## 2.3C Windows preview checkpoint

The checkpoint includes the 2.3B runnable frontend and the additive Vector
2.3C.1 package at 9fff4f8. It adds Windows preview instructions in
web/CHECKPOINT.md. Browser rendering still uses 2.3B. Phase 5 was exercised in
its separate backend tree. No application wiring or engineering data changed.

Verified 48 Phase 1 tests, 20 Chromium regression tests, the production build,
all 2.3C.1 manifest checksums and the 2.3B asset audit. The separate Phase 5
demo reported matching replay and an intact audit. Hardware and Windows browser
acceptance remain for local review. The prior 2.3B branch remains a rollback
point for previewing the same renderer without the 2.3C.1 asset package.

## 2.3C.2 physical pipe profile (opt-in, on twin-2.3d-p0)

Adds a fourth detailed-inspection view, Physical profile, behind `?pipe=profile` and the view selector
(enhanced renderer only; the straightened window stays the default). True Branch A sag and developed
stations, half-section shell at physical radii, phase solids from the shared snapshot, ribbon gas marks
bounded by the same phase partition, 2.3C.1 service flanges at the two mapped 2.3B seats, wall and
open-gas scalars, conflict / sealed / missing flags and a profile locator. Solver, provider, embed
interface, four-well preview and backend unchanged. See docs/integration/twin-2.3c.2-notes.md.

Verified in the Linux sandbox (SwiftShader): production build, 33/33 Playwright (24 existing + 9 new),
tools/check.py 48 OK, 2.3C.1 checksums 8/8. Windows, hardware GPU and physical mobile remain unverified.
