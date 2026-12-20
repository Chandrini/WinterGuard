# Phase 2B Contract — Partial Facility, Capability Matrix & External Weather

Applies to branch `Backend-phase-2` without modifying Phase 1 (`facility.py`, `facility.synthetic.json`, `contracts/observation.json`, `operations/`) or Phase 2A (`physics/data/__init__.py`, `provenance.py`, `units.py`, `hansville.py`).

## 1. Real vs. Synthetic Separation & Deep Immutability

- **Hansville (`physics/network/partial.py` → `build_hansville_partial_facility`):**
  - Produces a deeply immutable `PartialFacility` (`facility_id="hansville-landfill"`, `dataset_scope="hansville-2024-monitoring"`, `is_synthetic=False`, `facility_provenance=DataClass.REAL`, `connectivity_known=False`, `edges=()`).
  - Never calls `facility.validate()` or `facility.reachable()`.
  - Never substitutes `engineering.HDPE` literature values or synthetic pipe dimensions into Hansville records.
- **Synthetic Regression (`physics/network/partial.py` → `build_synthetic_regression_facility`):**
  - Wraps `facility.load()` into `SyntheticRegressionFacility` (`is_synthetic=True`, `data_class=DataClass.SIMULATED`, `connectivity_known=True`) strictly for software and physics regression tests.
  - Recursively freezes `dict`, `list`, `tuple`, `set`, and `bytearray` containers and validates deep immutability on both `raw_facility` and `validation_report`.

## 2. Evidence-Backed Verification (`VerifiedEvidenceRecord`)

- `assess_capabilities()` unlocks `CONDITIONALLY_COMPUTABLE` capabilities **only** via `VerifiedEvidenceRecord` objects with `evidence_kind=EvidenceKind.SOURCE_DOCUMENTED`.
- Each `VerifiedEvidenceRecord` binds:
  - `facility_id` and `dataset_scope` matching the target `PartialFacility`,
  - a single `VerificationClaim` enum (`TIMESTAMP_TIMEZONE`, `INH2O_REFERENCE_CALIBRATION`, `SCFM_STANDARD_CONDITIONS`, `BALANCE_GAS_SPECIATION`, `DRY_WET_MOISTURE_BASIS`, `MOLECULAR_WEIGHT_BASIS`, `HEAT_CAPACITY_BASIS`, `ROUND_SYNCHRONIZATION`, `BLOWER_STEADY_FLOW`, `CONDENSATE_TRANSFER_RECORD`),
  - a `SourceCitation` with non-placeholder `source_report` and `source_pdf_page`, and
  - a claim-specific, deeply immutable `verified_basis`.
- Committed Hansville 2024 files (`Q2_2024`, `Q3_2024`, `Q4_Annual_2024`, `data-sources.md`, `assumptions.md`) cannot be cited as `SOURCE_DOCUMENTED` proof for unestablished claims.
- `EvidenceKind.ASSUMPTION_ONLY` records, caller-supplied dictionaries, and raw booleans are strictly rejected from verifying capabilities.

## 3. DST-Aware Timezone & Weather Field Validation

- `TimestampTimezoneBasis` accepts only canonical location-based IANA timezone identifiers (`Africa/*`, `America/*`, ..., `Pacific/*`) or explicit `"UTC"`, rejecting abbreviations (`"EST"`, `"PST"`) and POSIX strings (`"PST8PDT"`).
- `localize_naive_timestamp()` resolves exact `(asset_id, timestamp)` keys first, then exact `timestamp` keys (never applying minute-truncated keys to sub-minute timestamps and never leaking asset-scoped resolutions across assets or timestamps).
- Nonexistent spring-forward and unresolved ambiguous fall-back local timestamps raise `ValueError`.
- `ambient_weather_boundary_correlation` requires `REAL` weather observations with `air_temp_c` `AVAILABLE` at every matched monitoring timestamp within `weather_tolerance_seconds` (`DEFAULT_WEATHER_MATCH_TOLERANCE_SECONDS = 3600` s).
- `calibrated_absolute_pressure` independently requires `INH2O_REFERENCE_CALIBRATION` and `barometric_pa` `AVAILABLE` at every matched timestamp.
- `calibrated_scfm_mass_flow` requires `SCFM_STANDARD_CONDITIONS`, `BALANCE_GAS_SPECIATION`, `DRY_WET_MOISTURE_BASIS`, and `MOLECULAR_WEIGHT_BASIS` (without barometric pressure or `inH2O` calibration).
- `blower_sensible_enthalpy_rate` requires `calibrated_scfm_mass_flow`, `BLOWER_STEADY_FLOW`, and `HEAT_CAPACITY_BASIS` (without barometric pressure or `inH2O` calibration).

## 4. Provenance, Missing Flow & Multi-Citation Rules

- Original documented attributes carry `DataClass.REAL`; SI-converted `TrackedQuantity` fields retain `DataClass.DERIVED` from Phase 2A. Conventional `inH2O`-to-`Pa` conversion is `DERIVED` and not instrument-calibrated until `INH2O_REFERENCE_CALIBRATION` is verified.
- `parse_citations()` pairs `source_report` and `source_pdf_page` only when semicolon-delimited counts match; mismatched counts preserve the raw citation without unverified pairs.
- `missing_flow_status_by_quarter` preserves missing-flow status separately from arbitrary `quality_flag`s.
- `source_quality_and_thermal_record_screening` stays separate from condensation, ice formation, or blockage claims without undocumented screening thresholds.
- `WeatherSeries` / `WeatherObservation` in [physics/data/weather.py](../physics/data/weather.py) remain strictly separate from landfill data, enforcing consistent `station_id`, `source`, `data_class`, ISO-8601 UTC timestamps (including fractional seconds), and `RANGE`/scalar domain bounds.
