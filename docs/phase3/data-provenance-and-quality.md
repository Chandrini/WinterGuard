# Evidence lineage and quality rules

| Category | Use in this implementation |
|---|---|
| REAL | A documented observation or operator-provisioned measured channel. This label is source provenance, not proof of calibration, accuracy or eligibility. |
| DERIVED | Explicit calculation from REAL parents. A unit-converted value records its method and the immutable raw event ID in `normalized_from`. Derived channel combinations cite all contributing measurement IDs. |
| GENERATED | Constructed input in LAB with a registered method/source reference. Never a FIELD publisher. |
| SIMULATED | Controlled LAB fixture, hypothetical forcing or model result. Computed combinations involving non-REAL inputs stay SIMULATED. |
| UNAVAILABLE | No normalized value, unsupported computation or missing capability, not a numeric reading and not an observation class a client can submit. |

`Measurement.provenance` belongs to the original event. `value_provenance` identifies the normalized projection, not a replacement event. A numeric projection of a quarantined record is for review and remains ineligible. A record includes raw and normalized units, supplied basis/quality, calibration, timing, publication source, immutable payload digest, version and optional predecessor. Original dictionary keys, file layout and timestamps before offset conversion must be retained by the source custodian. Neither the local digest nor a source ID authenticates a lab certificate.

### Deterministic decisions

* The store rejects mixed FIELD/LAB registrations. An ARCHIVE cannot register live channels. `hansville-landfill` is restricted to ARCHIVE. Unknown channels do not create sensors. Out-of-scope access is denied before caching or mutation. Provider/asset/sector and class are taken from the registry.
* Deduplicate on dataset, sensor, event within one facility. A changed repeat with the same event ID is rejected as `EVENT_CONFLICT` and does not replace accepted data. A matching reading at the same instant may coalesce. A different reading under another event at that instant creates a conflict revision and blocks that slot pending explicit correction. Corrections require an authorized duty publisher, distinct event ID, same sensor/stream/instant and `replaces` naming the current measurement ID. No destructive edit. `history` shows all versions; current reconstruction selects latest slot revisions. Correcting a wrong timestamp requires a new observation and source-side reconciliation, not rewriting its time.
* Out-of-order valid records remain ordered by observation time. Historical CSV is not live data. Live readings older than the configured freshness budget are quarantined. Future values never become eligible just because time passes; they remain `FUTURE` or `CLOCK_DRIFT` until reviewed. A subsequently received valid current sample can restore that channel without deleting the future record.
* Missing data, suspected/offline device quality, expired or missing calibration, incompatible units/basis, nonphysical or instrument-out-of-range values cannot drive the component simulation. Calibration validity starts inclusively and expires exclusively. A credible excursion beyond an approved operating band is WATCH and retained, not rewritten as a fault. No silent substitution from a synthetic stream.
* Redundant sensors must be synchronized and their stated uncertainty intervals overlap; with unknown uncertainty the comparison is exact and conservative. Dry-gas partial sums cannot exceed one. A pressure pair must be co-located, time aligned and physically consistent. Missing speciation is not made up as nitrogen. An unresolved conflict removes affected computed channels. This is not a general metrological uncertainty propagation algorithm.

Implementation: `backend/phase3/model.py`, `backend/phase3/ingestion.py`, `backend/phase3/monitoring.py` and `backend/phase3/calibration.py`. Controls: `tests/test_phase3a_ingestion.py`, `tests/test_phase3b_topology.py`, `tests/test_phase3c_calibration.py` and `tests/test_phase3d_operations.py`.
