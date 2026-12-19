# Digital twin preview checkpoint

The browser uses the verified 2.3B renderer and local synthetic providers. This
checkpoint also carries the finalized Vector 2.3C.1 assets and reference
implementation from 9fff4f8. The browser does not instantiate those new
components yet. Phase 5 and the operator dashboard are separate branches.

## Windows browser preview

Use Git and Node.js 24. Open PowerShell and run:

```powershell
git clone --branch feature/digital-twin-2.3c https://github.com/Chandrini/WinterGuard.git WinterGuard-twin
Set-Location WinterGuard-twin\web
npm.cmd ci
npm.cmd run build
node preview-local.mjs
```

Open http://127.0.0.1:5173/simulation-lab/landfill in your local browser. WebGL 2
is required for 3D. The standalone spatial lab is at /simulation-lab/spatial and
the original pipe replay is at /simulation-lab. Ctrl+C stops the preview.

- The landfill supports surface and cutaway views, equipment selection and
  alignment, temperature and pressure overlays, ice and liquid views, and
  synchronized playback across the network, in-place and detailed inspections.
- The four-well conceptual preview pauses the two-well run and restores its
  previous state on return.
- Local numerical scenarios and replay require no backend or credentials.
- The 2.3C renderer wiring, historical Hansville 3D, authenticated Phase 5 data
  adapter and dashboard embedding remain pending for this branch.

## Separate Phase 5 backend exercise

Use Python 3.12. From the cloned repository root, create a separate worktree. Run
the existing end-to-end backend exercise there. It uses the Python standard
library and starts and stops its own loopback server. It requires no pip install.

```powershell
git fetch origin backend-phase-3
git worktree add --detach ..\WinterGuard-phase5 33ba412720db16f1dca39237e5bca173ba78333d
Set-Location ..\WinterGuard-phase5
py -3.12 -m backend.phase5.demo
```

For a persistent authenticated development host see
`docs/phase5/hansville-runbook.md` in that worktree. The archive and component
experiments exercised by the demo do not feed the browser preview. The browser
still renders the synthetic LAB facilities and browser-generated data.
