# Hansville historical digital twin • Phase 5 implementation and runbook

**Phase 5 handoff** for `backend-phase-3`, based on `ae346067cd61e0276d6bbf59937d338641493ad0`. Scope: a historical archive plus controlled component studies. No deployment, actual device integration, calibration, network prediction, operational approval or public data-release authorization. See [frontend integration](frontend-integration.md) for the HTTP client, verified responses and screen checklist.

## Reproduce locally

Use the repository root `~/WinterGuard/`, CPython 3.12 (tested 3.12.6) and the existing project environment. No new dependencies. These are PowerShell commands:

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUTF8 = '1'
$env:GIT_OPTIONAL_LOCKS = '0'
python -m backend.phase5.demo
python -m unittest discover -s tests -p 'test_phase5_*.py' -v
python -m unittest discover -s tests -v
python -m tools.check
```

The demonstration runs a loopback HTTP server, a mock member roster, a controlled clock, and a disposable SQLite checkpoint. It reads the original five CSVs and two supporting texts, discovers the archive and parameters, declares an **exercise**, selects observed fields through the API, prepares and starts all nine paired experiments, reads results and events, refuses a network request, closes and reopens SQLite and replays the tank experiment. It does not leave a server or credentials running. Use the `hansville` factory with a separate file, approved members, clock policy and explicitly supplied `Catalog` for an integrated local host. `demonstration_catalog()` is opt-in, not a site parameter estimation or production setting. Normal Phase 4 constructors are unchanged. Never share the LAB checkpoint or infer facility access by changing a URL.

### Local host for frontend integration

The one-shot demo above executes every family; it is not a long-running server. For a disposable local development host, use the following Python sequence from the repository root. It binds a dynamically chosen loopback port and uses in-memory storage, a mock roster and a controlled exercise clock. The trusted host must handle session issuance and delivery; this snippet deliberately neither prints a token nor adds a login endpoint. Use `hansville` with an isolated SQLite path for approved persistent work.

```python
from backend import create_http_server
from backend.phase3.demo import Clock
from backend.phase5.demo import instance

clock = Clock()
api = instance(':memory:', clock)
try:
    with create_http_server(api) as server:
        print('Loopback address:', server.server_address)
        server.serve_forever()
finally:
    api.store.close()
```

Use the existing host session manager in the same process for a facility member on duty. The demonstration helper `session` in `~/WinterGuard/backend/phase5/demo.py` illustrates a complete authenticated local client. It issues mock sessions and closes the host on exit. Its `request_for` function builds the exact per-family anchor and schedule from the discovery response. To exercise a single family, run the following in Python, replacing `freeze_hold` with any family from the table in §5D–E:

```python
from backend.phase5.demo import Clock, declare, request_for, session, start

clock = Clock()
with session(':memory:', clock) as (api, call):
    info = call('archive')
    declare(call, clock)
    request = request_for(call, info, 'freeze_hold')
    receipt = call('archive-experiments', request)
    job = start(call, receipt)
    print(job['state'], job['result']['aggregate_status'])
```

**Troubleshooting:** 404 on discovery usually means the wrong host or disabled adapter. For 403 verify current duty, membership and the active exercise episode for writes. Re-discover after a revision conflict; do not reuse captured IDs from a different checkout. Exercise clock time does not advance automatically, so the demonstration advances it between batches to respect the study rate limit. In a real-time host, back off on 429. Do not delete a checkpoint to resolve a configuration mismatch: reopen it with its matching build and configuration. Use the [schema](../../contracts/api/v2/hansville.v2.schema.json) and [examples](../../contracts/api/v2/hansville.v2.examples.json) alongside the existing v2 operation types.

## 5A–B • source reconciliation and lineage

The controlled ARCHIVE instance identifies `hansville-landfill` and `hansville-2024-monitoring`. All 33 inventory entries are present, not necessarily individual machines. 31 entries active as reported; S-1 and N1-N5-SERIES decommissioned. R-1 through R-13 are vertical wells; TD-1 and TR-1 through TR-7 form the horizontal observation group. Map aliases are preserved, including TR-4's inconsistent category across source tables. The other entries represent the trench aggregate, nominal pipe classes, valve group, blower station, treatment bed, tank, two sumps, native-soil series and probe group. No additional graph edge or coordinate was assigned. `observed_at` and `alias_of` associations are not solver links.

| Source | Logical records | Local raw SHA-256 |
|---|---:|---|
| `~/WinterGuard/data reference/network-inventory.csv` | 33 | `20c8df137cab85424efc7fcc1fb86343c2c788f60b271b4554bf27574dbaec28` |
| `~/WinterGuard/data reference/wells.csv` | 84 | `23c186e7f96362dd710907059f06ef341f8cddf92ec9a51f541163cd7944ccf3` |
| `~/WinterGuard/data reference/blower.csv` | 8 | `c8186b01e583c779f90c0676c90fd939e606b91b06dd400ec013b4bf4e71c63e` |
| `~/WinterGuard/data reference/condensate.csv` | 10 | `65d53b2f55310cd0d5db2309c360bd8e7360a83960413ef26b1743a7e49480e9` |
| `~/WinterGuard/data reference/monitoring-history.csv` | 15 | `f54ffb8039cf32f0dec567bd7656f07f7096e5f6ae29185e25c0caf4f1c5fddb` |
| `~/WinterGuard/data reference/assumptions.md` | support | `6cef8f8d09dfef828e0dd06bff11107d3479f921f9b1adaa7d62359128d0192a` |
| `~/WinterGuard/data reference/data-sources.md` | support | `c8a75dc3f59b3e4a120e9e4d2ac5761df19b701726fc9b9c83293dd45fd5f3e1` |

Canonical archive revision: `1184f92b2c714b78bf8151bb24f8f2fffeccc0754e6da0313614db55780d3b74`.

150 logical records, not 150 independent measurements. Exact widths, headers, counts, unique asset joins, aliases, loader domains and before/after source bytes checked. The 914 projected numeric slots include missing quantities and ranges, not 914 valid observations. Raw text is retained on every row, including history. Complete observations are read views, not telemetry imports. A stable semantic key, ordered canonical revision, record digest, field digest, manifest file hash, logical row number, original report/page tokens and column identify each value. Whitespace and order can change custody; newline-normalized revision and raw hashes serve different purposes. Changed revisions require a new instance. Keep prior build and data for replay. The API returns copies; changing a reply cannot mutate the source index.

**Data quality.** Each round has 21 points. R-2, R-9, R-13, TR-2, TR-3, TR-5 and TR-6 lack both static pressure and flow across all four rounds. There are 28 missing readings of each kind and 56 numeric flows, including one measured zero (TD-1 Q1). Q3 is split between 25 and 30 September. Anomalous TR-7 zeros and R-9 Q2 disputed temperature are held, as are flagged blower pressures. Four port pairs are time separated. The Q4 inlet/outlet temperature difference is approximately 18.11 K; the seven-minute gap prevents treating it as a simultaneous energy balance. No December S-2 observation, verified sump capacity or continuous transfer log. No silent correction of the `29=` history page. S-1's nominal date only supports year precision. No verified source UTC offsets. Duplicate natural keys are conservatively held with separate locators, not averaged or counted as extra independent evidence. Inventory collisions and ambiguous blower pairs fail closed. The vetted 150-row revision contained no duplicate-key holds.

| Flag | Rows |
|---|---:|
| `ANOMALY_ZERO_TEMP_AND_SYS_PRESSURE` | 1 |
| `APPROXIMATE` | 5 |
| `CATEGORY_DISCREPANCY` | 4 |
| `CONFLICT_TEXT_107.7F_VS_TABLE_107.4F` | 1 |
| `CONFLICT_TEXT_CO2_15.4_VS_TABLE_15.3` | 1 |
| `ELEVATED_TEMP_GT100F` | 3 |
| `HIGH_O2_AIR_INTRUSION` | 8 |
| `LOCATOR_REVIEW` | 1 |
| `NO_ORIFICE_PLATE_OR_STATIC` | 24 |
| `POSITIVE_STATIC_PRESSURE` | 2 |
| `SPLIT_DATE_ROUND` | 4 |
| `STATIC_DEEPER_THAN_SYSTEM` | 1 |
| `STATIC_DEEPER_THAN_SYSTEM_VACUUM` | 1 |
| `ZERO_FLOW_LOW_VACUUM` | 1 |

Flags can overlap. `REAL` is a reported source token, `DERIVED` is a transparent conversion or calculation (not an independent sample), `ASSUMED` denotes explicit exercise parameters, `GENERATED` denotes the boundary sequence, `SIMULATED` denotes conditional outputs, and `UNAVAILABLE` carries no fabricated numerical fallback. Field status is separately `AVAILABLE`, `RANGE` or `NOT_AVAILABLE`. The `:raw` suffix denotes the raw token of the corresponding field. The result's run ID, input evidence, assumption specs, model and digest apply to the nested variants and comparisons. The intentional mask retains the real parent for traceability, but withholds dependent outputs.

### Acceptance correction P5-01 • tank fill fractions

The raw `REAL;DERIVED_FILL_FRACTION` source classification and fraction text stay on each row. Both field classifications are `DERIVED`. For these ratios, `input_ids` is ordered as observed volume then capacity, not a reference to the fraction's own token. Parent IDs resolve to fields in the same row. All three observations retain their original citations, field IDs, times and archive revision. The independent sump range remains REAL. December check: \(900/2000=0.45\).

| Source date | Raw fraction | Observed volume field ID | Capacity field ID |
|---|---|---|---|
| 2024-09-30 | `0.80` | `1f1b1a0434c9f350be6bd618f7ed72bb33bd7ba5d21419e4c9b7e98b36f8e3fc` | `e655a876e3ef5b5fd0536598be5a76a2e91c56a80bf4f1b5635cd6d491ea32ca` |
| 2024-10-08 | `0.825` | `a7bb7a5846e77900961077edaa9730275ff217182a7a46b34ff48f81a43e55c0` | `01725f5d68a0c01d5c21f233cfc9290b2a33f257f591d3a4b88f3882959b6407` |
| 2024-12-26 | `0.45` | `4839243d8c165c74869ea112d5d07c8e3d8d68a979d1fa448c476c6f3959e8be` | `041b10f96a31481e6244121f52570365a0ef500e5fbda81355fdcad5bbd32aa3` |

## 5C • availability and uncertainty

| Parameter | Evidence, units and eligibility | Uncertainty treatment |
|---|---|---|
| Point or blower gas temperature, pressure, composition and flow | REAL °F, inH₂O, volume %, SCFM and count where reported. DERIVED K, conventional pressure Pa and fraction. | Field flags, clock precision and citations retained. Gauge is not absolute. Unknown gas balance species and flow standard preclude actual mass rate. |
| Tank inventory and sump | REAL US gallons or reported fraction/range; DERIVED m³ and headroom where both tank fields exist. | Approximate; no assumed October residual or S-2 volume. |
| Local gas data | Independent ASSUMED dry recipe 50% methane and 50% CO₂ by mole, 101325 Pa absolute, 10 kg dry parcel; RH 0 or 1, liquid outlet 0 °C, capture fraction 1. | A controlled mechanism test, not measured gas composition, RH, capture efficiency or gas throughput. |
| Thermal boundary | ASSUMED 1 W/K conductance, 0 or −10 °C wall, step to +10 °C for recovery after 600 s. GENERATED 20 samples at 60 s. | Prescribed boundary, not historical meteorology. No calibrated wall, soil or insulation. |
| Section geometry and flow | ASSUMED 10 m isolated length, 0.05 m bore, 0.2 m uniform retention zone for the phase study, 0.00001 m roughness, fixed 0.005 kg/s, zero rise, minor coefficient 0 or 20. | No connection to any mapped pipe; limits on velocity, pressure loss, roughness and residual area. |
| Equipment and inventory trial | ASSUMED 100% vs 50% retained suction and 0 vs 50 US gal/day net inflow. | Not a blower curve, transfer log or expected operating rate. |
| Site topology, pressure reference, profile, complete composition, calibration, thermal properties, liquid holdup and actual blower curves | UNAVAILABLE where verification is missing. | Never inherited from LAB or from the test catalog. |

The server validates named catalog selections, units, domains and applicability; client-supplied scalars cannot override observations. The discovery document includes explicit bounds and source/reason for every selection. Limits are software exercise limits, not plausible field ranges. Use two to eight named variants, control first, one changed input per comparison. Numerical min/max and successful coverage count describe only the tested scenarios. No probability, confidence interval, automatic fitting or supplied confidence for unknown sensor calibration.

## 5D–E • physics and measured demonstration outputs

The adapter calls the inherited gas, Buck, humidity ratio, pool enthalpy, retention geometry and single-component hydraulic kernels. A minimal public Phase 3 wrapper checks constant-wall results and samples three timestep sizes. The coupled solver's mass and energy tolerances are reused; its network solve remains separate. Dry gas properties for the pressure exercise use the measured inlet temperature and the independent recipe, not an inferred wet mixture. Heat imposed to reach a specified gas temperature is not a solved energy budget. The closed pool starts after parcel capture. Section pressure loss is evaluated at fixed throughput, not as a predicted flow reduction. Do not add these independent trials to obtain a site forecast.

**Observed anchors:** R-1 on 26 December 2024 at 13:31 local source time, 57.3 °F (reported 0.5 SCFM not converted to mass flow); tank on 26 December, approximately 900 of 2,000 US gallons; blower inlet on 28 March at 08:30, −7.38 inH₂O. The following numbers are reproducible **hypothetical calculations**, not field outcomes.

| Family | Control | Trial | Interpretation |
|---|---:|---:|---|
| `cooling` | 872.440 Pa | 259.947 Pa | Saturation pressure at prescribed +5 and −10 °C; no transient gas cooling claim. |
| `moisture` | 0 kg | 0.06010770 kg | Equilibrium yield for dry vs saturated inlet on an independent parcel. |
| `tank_inventory` | 900 US gal | 1250 US gal | Day 7, leaving 750 US gal nominal trial headroom. Capacity exceedance refused. |
| `freeze_hold` | 0 kg | 0.03592814 kg | Ice at 1200 s under neutral vs cold wall. |
| `restriction_from_phase` | 16.17186 Pa | 16.18500 Pa | Same retained mass as liquid vs partial ice. Dry reference 15.99384 Pa. Small incremental effect, not a diagnosed blockage. |
| `imposed_restriction` | 15.99384 Pa | 66.89098 Pa | Added local loss only; no computed ice. |
| `blower_loss` | −1838.27616 Pa | −919.13808 Pa | Signed gauge suction sensitivity, not a throughput or power prediction. |
| `recovery` | 0.03592814 kg | 0 kg | Continued cold vs rewarming after 600 s; no operational clearance. |
| `masked_input` | 14.05556 K | UNAVAILABLE | Gas freezing margin suppressed by withholding temperature. No replacement value. |

**Numerical acceptance.** The humidity calculation accounts for dry gas, inlet and remaining vapour, captured and bypassed water. Total parcel and water residuals are tested against the inherited scale-aware mass tolerances. Each thermal step checks nonnegative phase masses, total mass and cumulative enthalpy against wall heat. During the latent plateau the independent reference is \(\Delta m_i=UA(T_f-T_w)\Delta t/L_f\), using \(L_f=334000\,\mathrm{J/kg}\). The 1200 s cold-wall run transferred −12000 J. The constant-wall analytical test at 30, 60 and 120 s had an ice span below \(10^{-10}\) kg. This is not an error guarantee for arbitrary transient forcing. Switched-boundary refinement is explicitly unavailable. Inventory uses a volume balance only. Gas throughput is prescribed; no network gas balance was solved.

| Trial check | Absolute residual | Tolerance |
|---|---:|---:|
| `freeze_hold` / `water_kg` | 0 | 9.65198e-13 |
| `freeze_hold` / `parcel_kg` | 0 | 1e-11 |
| `freeze_hold` / `pool_kg` | 0 | 6.01077e-13 |
| `freeze_hold` / `energy_j` | 0 | 1e-06 |
| `moisture` / `water_kg` | 0 | 9.65198e-13 |
| `moisture` / `parcel_kg` | 0 | 1e-11 |
| `recovery` / `water_kg` | 0 | 9.65198e-13 |
| `recovery` / `parcel_kg` | 0 | 1e-11 |
| `recovery` / `pool_kg` | 0 | 6.01077e-13 |
| `recovery` / `energy_j` | 0 | 1e-06 |
| `restriction_from_phase` / `water_kg` | 0 | 9.65198e-13 |
| `restriction_from_phase` / `parcel_kg` | 0 | 1e-11 |
| `restriction_from_phase` / `pool_kg` | 0 | 6.01077e-13 |
| `restriction_from_phase` / `energy_j` | 0 | 1e-06 |
| `tank_inventory` / `inventory_gal` | 0 | 1e-09 |

Checks are in the unit of the suffix. An empty check set means not applicable, not a conservation pass. Reported zero is numerical for these fixtures only.

## 5F • frontend integration

Use a trusted host and current bearer session. There is no new login, role or bypass. Exactly three templates are enabled on the explicitly configured archive instance, under `/v2/hansville-landfill/`:

| Verb and suffix | Use |
|---|---|
| GET `archive` | 200: discover revision, counts, site capabilities, source hashes, diagnostic flags, unavailable parameters and named templates. Key templates by scenario, not display order. |
| GET `archive/{revision}/{family}/{selector}/{offset}/{limit}` | 200: `inventory`, `wells`, `blower`, `condensate`, `history`; selector `all` or inventory ID; offset 0–999999 and limit 1–50. Follow `next_offset` to null. Site history uses `all`. Raw values, normalized fields and provenance are adjacent. |
| POST `archive-experiments` | 201: prepare, not execute. Authorized identical retry 200. Use a new operation ID per intent. Original report is never modified by replay. |

Use the existing authorized `POST /v1/weather` declare workflow before preparing an experiment. Never declare a weather episode just to browse observations. The demonstration's clock is not 2024 weather evidence. The server accepts one eligible gas temperature, one inlet pressure or the two tank fields from one observation. A flagged or absent value may produce an UNAVAILABLE report; wrong asset, cross-row references and arbitrary parameters are invalid. Explicit review of all assumptions is necessary before the client submits a study.

### Acceptance correction P5-04 • distinguish execution from coverage

`run.state` is the unchanged managed lifecycle. `run.result.status` retains compatibility with the original control-based result. For **new archive results**, display `run.result.aggregate_status` and inspect each variant's own `status`, `outputs` and `reason`:

| Aggregate | Meaning | Example |
|---|---|---|
| `COMPLETE` | Every requested variant is SIMULATED. | Seven-day tank comparison. |
| `PARTIAL` | At least one variant is SIMULATED and another is UNAVAILABLE. | Day 30 exceeds capacity in the trial only; masked-input demonstration. |
| `UNAVAILABLE` | No variant has supported outputs. | Missing starting tank volume. |
| `FAILED` | Managed execution failed; no scientific variant results published. | Conservation rejection or authority lost at publication. |

A COMPLETED lifecycle can have PARTIAL coverage. If the control is unavailable and another variant is supported, the legacy state remains UNAVAILABLE with PARTIAL coverage and no deltas. Never display missing output as zero. A failed publication keeps the generic failure envelope and adds the archive-only aggregate label. Pending, cancelled and interrupted runs need not have a report. Older stored results can lack the new field: inspect individual statuses or show unknown coverage, never infer completeness from COMPLETED. The scientific digest still hashes the underlying variant statuses, not their redundant summary; the full result digest includes the current envelope. The examples include four captured response excerpts, including a deliberately injected flux inconsistency in a disposable test, not a failure of the ordinary solver.

Example client logic for the optional exercise catalog (authenticated `get` and `post` helpers take relative v2 suffixes and reject non-2xx responses; `episodeId` is already authorized):

```javascript
const info = await get('archive');
const base = `archive/${info.revision}/condensate/COND-TANK-1`;
const rows = (await get(`${base}/0/50`)).items;
const anchor = rows.find(r => r.time.source_text === '2024-12-26');
const receipt = await post('archive-experiments', {
  operation_id: crypto.randomUUID(), revision: info.revision, target: anchor.asset_id,
  anchors: ['observed_volume_gal','capacity_gal'].map(k => anchor.fields[k].field_id),
  scenario: 'tank_inventory', parameter_version: info.experiment_catalog_version,
  weather_id: episodeId, schedule: {kind: 'inventory', elapsed_days: [1,3,7]},
  variants: [{id:'control',selection:'reference'}, {id:'trial',selection:'challenge'}]
});
const path = `runs/${receipt.id}`;
await post(`${path}/start`, {operation_id:crypto.randomUUID(), expected_version:receipt.version});
const run = await get(path);
console.log(run.state, run.result?.aggregate_status ?? 'coverage not reported');
for (const [label, variant] of Object.entries(run.result?.variants ?? {})) {
  console.log(label, variant.status, variant.status === 'SIMULATED' ? variant.outputs : variant.reason);
}
if (run.result?.comparisons?.length) console.table(run.result.comparisons);
if (run.result?.reason) console.log(run.result.reason);
```

Show `row.raw`, `row.fields`, `row.diagnostics`, flags and source time in separate evidence and calculation panels. Use null-aware rendering, original units and normalized units. Plot `series` only for dynamic trials; use `output_units`, `checks`, `not_evaluated`, `restriction_origin`, `quality_flags` and `limitations`. A masked trial is unavailable even though its control completes. Map no inferred pipes. Do not equate a missing page with an absent reading. Existing `twin/{target}` is a live-as-known view and can be empty; the new archive page is the historical view. No UI application was installed or deployed.

Use existing `runs/{id}/cancel` and `runs/{id}/replay` with expected version and unique operation IDs. Compare matched variants inside `result.comparisons`; legacy ice-only comparisons and interventions reject archive jobs with 409. `runs/{id}` has `configuration.archive_packet` and `input_digest`; snapshot holds as-known operational context, not a historical sensor reading. `result_digest` covers the actual published result. `scientific_digest` excludes execution IDs so replay can be compared. The original eligible weather episode, matching catalog, raw custody hashes and build are required to replay. Newline-only changes can change custody hashes. No automatic field escalation or case links.

Existing event journal, finite SSE feed, version checks, rate limits and transactional persistence apply. Re-read the run after a notification. 401/403 require authentication or correct authority/episode, 404 a valid route or resource, 409 reconciliation, 422 a corrected request, 429 backoff, 503/507 publication or capacity review. Do not retry a changed command under a previous operation ID. Keep persisted packets private. The sanitized sample receipt is a captured local identifier, not an active resource. Rediscover anchors rather than hardcoding revision hashes.

## 5G • verification record

| Check | Observed result |
|---|---|
| Targeted Phase 5 discovery | Exit 0, 34 discovered/executed/passed, 3.062 s test time (3.618 s wall) |
| Repository checker, executed via `~/WinterGuard/tools/check.py` | Exit 0, 390 discovered/executed/passed, 43.201 s test time (44.043 s wall) |
| Full unittest discovery | Exit 0, 390 discovered/executed/passed, 42.417 s test time (43.150 s wall) |
| Existing tests | 356 earlier and 29 original Phase 5 tests retained and passed. No failures, errors or skips on any runner. |
| Phase 5 tests after remediation | 9 archive, 4 parameter, 10 experiment, 7 contract, 4 integration. Five new methods cover fraction lineage and the four aggregate statuses. |
| `python -m backend.demo` | Exit 0; Hansville 200, READY_FOR_REVIEW, audit intact |
| `python -m backend.phase3.demo` | Exit 0; LAB READY_FOR_REVIEW |
| `python -m backend.phase4.demo` | Exit 0; simulated CLOSED, 231 events, audit and event continuity retained |
| `python -m backend.phase5.demo` | Exit 0; nine paired studies, 28 journal events observed before reopening, tank replay equal, audit intact |

The new checks include wrong site/role, no session, episode expiry, rollback after SQL write, duplicate command receipt, simultaneous claims, cancellation before publication, unknown topology, missing values, unit conversion, packet tampering, contrary and null outcomes, and restart/replay. Contract tests use the repository's JSON Schema subset, not a certification tool. The existing regression fixture and physics kernels were not modified. This is software verification, **not independent field validation**.

**File-backed acceptance:** An additional disposable SQLite check injected a failed write after section updates, verified rollback and reopened the same file before session issuance. Generation, run, six audit entries and four journal events matched exactly. Two expected SESSION_ISSUED records followed fresh login. Replay added exactly one run, three audit entries and three journal events. Authorized receipt retries did not duplicate business entries. A subsequent reopen recovered two runs, eleven audit entries and seven journal events, with valid audit and unchanged scientific digest. Temporary files were removed. All 13 existing Phase 4 persistence tests passed. Separate HTTP replay of all nine studies reproduced all nine digests; eight COMPLETE results and one deliberately PARTIAL mask. No original numerical test expectations changed.

### Scientific content digests from the local demo

- `blower_loss`: `af5a2a2ed19f3b031a7dcedcb2f1def3912f23bad5a95fb1e5892a1458c6bec3`
- `cooling`: `416539de2b809400a018c870d168298c1203094364f5505c72555f6a73167df0`
- `freeze_hold`: `426f1fd405d57c39f7534fa47de4c27940631d583a424b02e1b03fc34acea3d0`
- `imposed_restriction`: `c5b17f9fe19d184dff2660d15bcc9a16aebc8fa893a57cb0753423d3803cdcfb`
- `masked_input`: `f52de68fcb17f5efbd3c468762887c50a9939a75e8bb60707551c3c87a421ee3`
- `moisture`: `991c9bd60c974f9724c9b290a7792fc01f1b15260502f96d19680a9f23d0c89f`
- `recovery`: `d3688298b523c470b677f4e6b790d03a2b2bb2d63e95159485251f257c8366c7`
- `restriction_from_phase`: `fa43adef6f43cb63c8dfd89656d95d42452cbd2701d4102a555452b5e3c1df03`
- `tank_inventory`: `e59d0a86099c7e6c3ec00c9b2afd3915c155dd0361310ef6fb96caffaa0271be`

## Change register and review

| File | Action | Local SHA-256 (before Git newline conversion) |
|---|---|---|
| `~/WinterGuard/backend/phase3/forecast.py` | Modified | `ce01048d7ccea0f07e74056f0f2d0884917ffbe6abf2c3341f5d792af5bc47ac` |
| `~/WinterGuard/backend/phase4/service.py` | Modified | `5c72f82dd50e668cc8061fafb85f18cd180212b89f09bcdf7f5540f7d11ed682` |
| `~/WinterGuard/backend/phase4/twin.py` | Modified | `4c3d7d20eef9a3c1aae79d9f6c788d0267d05bdaeb87e922359e9303400b40e1` |
| `~/WinterGuard/backend/phase5/__init__.py` | Created | `6f336c3b871a03ca7f5717ef0b203d2c39917a7d618ccf2d79552a4e04699b84` |
| `~/WinterGuard/backend/phase5/archive.py` | Created | `4c43a97fef25829f5002d1184f4d8016a9464bc122b0fac37c6b59193bd49199` |
| `~/WinterGuard/backend/phase5/demo.py` | Created | `c145b76a539afdf11b27e06aa4b91205c12e079b29a4736f7a80a1325513a744` |
| `~/WinterGuard/backend/phase5/experiments.py` | Created | `453ab6426ffcf38e12631b48123a5d1830072b4084a54f885d17e3d45064a308` |
| `~/WinterGuard/backend/phase5/parameters.py` | Created | `ce3e4353d3b434889a8a12d60ed5693f41d67a7a138d6883d06daf6c2da5dfca` |
| `~/WinterGuard/contracts/api/v2/hansville.v2.examples.json` | Created | `d920492e4a11e179fe8da94606d3c4b0e1e109343c7acdf2ae0c48681795753e` |
| `~/WinterGuard/contracts/api/v2/hansville.v2.schema.json` | Created | `0a2f6ef76b01bb6f50aaee5388aec6e206cac02aaadd24f714f53c9d03ba9206` |
| `~/WinterGuard/tests/test_phase5_archive.py` | Created | `0806cd066656ba6291920f0a3d44481813729b75d957ea59d2c2cbff2ca78341` |
| `~/WinterGuard/tests/test_phase5_contracts.py` | Created | `df83722c02880a14ad529dc1cfc107c870bdf5fbca57376397032f0a6659c8de` |
| `~/WinterGuard/tests/test_phase5_experiments.py` | Created | `bcfd5d6d54eb561a522614cdd2d7a88e9c66e215bbc5ad06860be94a7f175df5` |
| `~/WinterGuard/tests/test_phase5_integration.py` | Created | `9ee82e53264458e6b102adad7580e0825deda31a2dff0d62444db4f5e8204b2b` |
| `~/WinterGuard/tests/test_phase5_parameters.py` | Created | `831d2ece5232f715418d4b230191b42acdedfc386dec6de4d1cebf76e5560210` |
| `~/WinterGuard/docs/phase5/hansville-runbook.md` | Created | This report; self-hash omitted |

The earlier specification and audit documents are outside this release. The frontend guide is an additional handoff deliverable. No raw data, equipment control or infrastructure changes are included.

**Differences and limits.** Only the current vetted 2024 intake shape is supported; no multi-revision server, source PDF verification, transfer ledger, direct site SCFM conversion, direct vapor-to-ice calculation, arbitrary geometry editor, coupled site prediction, real blockage localization, time-to-blockage, field uncertainty distribution or recovery approval. The present tank model uses explicit nonnegative net additions, not separate withdrawals. Imposed restriction uses local loss, recovery uses rewarming, and pressure is a fixed-flow diagnostic. Dynamic switching uses the phase primitive without resetting enthalpy. No safety decision can use this demonstration alone. The demo exercises an archive, not a live SCADA feed.

**Hackathon sequence:** confirm display rights; select the historical archive, show a zero and a missing reading, verify the tank headroom, demonstrate the parcel freeze and small additional pressure effect, contrast the imposed loss, then show the masked refusal and replay. Switch explicitly to LAB for any connected-network and operator workflow. Have domain and integration reviewers confirm the input catalog, uncertainty wording, deliberate scope boundaries and disclosure rules before public display. Next engineering inputs are surveyed routes and sections, gas basis and calibration, time-aligned weather and liquid-transfer evidence, actual blower curves and independent winter observations.

**Rollback:** stop and isolate the opt-in instance, preserve its checkpoint and audit read-only, restore the prior build and its own compatible database. Reverse only the changes in this register. Never feed active Phase 5 jobs to an older worker. Repeat legacy tests and demos before resuming use.
