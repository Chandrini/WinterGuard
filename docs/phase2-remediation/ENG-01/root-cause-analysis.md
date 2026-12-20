# Root cause: a latent-heat fixed point narrower than the temperature grid

The archived review was a hypothesis. Before any edit, two fresh runs on CPython 3.12.6 reproduced its exact failures. Inputs: the Phase 1 synthetic tree, wet well mass sources 0.02/0.03 kg/s, dry mole fractions CH₄/CO₂/N₂ 0.45/0.35/0.20, both inlet temperatures 295 K, blower absolute pressure 99,000 Pa, soil 278 K, wind 4 m/s. Each trajectory starts empty with no previous state. Ambient spans 250, 255, 260, 265, 270, 276, 282 K, each at RH 0.60 and 0.95. Interval 60 s, 20 requested. Rejected states are not initial conditions for subsequent steps.

| Ambient K | RH | First rejected interval (1-based) | Attempted outer iterations | Largest final alternating latent update, J | Independent system energy residual, J |
|---:|---:|---:|---:|---:|---:|
| 255 | 0.6 | 9 | 25 | 1.6371e-10 | 3.0486e-09 |
| 255 | 0.95 | 6 | 25 | 1.7565e-10 | 3.7835e-09 |
| 260 | 0.95 | 10 | 25 | 1.7735e-10 | 1.9514e-08 |
| 276 | 0.95 | 18 | 25 | 2.5238e-10 | 1.7455e-08 |

With pressure and mass flow fixed during the inner iteration, thermal evaluates the previous heat guess and condensate returns a new one. The rate is proportional to the difference of inlet and saturated outlet humidity ratios. Subtracting nearby ratios can magnify a single representable temperature change relative to the *net* latent transfer. Comparing net energy only against an absolute constant ignores this conditioning. The mass, wall, pool and combined conservation tests are a separate calculation.

At 260 K/RH 0.95, `branch-b` returns alternating outlet temperatures 287.7587123573375 and 287.7587123573376 K (one binary64 spacing, \(5.6843\times10^{-14}\) K). The computed heat rates differ by approximately \(2.96\times10^{-12}\) W. Independently evaluating the Buck curve at those two temperatures using 50-decimal arithmetic gives \(\dot m_d L_v\Delta t\,|\Delta w_{sat}|=1.7666\times10^{-10}\) J; the actual signed iteration difference alternates at \(1.7735\times10^{-10}\) J. The approximately 0.4% difference is consistent with binary64 rounding in the remaining operations. The test is a sensitivity calculation at fixed flow/pressure, not a field measurement.

The failure is **not a missing term in the energy ledger** in these cases: each failed candidate had zero reported failed conservation checks, and the physical iteration coordinates were at rounding scale. The thermal and condensate models produce a repeatable two-cycle, not a sequence approaching a better temperature by further iteration. The original tests required both a small iterate update and a closed conservation ledger; only the former was spuriously failing. See the `retry_tail` samples, per-pipe budgets, and independent recomputation in the evidence.
