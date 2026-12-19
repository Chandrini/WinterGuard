# Pilot readiness | no authorization to proceed

**Pilot status: UNAVAILABLE. No pilot has started.** READY means demonstrated offline for the stated item, CONDITIONAL requires further evidence or procedure, UNAVAILABLE means the necessary infrastructure or evidence is absent. No individual READY item is an authorization.

| Gate | State | Basis / needed evidence |
|---|---|---|
| authorization | **UNAVAILABLE** | independent reviews and written project and operator approvals |
| calibration | **UNAVAILABLE** | traceable certificates and regime-specific field comparisons |
| communications | **UNAVAILABLE** | authenticated telemetry, UTC synchronization, outage and replay drill |
| data pipeline | **CONDITIONAL** | approved channel mappings, timestamp basis and site limits |
| hardware gateway | **UNAVAILABLE** | operator approved read-only isolated gateway |
| instrumentation | **UNAVAILABLE** | calibrated synchronized gas, pressure, temperature, water and meteorology |
| offline fixture replay | **READY** | LAB only, local regression evidence |
| procedures | **CONDITIONAL** | site approval of access, escalation, inspection, review and fallback |
| security | **UNAVAILABLE** | identity, transport security, durable transaction and audit, backup drill |
| site survey | **UNAVAILABLE** | asset IDs, topology, elevations, geometry, drain surveys, equipment curves |
| training | **UNAVAILABLE** | qualified operator and duty lead exercises |
| validation | **UNAVAILABLE** | independent winters, event logs and prospective pilot assessment |

Decision gates: agree data rights and responsible people, validate a representative sensor map, capture controlled historical records, perform instrument and safety review, freeze parameter and validation partitions, compare against an independent event log, dispose of errors, test loss of communications and fallback, obtain independent engineering and software reviews, and require the authorized owner and site to approve a written shadow protocol. Continue to use existing site controls. If a gate fails, remain offline. Residual risks include misclassification from partial data, clock offsets, uncertain parameters, incorrect action ranking, false recovery and loss of volatile history.

Evidence: `readiness()` in `backend/phase3/pilot.py` and the eleven-case matrix in execution 28 of `docs/phase3/evidence/run.json`. Safety and rollback: `docs/phase3/phase3e-field-validation.md`. Data request: `docs/phase3/field-data-requirements.md`.
