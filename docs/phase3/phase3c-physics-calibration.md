# 3C | model calibration and validation

**COMPLETE** for one bounded empirical differential-pressure fit, independent-split safeguards, metric reports and thermal sensitivity checks. **CONDITIONAL** for actual operating data. No field calibration or independent field validation was performed.

### Reproducible method

1. Supply immutable `ParameterSet` records for a named facility and asset. Each version contains 1–64 named parameters. Supported groups: gas, pipe, thermal, soil, insulation, environment, hydraulic, condensate, equipment. A group is a namespace, not evidence of a supported calculation. `Parameter` retains value, unit, lower and upper bounds, reference, class, status, uncertainty if known and version. Measured parameters are REAL, assumptions are GENERATED or SIMULATED, calibrated records require DERIVED provenance. External reference parameters require REAL or DERIVED evidence. The trusted configuration must be verified by a responsible engineer. No client-supplied constants are installed.
2. Register one `flow` channel and one `pressure_drop` channel sharing the asset and time base, and import a named historical dataset. Only forward dry actual flow and nonnegative friction-only differential are supported. Provide a regime reference identifying comparable gas state, geometry and valve settings. A raw pressure tap or SCFM value is not a friction loss or a dry actual volume flow.
3. Duty submits `fit` with a new version and regime reference. Alignment uses nearest eligible target without reuse in ascending input time, rejecting ties and explicitly listing missing pairs. Minimum three pairs, two distinct positive flows. Retrieve the fit, residuals, matched input IDs, event identities, synchronization policy and tested interval. No automatic promotion or material constant adjustment.
4. Import a later, disjoint dataset, then `validate` by fit ID and regime. Holdout must postdate all training observations. Shared IDs, copied event names for the same channel, different scopes/units/bases, previously revised training history and extrapolation are rejected. `compare` requires the same asset, response model and evaluation IDs. Name separation alone cannot prove independent acquisition: independent review is required.
5. Keep original source files, calibration documents, raw clocks, exact importer mapping, model, parameter and unit versions and study digests outside this volatile store for any serious evaluation.

### Worked regression, not a field estimate

Execution 28 in `docs/phase3/evidence/run.json` used a SIMULATED pressure-loss fixture with three training pairs. It recovered a coefficient of \(10{,}000\,\mathrm{Pa}/(\mathrm{m^3/s})^2\) over \(0.01\text{–}0.03\,\mathrm{m^3/s}\). Two subsequent hypothetical comparisons gave signed errors of \(-1\) and \(0\,\mathrm{Pa}\); MAE \(0.5\,\mathrm{Pa}\), RMSE \(0.70710678\,\mathrm{Pa}\), bias \(-0.5\,\mathrm{Pa}\). This verifies calculation plumbing, not the relationship at a landfill. The theoretical fit error is conditional, not sensor uncertainty.

Implementation: `backend/phase3/calibration.py`, `backend/phase3/forecast.py`. Test: `tests/test_phase3c_calibration.py`. Equations: `docs/phase3/calibration-and-validation-methodology.md`.
