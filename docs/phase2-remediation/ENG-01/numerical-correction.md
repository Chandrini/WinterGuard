# Numerical correction

Only `_step_coupled` and its import of `math.nextafter` in `~/WinterGuard-ENG-01/physics/network/coupled.py` changed. The original inner tolerance at `~/WinterGuard/physics/network/coupled.py:535` still applies on the ordinary path. There is no change to the pressure solver, energy equations, latent heat, phase calculation, time integration, API, state type or final commit gates.

**Detection (working-copy lines 379–446, 493–514).** Start fresh within each fixed-hydraulics solve. Normally use the strict fixed-point iteration for all 15 inner passes and the configured outer iteration budget. On the *last inner pass of the last outer iteration only*, compare the new latent heat vector to the prior two applied vectors. Require an exact, nonconstant period-two recurrence, and require every coupled gas inlet and outlet temperature to be unchanged or adjacent to its previous binary64 value. `nextafter(old, new) == new` checks adjacency without an arbitrary temperature cutoff. Both requirements are network-wide because a change upstream can perturb the header humidity with an unchanged local temperature. Only the affected pipe with a changing heat guess may use the fallback. Detection is not permission to commit.

**Acceptance (working-copy lines 545–571).** Let \(Q_a\) and \(Q_b\) be applied and recomputed latent powers; the iterate mismatch is \(r=\Delta t\,|Q_a-Q_b|\) in joules. On the exceptional path let \(S=\Delta t(|Q_a|+|Q_b|)\), also in joules. Test **only** the latent update against

\[
\max\{t_{\rm original},\ 0.01\, t_{\rm conservation}(S)\},\qquad
t_{\rm conservation}(S)=\min\{t_{\rm user},\max(10^{-21}\ {\rm J},10^{-9}S)\}.
\]

One percent is a numerical error-budget allocation, **not** a site tolerance or a claim about measurement precision. It reserves two orders of magnitude of the existing conservation tolerance for other errors, scales down with local transferred energy, respects the caller's budget in the added term, and introduces no relaxation for a monotonic drift, a stationary bias, or an oscillation in temperatures spanning more than one representable step. Under defaults, the added allowance cannot exceed \(10^{-8}\) J. The pool-exchange and pre-phase tests remain strict. At the normal acceptance decision the hydraulic/thermal/geometry/sink tests must all pass. The separate final mass-derived latent check and all other mass and energy gates still use their original tolerances. If either gate rejects, there is no state commit.

**Why last pass?** In development, allowing cycle recognition earlier changed a pumping interval that previously converged under the strict rule. An existing test caught a \(2.33\times10^{-10}\) J aggregate mismatch against its \(10^{-10}\) J assertion. That candidate was not retained. The final version cannot preempt ordinary convergence. No assertion was changed. For the four reproduced stalls, the pre/post system energy residuals are identical at the formerly rejected interval. For all 239 previously accepted intervals the complete state digests and diagnostics match.

**Trade-off:** a formerly stalled interval may still cost 25 outer passes. Nonperiodic divergence, longer cycles, coarse/stiff timesteps and genuine conservation errors are not granted an exception. This is deliberately not an adaptive timestep solver or a general relaxation of Picard tolerances.
