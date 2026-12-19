# Phase 2 final remediation | handoff note

18 December 2026 · Backend-phase-2 working tree · Uncommitted, unstaged, unreviewed. This note does not
grant approval, merge or release authority (see CONSTRAINTS.md §2). The integrator maintains HANDOFF.md.

## How to run

From the repository root with Python 3.11+ (verified on 3.12.6; `tzdata` must be importable for the
timezone tests on Windows):

    python tools/check.py                     # starter checks + full suite
    python -m unittest discover -s tests      # same suite without tools on sys.path (tests/check.py shim)
    python -m backend.demo                    # offline end-to-end demo (fixed synthetic clock)

The backend no longer imports `tools`; `backend/contract.py` holds the runtime observation validator and
a test keeps it equivalent to `tools/check.py`. Running the backend outside the repository root still
requires the repository on `PYTHONPATH` (no packaging yet).

## Audit findings D1-D12

| ID | Resolution |
|---|---|
| D1 | Whole-stream mass: condensation removed from the gas phase as a downstream-node sink, iterated to convergence; per-pipe/junction/system dry-gas, vapour and wet-mass checks. Lumped outlet sink (friction uses inlet flow) and dry-composition density are documented approximations. |
| D2 | Exact flows on statically determinate bridges (dead ends, single-anchor trees, pressure-free subtrees); loop/multi-boundary flows below solver resolution reported as unresolved and stagnant. Genuine reverse flows are preserved. |
| D3 | Buck 1996 range enforced (liquid 0-50 C, ice -80-0 C); dry gas short-circuits; inputs validated. |
| D4 | No default pool length. Retention from the profile sag (closed-form circular-segment integral), capacity to spill level or full bore, sloping pipes free-drain to the lower node, override labelled hypothetical. |
| D5 | Pump over-discharge returns a structured rejection (requested, available, reason); nothing committed. |
| D6 | Ingestion requires duty supervision or an explicit current roster assignment; vacant slots authorize nobody; forged/altered session objects are rejected. |
| D7 | Duty-only, audited reassignment; incident returns to OPEN, review snapshot cleared; old owner loses authority. |
| D8 | NASA-7 (GRI-Mech 3.0) heat capacities, NIST-fitted conductivities, Sutherland viscosities checked against NIST; per-species validity table; air properties validated 200-350 K without clamping. |
| D9 | Criterion-based risk with physical and labelled HYPOTHETICAL_CONFIGURABLE thresholds, tiers nominal/watch/intervention/uncertain, evidence coverage, observation-only inputs for synthetic decisions. |
| D10 | Runtime validator moved to `backend/contract.py`; `tests/check.py` shim fixes standalone unittest. |
| D11 | Hansville S1 tank capacity/remaining volume read from the reference record. |
| D12 | Bounded observation/operation/audit stores (507, no eviction), windowed per-actor simulation rate limit, 10 s socket timeout. |

## Still open

- Authentication is a local stand-in: no identity provider, TLS, MFA or persistent session store.
- No site-defined alarm thresholds, recovery hold time or evidence maximum age; risk thresholds are hypothetical.
- Coupled Picard iteration can fail to converge very close to full-bore blockage at large timesteps (returns UNAVAILABLE).
- Free-drained condensate beyond the lower pipe node, contraction losses at pool constrictions, flat-bottom
  profiles, multiple low points and closed-outlet (no-vent) blower outage are not modelled (explicit rejections).
- H2O transport-property correlations are not independently verified; the external-convection floor (2 W/m2/K) is an assumption.
- All Hansville network-wide capabilities remain UNAVAILABLE; nothing here is field-validated.
