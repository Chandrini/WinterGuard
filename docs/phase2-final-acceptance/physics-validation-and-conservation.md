# Numerical preservation and engineering assumptions

The security-remediation source and this release have identical physics and simulation files. `physics-combined_sweep`, `physics-combined_refinement` and `physics-scenarios` in `docs/phase2-final-acceptance/evidence/run.json` reused previously recorded probe sources. All three decoded outputs equaled the corresponding earlier joint sweep, refinement and scenario records in `docs/phase2-remediation/ENG-02-05/evidence/run.json`. That is repeatability, not validation of an equation against a real installation.

## Conservation and iteration

`physics/network/coupled.py:42–63` applies scale-aware water and thermal limits. For nonnegative scales expressed in the indicated SI units, the mass and energy limits are

\[
T_m=\min(T_{m,abs},\max(10^{-24},10^{-11}m_{scale})),\qquad
T_E=\min(T_{E,abs},\max(10^{-21},10^{-9}E_{scale})).
\]

The separate gas flow diagnostic uses the maximum of hydraulic, free-node, disconnected, boundary, dry-junction and stream residuals against \(\max(10^{-11},10^{-11}s)\) in kg/s where the scale sums absolute sources and resolved flows. See `physics/network/coupled.py:966–1055`. Whole-stream boundary input is reconciled with delivered mass and condensed water; branch and header checks in `tests/test_phase2_remediation_physics.py:95–126` are not a substitute for all diagnostic gates. `replay-conservation` returned six rows matching the previous comparison. The maximum diagnostic residual there was \(3.8195\times10^{-14}\) kg/s; each reconstructed limit was \(10^{-11}\) kg/s.

ENG-01's inner correction is narrowly triggered at the iteration limit by adjacent binary64 temperatures and a nonconstant period-two recurrence. The exceptional local convergence allowance uses 1% of the existing energy budget. This does not bypass final checks. Original stall cases: 255 K at RH 0.60 and 0.95, 260 K at 0.95, and 276 K at 0.95, zero-based steps 8, 5, 9 and 17. Their named suite includes an injected true failure and a freeze–melt control.

## Current integrated run

Synthetic gas at inlet: 45% methane, 35% carbon dioxide, 20% nitrogen, dry. Two source rates 0.02 and 0.03 kg/s; 295 K inflow, 278 K soil, wind 4 m/s, blower 99,000 Pa absolute. Seven air temperatures (250, 255, 260, 265, 270, 276, 282 K), each at RH 0.60 and 0.95. 20 consecutive steps at 60 s per combination; 280 accepted, no failed check, 5–9 iterations. Maximum absolute water residual \(9.7145\times10^{-17}\) kg; system energy residual \(3.2189\times10^{-8}\) J; gas residual \(1.4211\times10^{-13}\) kg/s. The separate maximum cumulative stored-minus-ledger discrepancy was \(1.6391\times10^{-7}\) J; it is not the single-step energy metric. The ledger uses model flux fields, not independent sensors.

| Step s | Intervals in 1,200 s | Branch A ice kg | Condensed kg | End status |
|---:|---:|---:|---:|---|
| 30 | 40 | 0.242552674 | 0.545395482 | ACCEPTED |
| 60 | 20 | 0.242383171 | 0.544531369 | ACCEPTED |
| 120 | 10 | 0.242053347 | 0.542839752 | ACCEPTED |

At 260 K, RH 0.95 the successive differences decrease on refinement. This does not establish global accuracy or suitability of any arbitrary large timestep.

## Synthetic closure choices

`physics/condensate/film.py:51–100` updates sensible and fusion enthalpy, then uses an implicit mixed-film drainage law \(M+\Delta t K M^3=M^*\) for liquid and leaves ice in place. The fixture assumes a 0.05 m strip, 15 W/(m² K) effective contact and 180 s relaxation. Horizontal or reversing profiles require a separate retention/routing treatment. No slugs, solutes or distributed nucleation model. Long-wave exchange at the exposed outer surface is \(\epsilon\sigma A [F(T_s^4-T_{sky}^4)+(1-F)(T_s^4-T_{sur}^4)]\). Synthetic emissivity 0.9, sky view 0.5 and an 8 K sky depression are hypotheses. See `physics/thermal/radiation.py:26–44`.

## Paired three-step scenarios

| Scenario | Synthetic baseline / disrupted | Synthetic tier | Hansville component tier | Synthetic ice kg |
|---|---|---|---|---:|
| S0 | ACCEPTED / ACCEPTED | nominal | nominal | 0.000000 |
| S1 | ACCEPTED / ACCEPTED | watch | watch | 0.027589 |
| S2 | ACCEPTED / ACCEPTED | watch | watch | 0.000000 |
| S3 | ACCEPTED / ACCEPTED | intervention | uncertain | 0.246843 |
| S4 | ACCEPTED / ACCEPTED | intervention | intervention | 0.000000 |
| S5 | ACCEPTED / ACCEPTED | uncertain | uncertain | 0.000000 |

S0 nominal is not comprehensive clearance. S1 accumulation and S2 cold are forcing changes; low wall temperature alone does not force instant freezing. S3 distinguishes synthetic ice from unavailable site gas identification; no facility prediction follows. S4 preserves generation at a passive atmospheric outlet. In the isothermal column \(p(z)=p_0\exp[-g(z-z_0)/(R T)]\), local station readings take precedence; estimated cases are limited to 200–330 K and at most 1,000 m separation. The disrupted synthetic gauges were +2.6935 and +4.2400 Pa at wells A/B, zero at the blower. These small margins are not site measurements. S5 removes a temperature observation from decisions without manufacturing a replacement.

Historical reference gaps remain: primary Buck/Incropera material, the argon comparison and the vaporization heat assumption were not independently authenticated here. See `docs/phase2-review/independent-review/evidence/reference_verification.json` and the original assessment. No new external reference search or site experiment underlies these results.
