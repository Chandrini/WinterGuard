# Hansville archive and winter experiments: frontend integration

**First screen:** load the 2024 archive, not live telemetry. A user can inspect historical observations without declaring weather. Simulations are a separate, opt-in exercise requiring current duty authorization. The API cannot supply surveyed pipe routes, current plant status, field-validated forecasts, automatic incident closure or equipment control.

Use branch `backend-phase-3`. From a clean checkout, run `git fetch origin`, then `git switch backend-phase-3` (or `git switch --track origin/backend-phase-3` if needed). Confirm the release commit with the integrator. See the [local setup and demo](hansville-runbook.md), [versioned schema](../../contracts/api/v2/hansville.v2.schema.json), [HTTP examples](../../contracts/api/v2/hansville.v2.examples.json) and [shared run types](../../contracts/api/v2/operations.v2.schema.json). Use the schema's named `$defs` per `x-routes`, not the top-level document as a single payload validator.

## 1. Architecture and screen ownership

```mermaid
flowchart TD
  CSV[Original CSVs and source notes] --> P2[Phase 2 typed observations and partial facility]
  P2 --> A[Phase 5 archive and revisioned fields]
  A --> History[Inventory and history views]
  A --> Packet[Selected evidence and named exercise inputs]
  Catalog[Explicit parameter catalog] --> Packet
  Packet --> Gate[Phase 3 membership and weather authorization]
  Gate --> Runs[Phase 4 snapshot and managed run]
  Runs --> Adapter[Hansville component experiment]
  Adapter --> Kernels[Existing gas, thermal, phase and hydraulic kernels]
  Kernels --> Record[Result, audit, event journal and SQLite]
  Record --> Views[Trial results and replay]
  Lab[Separate synthetic LAB instance] --> Legacy[Original S0 to S5 coupled solver]
  Lab --> Ops[Virtual streams, diagnostics, incidents and worker inspection]
```

Each v2 instance binds one facility. Select the trusted instance first, not merely a different URL slug. Keep session, cache, event cursor and task context separate by instance and user. The Hansville factory registers no live sensors; no quarterly record becomes a fresh sensor measurement. The new adapter consumes selected archival fields, checks explicit experiment recipes and dispatches bounded calculations. Ordinary synthetic runs still dispatch through the existing coupled solver.

| Screen | Integration |
|---|---|
| Facility overview | Use `archive` counts, rounds, inventory, source manifest, capabilities and unknown parameters. The older v1 facility summary is not the full historical archive. |
| Digital twin | Use historical rows, equipment groups and evidence drawers. Keep the separate existing `twin/{target}` as-known operational view distinct. Empty live evidence is expected. |
| Winter laboratory | Hansville uses the preparation and start flow below. LAB remains the two-well `synthetic-regression-v1` S0–S5 exercise. Never merge their results. |
| Simulated live monitoring and sensor diagnostics | Existing LAB streams, feed and diagnostics only. Archive flags describe historical data quality, not a current sensor fault. |
| Alerts, incidents, worker tasks and inspections | Existing Phase 3–4 authorized workflows. An archive run neither opens a case nor supplies sign-off. Never auto-close incidents; preserve the human inspection and authorization gates. |
| Analytics and reports | Read archive comparisons inside the run and preserve its limitations, input evidence and digest. Keep existing v1 reports and operational analyses separate. |

## 2. Transport and session requirements

The server binds loopback only, by default `127.0.0.1` on a dynamically assigned port. Use the URL returned by the hosting application. The URLs below are exact paths relative to that base. No query parameters are supported. The demo starts and closes its own server; it is not a permanent launch endpoint. For a browser use a trusted same-origin integration or development proxy. Do not assume cross-origin preflight support or send credentials to a user-selected origin.

All three routes require exactly one `Authorization: Bearer <server-issued session>` header, an authenticated facility member and the **current human duty supervisor** (supervision department and current duty identity). Sector membership alone is insufficient. There is no login or token-issuance HTTP API here. Obtain a session through the trusted host. Keep credentials in memory, never in source, URLs, logs, screenshots or persisted UI state. Discard private cached records on logout or role changes. GETs have no body. POSTs require `Content-Type: application/json`, a JSON object, finite values and a maximum body of 65,536 bytes. Do not send bearer headers to other origins.

## 3. Three additional endpoints

Examples were captured from the local HTTP exercise. **Overview and page responses below are projections**: omitted keys are not null. Request and receipt are complete. Never hardcode a revision, selection, server port, session, run ID or weather episode from a sample.

### GET `/v2/hansville-landfill/archive`

Duty only; no path variables or body. Discover the pinned revision, available families, capabilities, survey gaps and trusted catalog before rendering forms. No active weather episode required.

```http
GET /v2/hansville-landfill/archive HTTP/1.1
Authorization: Bearer <server-issued session>
```

**200 excerpt** (one template shown):

```json
{
  "facility": "hansville-landfill",
  "dataset_scope": "hansville-2024-monitoring",
  "scope": "ARCHIVE",
  "revision": "1184f92b2c714b78bf8151bb24f8f2fffeccc0754e6da0313614db55780d3b74",
  "model_version": "hansville-component-v1",
  "counts_by_family": {
    "blower": 8,
    "condensate": 10,
    "history": 15,
    "inventory": 33,
    "wells": 84
  },
  "experiment_catalog_version": "6b01e625b250dc99b14cf711a803c1ea06a967b0b9a78a78e14b255c5329344b",
  "provenance": [
    "REAL",
    "DERIVED",
    "ASSUMED",
    "GENERATED",
    "SIMULATED",
    "UNAVAILABLE"
  ],
  "topology": {
    "state": "INCOMPLETE",
    "connectivity_known": false,
    "solver_edges": [],
    "network_prediction": "UNAVAILABLE"
  },
  "experiment_templates": {
    "tank_inventory": {
      "anchors": [
        "observed_volume_gal",
        "capacity_gal"
      ],
      "rationale": "Isolate a single mechanism in a small test parcel or component; illustrative forcing, not estimated Hansville conditions.",
      "schedule": "inventory",
      "selections": {
        "challenge": {
          "inflow": 50
        },
        "reference": {
          "inflow": 0
        }
      },
      "specs": {
        "inflow": {
          "bounds": [
            0,
            1000
          ],
          "component": "tank_inventory",
          "group": "condensate",
          "provenance": "ASSUMED",
          "source": "controlled_demo_v1",
          "status": "EXERCISE_ONLY",
          "uncertainty": "unquantified; discrete sensitivity only",
          "unit": "US gal/day"
        }
      }
    }
  }
}
```

Also read `source_manifest`, `rounds`, `quality`, `capabilities`, `unavailable_parameters` and `licenses_or_review_notes`. `experiment_templates` is a map keyed by experiment family. A template is not evidence of actual plant capability. Errors: 401/403 for session, role or facility; 404 if the archive adapter is absent; 405 for the wrong GET/POST method; 429 when rate limited.

### GET `/v2/hansville-landfill/archive/{revision}/{family}/{selector}/{offset}/{limit}`

Duty only. Use the **64-character lowercase hex revision from discovery**, one of the five family keys below, and `all` or a canonical inventory asset ID. Use `all` for unlinked history. `offset` is a zero-based decimal integer from 0 to 999999, `limit` from 1 to 50. Use `next_offset` until it is null; zero is a valid offset. Do not infer missing rows or compute totals from an incomplete page. If the revision changes, discard all pages for the prior revision and reselect evidence.

```http
GET /v2/hansville-landfill/archive/1184f92b2c714b78bf8151bb24f8f2fffeccc0754e6da0313614db55780d3b74/condensate/COND-TANK-1/4/1 HTTP/1.1
Authorization: Bearer <server-issued session>
```

**200 excerpt** (two fields shown):

```json
{
  "facility": "hansville-landfill",
  "revision": "1184f92b2c714b78bf8151bb24f8f2fffeccc0754e6da0313614db55780d3b74",
  "family": "condensate",
  "items": [
    {
      "row_id": "49160a4d3e0a8e24ae990cbcc1d392e079e23fe3b62c8b251cb6c6ae24b3f530",
      "asset_id": "COND-TANK-1",
      "quarter": "Q4_2024",
      "time": {
        "local_date": "2024-12-26",
        "precision": "day",
        "source_text": "2024-12-26",
        "utc": null
      },
      "source_refs": [
        {
          "citations": [
            [
              "Q4_Annual_2024",
              "15"
            ]
          ],
          "family": "condensate",
          "logical_record": 9,
          "manifest_id": "65d53b2f55310cd0d5db2309c360bd8e7360a83960413ef26b1743a7e49480e9",
          "note": null,
          "page": "15",
          "paired": true,
          "report": "Q4_Annual_2024"
        }
      ],
      "flags": [
        "APPROXIMATE"
      ],
      "raw_data_type": "REAL;DERIVED_FILL_FRACTION",
      "fields": {
        "observed_volume_gal": {
          "basis": null,
          "eligible": true,
          "field_id": "4839243d8c165c74869ea112d5d07c8e3d8d68a979d1fa448c476c6f3959e8be",
          "input_ids": [
            "4839243d8c165c74869ea112d5d07c8e3d8d68a979d1fa448c476c6f3959e8be:raw"
          ],
          "interval": null,
          "kind": "observed_volume_gal",
          "method_id": "V_gal * 0.003785411784",
          "quality_flags": [
            "APPROXIMATE"
          ],
          "raw_unit": "gal",
          "raw_value": "900",
          "source_class": "REAL",
          "source_refs": [
            "49160a4d3e0a8e24ae990cbcc1d392e079e23fe3b62c8b251cb6c6ae24b3f530",
            "observed_volume_gal"
          ],
          "status": "AVAILABLE",
          "uncertainty": "unquantified",
          "unit": "m3",
          "value": 3.4068706056,
          "value_class": "DERIVED"
        },
        "observed_fill_fraction": {
          "basis": null,
          "eligible": true,
          "field_id": "cc25af8e763b9703c145de6ef84fd32f0ac15240786b9a4820afafa270f2d495",
          "input_ids": [
            "4839243d8c165c74869ea112d5d07c8e3d8d68a979d1fa448c476c6f3959e8be",
            "041b10f96a31481e6244121f52570365a0ef500e5fbda81355fdcad5bbd32aa3"
          ],
          "interval": null,
          "kind": "observed_fill_fraction",
          "method_id": "observed_volume_gal / capacity_gal",
          "quality_flags": [
            "APPROXIMATE"
          ],
          "raw_unit": "1",
          "raw_value": "0.45",
          "source_class": "DERIVED",
          "source_refs": [
            "49160a4d3e0a8e24ae990cbcc1d392e079e23fe3b62c8b251cb6c6ae24b3f530",
            "observed_fill_fraction"
          ],
          "status": "AVAILABLE",
          "uncertainty": "unquantified",
          "unit": "1",
          "value": 0.45,
          "value_class": "DERIVED"
        }
      }
    }
  ],
  "next_offset": null
}
```

A full row includes `facility`, `revision`, `family`, `semantic_key`, `content_hash`, `port`, `raw` and the evidence fields shown above. Inventory rows also have `asset`. Some rows have `diagnostics`. For an eligible derived tank fraction, `input_ids` is observed-volume ID then capacity ID, both in that row. A conversion with a `:raw` input refers to its original token. Use the field ID, not that suffix, as an experiment anchor. Errors: 409 `ARCHIVE_REVISION`, 404 unknown family or inventory selector, 422 invalid numeric bounds, plus common auth and transport errors. An empty valid page returns `items: []`, not a measured zero.

### POST `/v2/hansville-landfill/archive-experiments`

Duty only. **Prepares a managed run; it does not execute it.** No query or additional path parameters. Require the user's explicit review of the historical anchor, hypothetical selections and their units. A valid active exercise episode is required; use the existing authorized `POST /v1/weather` workflow, not a weather observation invented by the browser. For example, the demo submits `event_id: "exercise"`, `action: "declare"` and `at` as its clock's canonical UTC timestamp. Never declare automatically when loading history.

```http
POST /v2/hansville-landfill/archive-experiments HTTP/1.1
Authorization: Bearer <server-issued session>
Content-Type: application/json
```

**Exact request body:**

```json
{
  "operation_id": "prepare_tank_inventory",
  "revision": "1184f92b2c714b78bf8151bb24f8f2fffeccc0754e6da0313614db55780d3b74",
  "target": "COND-TANK-1",
  "anchors": [
    "4839243d8c165c74869ea112d5d07c8e3d8d68a979d1fa448c476c6f3959e8be",
    "041b10f96a31481e6244121f52570365a0ef500e5fbda81355fdcad5bbd32aa3"
  ],
  "scenario": "tank_inventory",
  "parameter_version": "6b01e625b250dc99b14cf711a803c1ea06a967b0b9a78a78e14b255c5329344b",
  "weather_id": "exercise",
  "schedule": {
    "kind": "inventory",
    "elapsed_days": [
      1,
      3,
      7
    ]
  },
  "variants": [
    {
      "id": "control",
      "selection": "reference"
    },
    {
      "id": "trial",
      "selection": "challenge"
    }
  ]
}
```

**201 response** (an identical authorized retry returns 200 with the original receipt):

```json
{
  "id": "eb496f51336f4f07be037e45166375f9",
  "version": 1,
  "state": "PREPARED",
  "snapshot": "82b837f6170f295f95672e65e1cea1c2876a72f7c3a63f6db71931bc5f506030",
  "replay_of": null
}
```

All request fields are required; do not add arbitrary parameter values. `operation_id` identifies a single intent for this principal; reuse only for an identical retry. Identifiers use 1–64 letters, digits, underscores or hyphens. `target` must be active; `network` is not a valid archive target. `anchors` contains one or two distinct field IDs from the same target and row. `revision` and `parameter_version` come from the overview. `scenario` names the template. `weather_id` identifies the active episode, not the historical observation date. Each variant has a unique `id` and named `selection`. Send 2–8 variants, `control` first, changing one input relative to the control per trial. Render `specs` with unit, bounds, component, source, status and uncertainty plus the template rationale. Send catalog keys only, not a value slider with invented combinations.

Errors include 403 `NO_EXTREME_WEATHER`, 409 `OPERATION_CONFLICT` or `ARCHIVE_REVISION`, 422 `INVALID_PAYLOAD` for malformed requests, mismatched fields, unsupported recipes or stale parameter version, 503 for unavailable auditing/publication and 507 for capacity. A present but scientifically missing reading can instead yield an UNAVAILABLE result after start.

## 4. Operate the laboratory

### Choose the evidence and exercise

| Family key | Qualified input | Schedule | What the chart means |
|---|---|---|---|
| `cooling` | Gas temperature | point | Temperature drop, freezing margin and saturation pressure at a prescribed endpoint, not a cooling rate. |
| `moisture` | Gas temperature | point | Equilibrium condensation of an independent dry parcel; no site production rate. |
| `tank_inventory` | `COND-TANK-1`, same-row `observed_volume_gal` and `capacity_gal` | inventory | Approximate initial inventory plus hypothetical net addition; no overflow model. |
| `freeze_hold` | Gas temperature | thermal | Cooling and capture followed by closed water phase change at a specified wall. |
| `restriction_from_phase` | Gas temperature | thermal | Dry, liquid and phase-mixture pressure losses in an assumed test section. Only the difference from liquid relates to phase change. |
| `imposed_restriction` | Gas temperature | point | Specified extra local loss, not inferred ice. |
| `blower_loss` | `BLOWER-COMP` inlet `system_pressure_inH2O` | point | Signed gauge suction, not a blower curve or measured throughput. |
| `recovery` | Gas temperature | thermal | Continue the same parcel under a switched boundary. No safety clearance. |
| `masked_input` | Gas temperature | point | Intentionally withhold temperature; expect PARTIAL coverage. |

Use either one `wellhead_temp_F` field from `wells` or one `gas_temp_F` field from `blower` for the gas-temperature families. Do not mix timestamps. Show original quality flags and `eligible`; the server decides applicability. Supported schedule objects:

- `{"kind":"point"}`: independent endpoints, no invented time axis.
- `{"kind":"inventory","elapsed_days":[1,3,7]}`: 1–40 strictly increasing positive integers, maximum 365.
- `{"kind":"thermal","dt_s":60,"steps":20}`: 30, 60 or 120 seconds; 1–40 steps. Recovery's catalog switch must align with a step boundary before the end. Do not extend the horizon silently.

### Start and retrieve (existing Phase 4 routes)

Use the returned receipt, not the example IDs. The example below refers to the same captured preparation:

```http
POST /v2/hansville-landfill/runs/eb496f51336f4f07be037e45166375f9/start HTTP/1.1
Authorization: Bearer <server-issued session>
Content-Type: application/json

{"operation_id": "start_eb496f51336f4f07be037e45166375f9", "expected_version": 1}
```

A 201 start receipt acknowledges the RUNNING claim, **not** a successful solver outcome. A 200 retry is the original receipt, not a new run. Follow with `GET /v2/hansville-landfill/runs/eb496f51336f4f07be037e45166375f9`. **200 excerpt** from that run:

```json
{
  "id": "eb496f51336f4f07be037e45166375f9",
  "state": "COMPLETED",
  "version": 3,
  "snapshot": "82b837f6170f295f95672e65e1cea1c2876a72f7c3a63f6db71931bc5f506030",
  "result_digest": "5f63482448eaca084574e11179d7f87d2ff13b1951fad0bbba518f3d226f4238",
  "result": {
    "run_id": "eb496f51336f4f07be037e45166375f9",
    "scenario": "tank_inventory",
    "status": "SIMULATED",
    "aggregate_status": "COMPLETE",
    "provenance": "SIMULATED",
    "approval": "NOT_GRANTED",
    "variants": {
      "control": {
        "status": "SIMULATED",
        "outputs": {
          "elapsed_days": 7,
          "volume_gal": 900.0,
          "headroom_gal": 1100.0,
          "fill_fraction": 0.45,
          "initial_headroom_gal": 1100.0,
          "initial_fill_fraction": 0.45
        },
        "checks": {
          "inventory_gal": {
            "residual": 0.0,
            "tolerance": 1e-09,
            "passed": true
          }
        },
        "series": [
          {
            "elapsed_days": 1,
            "volume_gal": 900.0,
            "headroom_gal": 1100.0,
            "fill_fraction": 0.45
          },
          {
            "elapsed_days": 3,
            "volume_gal": 900.0,
            "headroom_gal": 1100.0,
            "fill_fraction": 0.45
          },
          {
            "elapsed_days": 7,
            "volume_gal": 900.0,
            "headroom_gal": 1100.0,
            "fill_fraction": 0.45
          }
        ],
        "refinement": null,
        "restriction_origin": "NONE",
        "ice_inference": false,
        "not_evaluated": [
          "energy_j",
          "parcel_kg",
          "pool_kg",
          "water_kg"
        ],
        "changed": []
      },
      "trial": {
        "status": "SIMULATED",
        "outputs": {
          "elapsed_days": 7,
          "volume_gal": 1250.0,
          "headroom_gal": 750.0,
          "fill_fraction": 0.625,
          "initial_headroom_gal": 1100.0,
          "initial_fill_fraction": 0.45
        },
        "checks": {
          "inventory_gal": {
            "residual": 0.0,
            "tolerance": 1e-09,
            "passed": true
          }
        },
        "series": [
          {
            "elapsed_days": 1,
            "volume_gal": 950.0,
            "headroom_gal": 1050.0,
            "fill_fraction": 0.475
          },
          {
            "elapsed_days": 3,
            "volume_gal": 1050.0,
            "headroom_gal": 950.0,
            "fill_fraction": 0.525
          },
          {
            "elapsed_days": 7,
            "volume_gal": 1250.0,
            "headroom_gal": 750.0,
            "fill_fraction": 0.625
          }
        ],
        "refinement": null,
        "restriction_origin": "NONE",
        "ice_inference": false,
        "not_evaluated": [
          "energy_j",
          "parcel_kg",
          "pool_kg",
          "water_kg"
        ],
        "changed": [
          "inflow"
        ]
      }
    },
    "comparisons": [
      {
        "variant": "trial",
        "quantity": "volume_gal",
        "unit": "US gal",
        "before": 900.0,
        "after": 1250.0,
        "delta": 350.0,
        "provenance": "SIMULATED"
      },
      {
        "variant": "trial",
        "quantity": "headroom_gal",
        "unit": "US gal",
        "before": 1100.0,
        "after": 750.0,
        "delta": -350.0,
        "provenance": "SIMULATED"
      },
      {
        "variant": "trial",
        "quantity": "fill_fraction",
        "unit": "1",
        "before": 0.45,
        "after": 0.625,
        "delta": 0.175,
        "provenance": "SIMULATED"
      },
      {
        "variant": "trial",
        "quantity": "initial_headroom_gal",
        "unit": "US gal",
        "before": 1100.0,
        "after": 1100.0,
        "delta": 0.0,
        "provenance": "SIMULATED"
      },
      {
        "variant": "trial",
        "quantity": "initial_fill_fraction",
        "unit": "1",
        "before": 0.45,
        "after": 0.45,
        "delta": 0.0,
        "provenance": "SIMULATED"
      }
    ],
    "output_units": {
      "elapsed_days": "day",
      "fill_fraction": "1",
      "headroom_gal": "US gal",
      "initial_fill_fraction": "1",
      "initial_headroom_gal": "US gal",
      "volume_gal": "US gal"
    },
    "limitations": [
      "Isolated exercise, not site prediction or control.",
      "Only listed balances evaluated. Cooling duty and gas-wall coupling not solved.",
      "Fixed flow loss is not a throughput forecast. No safety inference."
    ],
    "unsupported": [
      "network",
      "blockage location",
      "time to blockage",
      "field validation"
    ]
  }
}
```

Also surface `configuration.archive_packet` (frozen evidence, scenario inputs, source manifest, template and generated forcing), `result.input_evidence`, `assumptions`, `generated_conditions`, `quality_flags`, `tested_ranges`, `uncertainty` and `scientific_digest`. The as-known snapshot is operational context, not the 2024 initial sensor state. `result_digest` covers the report; compare `scientific_digest` for equivalent science on replay. Read the paired `comparisons` array; the separate legacy ice comparison and intervention routes return 409 for archive studies. A tested min/max is not a confidence interval.

| Managed state | UI action |
|---|---|
| PREPARED | Confirm reviewed settings before Start. A receipt ID is not measured evidence. |
| RUNNING | Show progress; re-fetch on a notification or bounded backoff. Do not keep resubmitting. |
| COMPLETED or UNAVAILABLE | Read `result.aggregate_status`, then each variant; neither state describes every trial. |
| FAILED | Show the failure reason. Never chart a failed numerical state. |
| CANCELLED or INTERRUPTED | No completed prediction. Show state, reload the run and offer only authorized actions. |

**Coverage:** COMPLETE = all variants simulated; PARTIAL = mixed simulated and unavailable; UNAVAILABLE = none supported; FAILED = no scientific result published. The older `result.status` tracks control availability. An unsupported trial with a completed control still returns COMPLETED with PARTIAL coverage. If control is unavailable but a trial is supported, coverage can be PARTIAL with managed state UNAVAILABLE; suppress deltas. Earlier stored reports may lack the aggregate property. Show “coverage not reported” and inspect variants. Empty `checks` means no evaluated balance; inspect `not_evaluated`. For actual partial, unavailable and deliberately induced failure excerpts see `run_status_excerpts` in the [examples](../../contracts/api/v2/hansville.v2.examples.json).

For cancel or replay, POST to the same run with `/cancel` or `/replay` instead of `/start`, using the latest `expected_version` and a new `operation_id`. Cancel a PREPARED or RUNNING job. Replay of an eligible terminal run returns a separate PREPARED run and requires the original eligible episode, compatible version and evidence. Do not alter a stored record. A lost response may follow a committed operation; reconcile with the run first. Existing authenticated events and finite SSE can signal updates; save the visible cursor, reconnect and deduplicate. Browser EventSource does not accept custom bearer headers; use an authenticated fetch stream or the events page, never a token in a query string.

## 5. Evidence and display rules

Load all pages for each relevant family; key rows by revision and `row_id`, assets by facility and `asset_id`. Never treat a row number, alias or quarter as an asset key.

| Family | Expected rows | Suggested display |
|---|---:|---|
| `inventory` | 33 | Show `asset.category_raw`, `granularity`, `map_aliases`, `status_as_recorded`, location and missing fields. Two retired entries; do not treat groups or nominal pipe categories as individual surveyed assets. |
| `wells` | 84 | Four rounds of 13 vertical wells R-1 through R-13 and eight horizontal points TD-1 plus TR-1 through TR-7. Show the TR-4 category difference. The Q3 round spans two dates. |
| `blower` | 8 | Four inlet/outlet pairs on the station. Do not assign to an individual machine or claim a simultaneous energy balance. |
| `condensate` | 10 | Tank, sump and retirement records. Distinguish the reported S-2 range from a scalar; do not carry an October level into December. |
| `history` | 15 | Narrative timeline using `raw`, date precision and citation. Not additional point measurements. |

Render `time.source_text` with its precision. Null UTC is unknown, not midnight. For each field show original token and unit, normalized value and unit, basis, method, parent IDs, quality flags and row citation (`report`, `page`, `logical_record`, `manifest_id`). Keep source page strings intact. No verified measurement uncertainty should be inferred from display precision. An eligible REAL zero is zero; `NOT_AVAILABLE` is missing; `RANGE` uses both interval endpoints. Distinguish “no observation for this date” from “field not reported” and from “not loaded yet”.

| Badge text | Visual treatment and source |
|---|---|
| REAL · recorded | Solid blue, document icon; `source_class` for the original token, not a guarantee of calibration. |
| DERIVED · calculated | Teal, formula icon; `value_class`, parent fields and method. Tank fractions are derived even if a raw token exists. |
| ASSUMED · exercise only | Amber outlined label; catalog selections plus unit, rationale, ranges and source. |
| GENERATED · scenario boundary | Purple dashed line; model schedule or prescribed forcing, not measured weather. |
| SIMULATED · not a prediction | Distinct chart panel with run ID and assumptions. Never present as live readings. |
| UNAVAILABLE · no supported value | Gray text with a reason and chart gap. Never zero-fill, interpolate or color as healthy. |

Use labels and icons as well as color. There are no solver edges or verified coordinates. Do not draw fictional connections, surveyed pipe sections or an ice location. A pressure drop at fixed flow is not a network throughput prediction. Report no exact time to blockage. Ice and liquid geometry in an experiment applies only to a hypothetical section. Archive results cannot approve access, actuate equipment or close an incident.

## 6. Small TypeScript client (illustrative, no dependencies)

The types are read-side subsets, not additional wire fields. Use the schema when validating complete records. `trustedFetch` below is the host's authenticated same-origin fetch wrapper, which attaches the single bearer header and rejects cross-origin redirects. Do not cache historical records across identities or trusted instances.

```ts
type Coverage = 'COMPLETE' | 'PARTIAL' | 'UNAVAILABLE' | 'FAILED';
type Quantity = {
  field_id: string; status: 'AVAILABLE' | 'RANGE' | 'NOT_AVAILABLE';
  value: number | null; interval: [number, number] | null; unit: string;
  source_class: string; value_class: string; eligible: boolean;
};
type Row = { row_id: string; asset_id: string | null; fields: Record<string, Quantity> };
type Page = { items: Row[]; next_offset: number | null; revision: string };
type Receipt = { id: string; version: number; state: string };
type Variant = {
  status: 'SIMULATED' | 'UNAVAILABLE'; reason?: string;
  outputs: Record<string, number>; series: Record<string, number>[];
};
type Run = Receipt & { result?: {
  aggregate_status?: Coverage; reason?: string; variants?: Record<string, Variant>;
  output_units?: Record<string, string>; limitations?: string[];
} };

function client(trustedFetch: typeof fetch) {
  const prefix = '/v2/hansville-landfill/';
  async function send<T>(path: string, body?: object): Promise<T> {
    const response = await trustedFetch(prefix + path, {
      method: body ? 'POST' : 'GET', cache: 'no-store', redirect: 'error',
      headers: body ? {'Content-Type':'application/json'} : {},
      body: body ? JSON.stringify(body) : undefined
    });
    const data = await response.json();
    if (!response.ok) throw Object.assign(new Error(data.error), {
      status: response.status, code: data.code
    });
    return data as T;
  }
  return {
    overview: () => send<Record<string, unknown>>('archive'),
    async rows(revision: string, family: string, selector = 'all') {
      const rows: Row[] = [];
      let offset: number | null = 0;
      while (offset !== null) {
        const page: Page = await send<Page>(
          `archive/${revision}/${family}/${selector}/${offset}/50`);
        if (page.revision !== revision) throw new Error('Reload archive');
        rows.push(...page.items);
        offset = page.next_offset;
      }
      return rows;
    },
    prepare: (reviewedBody: object) => send<Receipt>('archive-experiments', reviewedBody),
    start: (run: Receipt, operationId: string) => send<Receipt>(`runs/${run.id}/start`, {
      operation_id: operationId, expected_version: run.version
    }),
    run: (id: string) => send<Run>(`runs/${id}`)
  };
}

function fieldText(q: Quantity) {
  if (q.status === 'RANGE' && q.interval) return `${q.interval.join('–')} ${q.unit}`;
  if (q.status !== 'AVAILABLE' || q.value === null) return 'Not reported';
  return `${q.value} ${q.unit} · ${q.value_class}`;
}
function resultPanel(run: Run) {
  const result = run.result;
  return {
    lifecycle: run.state, coverage: result?.aggregate_status ?? 'Not reported',
    warning: result?.reason ?? result?.limitations?.join(' '),
    cards: Object.entries(result?.variants ?? {}).map(([label, v]) =>
      v.status === 'UNAVAILABLE'
        ? { label, message: v.reason ?? 'Unavailable', points: [] }
        : { label, values: v.outputs, units: result?.output_units, points: v.series })
  };
}
```

Use only server-returned IDs and known family keys. Render a skeleton until loading finishes, cancel stale views when the user changes facilities and show retry on network errors. Render an empty table only after a successful empty response. For day-indexed inventory plot `elapsed_days` vs `volume_gal`; for thermal traces plot `elapsed_s` vs `ice_kg` and `liquid_kg`. Display units and separate control/trial labels. Plot pressure endpoints as bars, not invented time histories. Honor `restriction_origin` and `ice_inference`. Keep warnings beside results; show scenario inputs before and after submission.

## 7. Error handling and acceptance

Actual error bodies, in order: unauthenticated 401, non-duty 403, wrong revision 409 and invalid page limit 422:

```json
[
  {
    "error": "valid server-issued session required",
    "code": "AUTHENTICATION_REQUIRED"
  },
  {
    "error": "request not accepted",
    "code": "NOT_AUTHORIZED"
  },
  {
    "error": "request not accepted",
    "code": "ARCHIVE_REVISION"
  },
  {
    "error": "request not accepted",
    "code": "INVALID_PAYLOAD"
  }
]
```

Each request returns one error object, not the example array. On 401/403 refresh session or verify role/episode with the host. On 404 check instance, route and resource; 405 check method. On 409 reload version/revision or resolve a reused operation ID. On 413 reduce the request, 422 correct JSON/selection/bounds, 429 back off. For 500/503/507 reconcile state and ask the host to investigate service, audit or capacity; do not loop writes. Never show a failed retrieval as zero inventory.

- [ ] Duty user loads ARCHIVE; absent, expired and non-duty sessions have no archive access.
- [ ] Follow offsets to null, including the second wells page. Verify 150 rows and all five counts, 13 vertical and eight horizontal monitoring points.
- [ ] Verify all six badges, raw/normalized units and citations. Trace the 0.45 tank fraction to its two actual fields.
- [ ] Check 28 missing flows and 28 missing static pressures; TD-1 Q1 zero stays visible. Never infer unknown topology or a missing historical date.
- [ ] Test an expired revision, invalid selection, duplicate retry, absent episode and a slow or lost response.
- [ ] Review assumptions, prepare, start, fetch and replay. Compare the tank trial's 1,250 US gal endpoint with 900 US gal control at day seven.
- [ ] Exercise COMPLETE, PARTIAL (masked input), UNAVAILABLE (missing volume) and FAILED (fixture excerpt). Render unavailable outputs as gaps.
- [ ] Keep LAB monitoring, alerts, worker actions and human closure gates unchanged; no experiment populates live readings or operational approval.
