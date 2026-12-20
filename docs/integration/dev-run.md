# Run the integrated app against the local backend (development only)

On `integration/b-baseline` the backend and the web app live in the same checkout, so
"backend root" below is the repository root. Follows `docs/frontend-development.md` (Sharan).
Loopback only. Not the AWS design. Never share port 5173, never use `--host 0.0.0.0` or tunnels.

**Terminal A** (repository root):
```powershell
python -m backend.dev_server        # LAB :8765, ARCHIVE :8766, control :8767 (never proxied)
```

**Terminal B** (repository root, then web):
```powershell
$env:WG_DEV_TARGET = 'lab'
$env:WG_DEV_TOKEN = python -m backend.dev_session
if ($LASTEXITCODE -ne 0 -or -not $env:WG_DEV_TOKEN) { throw 'No LAB session' }
Set-Location web
npm.cmd run dev                     # http://127.0.0.1:5173 only
```
The token stays in this terminal's environment and the Vite Node process. The browser
calls `/api/v2/...` without credentials; Vite adds the session server-side.
Sessions expire after 900 s: stop Vite, reissue, start again. When done:
```powershell
Remove-Item Env:WG_DEV_TOKEN, Env:WG_DEV_TARGET -ErrorAction SilentlyContinue
```

**Check the proxy** (Terminal C, in `web`, while A and B run):
```powershell
node scripts/dev-proxy-smoke.mjs    # expect 7 x PASS
```

Notes
- A fresh LAB has **no cases** until a scenario run raises one (see the handover's request list).
- The dev session is always `demo-duty`. It cannot act as the case owner (`demo-gas-A`), so a
  real owner-signed closure cannot be demonstrated through this proxy (CONNECTION.md says not to).
- `npm run build`, `npm run preview` and Playwright never enable the proxy.
