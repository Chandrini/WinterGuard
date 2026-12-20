# WinterGuard — Integrated Phase 2 Engine Contract

Builds strictly on Phase 1 ([contracts/README.md](README.md)), Phase 2A ([physics/data/](../physics/data/__init__.py)), and Phase 2B ([contracts/phase2b_partial_facility.md](phase2b_partial_facility.md)) without modifying Phase 1, Phase 2A, Phase 2B, or `data reference/`.

## 1. Provenance & Facility Isolation
- Every Phase 2 output preserves `DataClass` (`REAL`, `DERIVED`, `GENERATED`, `SIMULATED`) or returns `UnavailableResult` when required source evidence or physical geometry is absent.
- `PartialFacility` (Hansville) and `SyntheticRegressionFacility` (Phase 1 regression fixture) remain strictly separated; synthetic results are never substituted into unavailable Hansville calculations.
- Hansville spatial pipe-network hydraulics, spatial pipe-wall/soil thermal profiles, actual condensation rates, low-point pool depths, Sump `S-2` gallon volume, ice blockage forecasts, and network-wide winter predictions remain `UNAVAILABLE` without surveyed geometry/evidence.

## 2. Physics Output Units (SI)
- **Gas:** pressure in `Pa` (gauge vs. absolute explicitly labelled; raw `inH2O` preserved), mass flow in `kg/s`, volumetric standard flow in `SCFM` until standard/composition evidence exists.
- **Thermal:** temperatures in `K` / `degC`, heat rate in `W`, stored energy in `J`.
- **Condensate & Freezing:** saturation pressure in `Pa`, mass in `kg`, volume in `m3`, drainage rate in `kg/s`, ice fraction in `[0, 1]`, effective flow area in `m2`.
- **Coupled Step (`physics/network/coupled.py`):** iterates `hydraulics → thermal → condensate → freezing` from copied prior state and commits once per converged step (or outputs `UNAVAILABLE`).

## 3. Simulation, Risk & Backend APIs
- **Scenarios 0–5 (`simulation/engine.py`):** component-level hypothetical sensitivity on Hansville anchors vs. full coupled network baseline/disrupted comparison on `SyntheticRegressionFacility`.
- **Risk & Interventions (`simulation/risk.py`):** deterministic physics margins, spent energy accounting, re-ranking after ineffective responses, and withholding unsupported heating/blockage advice.
- **Backend API (`backend/api.py`, `backend/store.py`):** local versioned store (`expected_version`, idempotency key, `(run_id, variant, asset_id, step)` dedup), server-side sector/role enforcement (`401`/`403`/`409`/`422`), `explicit_declaration_only` extreme-weather gate, and `READY_FOR_REVIEW` stop boundary.
- **Hardening (18 Dec 2026, uncommitted):** HTTP identity comes only from an injected server-side bearer-session resolver; `X-Actor-*` headers are ignored and the local server binds only to loopback. Observations use the shared v1 validator, canonical UTC and monotonic `(run_id, variant, asset_id)` ordering. Review requires the currently assigned human, same-run evidence newer than the incident and no newer than review time. Simulations and reports are duty-only; simulation inputs are allowlisted and bounded, failures return `503 UNAVAILABLE`, and mutations are serialized.
- **Final remediation (18 Dec 2026, uncommitted; see docs/phase2-remediation.md):**
  - Whole-stream convention: gas edge flows are wet mass flows at the pipe inlet; outlet = inlet - condensation; condensation is a sink at the downstream node in the hydraulic balance; junctions conserve dry gas and mix vapour; checked per pipe, per junction and system-wide (`stream:mass_balance`).
  - Hydraulics: statically determinate bridges carry exact mass-balance flows; iterated (loop / multi-boundary) flows at or below `flow_resolution_kg_s` are reported in `unresolved_edges` and treated as stagnant, never as gas sources.
  - Retention: liquid is retained only in a single interior profile sag (or an explicitly labelled hypothetical pool length); sloping pipes free-drain to their lower node; capacity/blockage and pump over-discharge return `CoupledStepResult.rejection_details` without committing state.
  - Correlations: Buck 0..50 C (liquid) and -80..0 C (ice); gas cp from GRI-Mech 3.0 NASA-7, conductivity fitted to NIST, per-species ranges in `SPECIES_PROPERTY_VALIDITY_K`; air 200-350 K; extrapolation rejected.
  - API v1: server-issued sessions (`LocalStore.sessions`), explicit roster authorization, duty-only reassignment (`POST /v1/incidents/{id}/reassign`), session revocation (`POST /v1/sessions/revoke`), hash-chained audit, bounded stores (507), windowed simulation rate limit (429), structured errors `{"error","code"}`; schemas and fixtures in `contracts/api/v1/`.
- **Physics corrections:** a single-anchor tree gas network is solved by exact mass balance before pressure integration; water conservation checks each pipe's reported rate times `dt`; date-only SCFM inventories never unlock timing comparisons. Synthetic risk is derived from intact-vs-disrupted physical deltas, without site alarm thresholds.
