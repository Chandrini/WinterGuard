# WinterGuard | Local frontend development

Backend branch `backend-phase-3`, baseline `33ba412720db16f1dca39237e5bca173ba78333d`.
This is a single-developer host, not a production authentication service. Use a private
checkout on your own machine, not a shared folder, remote development tunnel or public port.
No cloud account, device integration, pip install or backend environment variable is required.
Use CPython 3.12+ (verified here with 3.13.11). Run Python commands from the backend repo root.

## 1. Start the development server (terminal A)

```powershell
python -m backend.dev_server
```

```text
LAB     http://127.0.0.1:8765  facility=synthetic-regression-v1
ARCHIVE http://127.0.0.1:8766  facility=hansville-landfill
Development only. Press Ctrl+C to stop.
```

One foreground process, two independent instances of the existing HTTP API. The Phase 4
API inherits Phase 3 and the archive instance enables the Phase 5 adapter. Each has its
own sessions, weather, audit, operations and SQLite checkpoint. All three loopback ports
(including control port 8767) must be available. There is no fallback to a random port.
Ctrl+C stops the listeners, waits for handlers and closes both stores. Stop this host
before running the development tests, which exercise the same fixed ports.

| Base URL | Facility | First authenticated requests |
|---|---|---|
| `http://127.0.0.1:8765` | `synthetic-regression-v1` | `GET /v2/synthetic-regression-v1/registry`, `GET /v2/synthetic-regression-v1/twin/branch-a` |
| `http://127.0.0.1:8766` | `hansville-landfill` | `GET /v2/hansville-landfill/archive` |

On first start the LAB uses the existing `laboratory()`, `profiles()` and `plan()`
from `~/WinterGuard/backend/phase4/demo.py`. It registers the 16 virtual channels,
starts `winter`, ticks once and pauses it via the authorized v2 service. Its temporary
seed session is revoked. There is no background feeder, forecast or weather declaration.
The first frame is SIMULATED, not a live sensor. Real UTC time advances: readings will
age and may become stale (90 s freshness; demo calibration window 7200 s). To collect
another eligible frame, read `GET /v2/synthetic-regression-v1/streams/winter`, then
POST to that stream's `/resume` with the current `expected_version` and a fresh
`operation_id`, then POST `/tick` with a fresh `operation_id` when due. The existing
60 s cadence, finite sample count, rate limits and freshness gates still apply.

Restart restores the checkpoints and does not duplicate the seed. The existing store
pauses interrupted streams and marks unfinished runs interrupted. Expired profiles are
not silently recalibrated. To start a completely fresh exercise, stop the process and
move the private development state directory aside locally. Preserve any wanted history.
Keep the ignored `~/WinterGuard/instance/winterguard-dev/` private and outside the
frontend file allowlist. Do not commit, share or serve its contents.

Hansville uses the existing `instance()` from `~/WinterGuard/backend/phase5/demo.py`.
It is a historical ARCHIVE without LAB sensors. Historical browsing needs no weather
event. Forecasts still require an explicit authorized extreme-weather declaration on
the **same** instance. Do not transfer LAB IDs, telemetry, calibration, topology or
closure evidence into Hansville. Retain REAL, DERIVED, ASSUMED, GENERATED, SIMULATED
and UNAVAILABLE classifications. No new mapping or API route is introduced.

## 2. Issue a development session (terminal B)

The following are alternatives; each invocation prints one bearer to stdout, without a
label. Prefer the shell assignment below instead of displaying the value in a terminal.

```powershell
python -m backend.dev_session
python -m backend.dev_session --server http://127.0.0.1:8765
python -m backend.dev_session --server http://127.0.0.1:8766
```

The first two target LAB; the third targets ARCHIVE. Only the two exact loopback base
URLs are accepted. No remote URL, DNS alias, user choice, URL token or HTTP issuance
route is supported. The CLI contacts the running host through a separate loopback-only
control socket. It authenticates the local request with a random per-launch capability
from the private control descriptor. Treat access to this runtime directory as equivalent
to permission to issue a demo-duty session. Use a private Windows profile ACL; on POSIX
the directory must be owned by the user with no group/other permissions. The descriptor
contains no HTTP bearer and is removed on clean shutdown. Never proxy port 8767.

The running host calls `SessionManager.issue` on the existing current human duty user;
it does not open the database from the CLI. Sessions are held in the process and expire
after 900 s. Reissue after expiration, revocation or server restart. A session on one
listener cannot authenticate on the other. This local development channel is protected by a private
capability. The development CLI is the intended client. Possession of the capability
authorizes a request; the server does not independently verify which executable made it.
Restrict the channel to a trusted, private local development environment. It is not
a production authentication mechanism.

| Existing demo member | Roster role | Instance membership |
|---|---|---|
| `demo-duty` | supervision, current duty across sectors | LAB and ARCHIVE; only CLI choice |
| `demo-gas-A` | gas sector A, case owner when assigned | LAB and ARCHIVE; no archive duty access |
| `demo-gas-B` | gas sector B | LAB |
| `demo-mechanical-A` | mechanical sector A, eligible worker | LAB |
| `demo-thermal-A` | thermal sector A, backup worker | LAB |

Membership does not confer duty. A duty session is not an assigned worker or a different
case owner. Do not use this proxy to demonstrate a real multi-user approval workflow.
POST `/v1/sessions/revoke` with `{}` revokes the current session. On 401/403 check the
chosen listener, expiry, authorization and weather gate rather than bypassing them.

## 3. Same-origin Vite proxy (frontend change proposal only)

Inspected `~/WinterGuard/web/vite.config.ts` on `feature/digital-twin-2.3c` at
`332cf3fb32e4e95bfac38e030bb31e0cd3568f2a`. It has `server.fs.allow` for the web
directory and the existing synthetic facility file, but no proxy. Keep those entries
unchanged. This configuration is documented here, **not installed** on that branch.
The compiled static preview is not Vite's dev server and will not use this proxy.

From the backend root in terminal B, capture stdout directly. No bearer literal is
written into history. Choose only one target per Vite process so `/v1/weather` and
`/v1/sessions/revoke` unambiguously refer to the same instance as all `/v2` requests.

```powershell
$env:WG_DEV_TARGET = 'lab'
$env:WG_DEV_TOKEN = python -m backend.dev_session
if ($LASTEXITCODE -ne 0 -or -not $env:WG_DEV_TOKEN) { throw 'No LAB session' }
```

For archive work instead:

```powershell
$env:WG_DEV_TARGET = 'archive'
$env:WG_DEV_TOKEN = python -m backend.dev_session --server http://127.0.0.1:8766
if ($LASTEXITCODE -ne 0 -or -not $env:WG_DEV_TOKEN) { throw 'No archive session' }
```

In the **same terminal**, change to the frontend checkout's web directory, then run
`npm.cmd run dev` after the frontend owner applies the example below. Use only
`http://127.0.0.1:5173`. Do not use `--host 0.0.0.0`, tunnels or network sharing.
Stop Vite before switching facilities or refreshing the token. Clear the shell afterward:

```powershell
Remove-Item Env:WG_DEV_TOKEN, Env:WG_DEV_TARGET -ErrorAction SilentlyContinue
```

Example Vite configuration for the frontend owner. Only the Node server sees the
inherited `process.env.WG_DEV_TOKEN`. Do not use a `VITE_` prefix, `define`, client
`import.meta.env`, local storage, query strings, browser Authorization headers or
token logging. Do not broaden `envPrefix` or expose the runtime directory.

```typescript
import { fileURLToPath } from 'node:url'
import { defineConfig, type ProxyOptions } from 'vite'

export default defineConfig(({ command, mode, isPreview }) => {
  const enabled = command === 'serve' && mode === 'development' && !isPreview
  const proxy: Record<string, ProxyOptions> = {}
  if (enabled) {
    const target = process.env.WG_DEV_TARGET
    const token = process.env.WG_DEV_TOKEN
    if (target && target !== 'lab' && target !== 'archive') {
      throw new Error('Unknown development target')
    }
    if (target && !token) throw new Error('No development session')
    if (target && token) {
      const host = '127.0.0.1:5173'
      proxy['^/api/v[12]/'] = {
        target: target === 'lab' ? 'http://127.0.0.1:8765' : 'http://127.0.0.1:8766',
        changeOrigin: true,
        followRedirects: false,
        rewrite: path => path.replace(/^\/api/, ''),
        bypass(req) {
          // No cross-site requests or ambient user-provided credentials.
          const origin = req.headers.origin
          if (req.headers.host !== host || req.headers.authorization ||
              req.headers['sec-fetch-site'] !== 'same-origin' ||
              (origin && origin !== `http://${host}`) ||
              (req.method !== 'GET' && req.method !== 'POST') ||
              (req.method === 'POST' && origin !== `http://${host}`)) return false
        },
        configure(server) {
          server.on('proxyReq', upstream => {
            upstream.removeHeader('cookie')
            upstream.setHeader('Authorization', `Bearer ${token}`)
          })
        },
      }
    }
  }
  return {
    server: {
      host: '127.0.0.1', port: 5173, strictPort: true, cors: false, proxy,
      fs: {
        allow: [
          fileURLToPath(new URL('./', import.meta.url)),
          fileURLToPath(new URL('../physics/network/facility.synthetic.json', import.meta.url)),
        ],
      },
    },
  }
})
```

In the browser use `fetch('/api/v2/synthetic-regression-v1/registry')` for LAB or
`fetch('/api/v2/hansville-landfill/archive')` for ARCHIVE. Vite strips only `/api`.
Do not include authentication in browser code. Use JSON for POST. Verify the browser
sends a same-origin request without a bearer and receives the expected facility and
scope. The proxy grants the local browser duty authority: run only trusted code. Its
browser checks are not user authentication and do not protect against local processes.
Do not use for deployed or shared environments.

Vite references: [server proxy](https://v7.vite.dev/config/server-options.html#server-proxy),
[server-side configuration environment](https://v7.vite.dev/config/#using-environment-variables-in-config).

## Checks

Stop any development host first. In the backend checkout:

```powershell
python -m unittest discover -s tests -p test_dev_server.py -v
python -m unittest discover -s tests -v
python -m tools.check
python -m backend.demo
python -m backend.phase3.demo
python -m backend.phase4.demo
python -m backend.phase5.demo
```
