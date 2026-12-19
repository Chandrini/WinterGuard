# Risk and intervention reasoning

Normal operations expose local severity and evidence, not a probability. Check sensor age, device quality, calibration, instrument interval, consistency, source class and approved operating band. A plausible out-of-band reading is WATCH. Other evidence shortages yield UNCERTAIN unless a WATCH is already active; simultaneous missing evidence remains visible. With no approved operating limits, never infer nominal plant safety. Pressure and flow alarm bands are supplied by configuration. Signed gas volume is never inferred from missing SCFM. Methane delivery uses \(Q_{\rm CH4}=x_{\rm CH4,dry}Q_{\rm dry,actual}\) only on synchronized comparable signals (ideal-gas mixture approximation). Gauge conversion uses \(p_{abs}=p_{gauge}+p_{station}\) at the same asset. Elevation handling stays with the existing engine. Saturation screening reuses the range-limited Buck function; it is not a measured dew point or condensation rate.

An excursion prompts inspection for condensate buildup, freezing, blower or pump trouble, high liquid level, deformation, obstruction, air intrusion and instrumentation failure. These are alternatives, not diagnoses. No cause can be confirmed by a single recovered reading or by a model prediction. Human review requires current, bounded pressure, flow, wall and condensate level, configured hold and gap criteria, and an inspection reference. Never treat leachate as line condensate.

## Comparison discipline

An `Option` is an externally reviewed comparison candidate, never a machine approval. Eligibility needs explicit permission and access, resource and operational-impact references. The software does not verify the associated documents. It ranks evidence gathering first, then positive modeled ice-reduction proxy, unquantified review, no improvement and withheld alternatives. Resource and impact references are gates, not invented numerical weights. Physical removal requires a positive documented mass below available liquid. Quantified proxy \(m_{ice,base\ trial}-m_{ice,after\ removal}\) is **not** a calibrated risk reduction. LAB execution 25 imposed a 253 K wall for 240 seconds. Trial ice was 0.34068024 kg; removal of 1 kg before cooling produced 0.35132814 kg of ice under the same constant conductance. This is a negative proxy, not a benefit. Removing warmer mass also removed sensible heat. The preferred advisory is inspection; costs, durations, safe access and actual benefit remain unknown. Never recommend heat, a blockage deadline or unsupervised operation.

## Separate Phase 2 coupled exercise

These are **SIMULATED**, three 60-second steps, archived in execution 28. Pressure shown is local gauge Pa at the synthetic first well, not a Hansville reading.

| Case | Disturbance | Risk tier | Gauge Pa |
|---|---|---|---:|
| S0 | normal winter baseline (no disruption) | nominal | -2321.990756 |
| S1 | condensate accumulation: trap drainage stopped, saturated inlet gas | watch | -2321.990698 |
| S2 | extreme cold and wind | watch | -2321.196379 |
| S3 | retained water freezing in the branch-a sag (hypothetical initial inventory) | intervention | -2317.722293 |
| S4 | blower stopped: production unchanged, extraction suction lost | intervention | 2.693487 |
| S5 | branch-a wall temperature sensor failed (observational only) | uncertain | -2321.990756 |

S4 changes the extraction boundary to a passive vent, not zero gas production. S5 masks a decision channel; no substituted value. Existing Phase 2 intervention evaluation remains separate from the station option list. Source: `backend/phase3/monitoring.py`, `backend/phase3/forecast.py`, `simulation/engine.py`, `simulation/risk.py`. Tests: `tests/test_phase3d_operations.py` and `tests/test_risk_assessment.py`.
