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
