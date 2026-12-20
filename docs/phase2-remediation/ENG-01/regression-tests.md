# Regression coverage

Five regression methods were added to `~/WinterGuard-ENG-01/tests/test_eng01_convergence.py`. Existing tests were neither edited nor disabled.

| Method (line) | What can fail |
|---|---|
| `test_original_four_stalls_and_ten_controls` (63) | Any missing accepted step, wrong clock, failed conservation diagnostic or bad independent energy, water or stream ledger in any of the 280 intervals. Former stall indices are named in the subtests. |
| `test_timestep_refinement_and_deterministic_replay` (69) | Replays 1,200 s at 30, 60 and 120 s; checks narrowing ice-mass differences and exact equality on a repeated 60 s trajectory. |
| `test_unresolved_cycle_cannot_commit` (76) | From the prior state of the 260 K failure, injects a 0.006 J header heat-accounting fault. Requires UNAVAILABLE, no candidate state, a named latent consistency failure, and no alteration of the prior state. |
| `test_freezing_then_melting_preserves_latent_energy` (100) | A dry 1 kg pool passes through a mixed-phase plateau on cooling and warming; inventory, phase temperature and enthalpy checked. |
| `test_all_scenario_pairs_finish_every_requested_step` (129) | S0–S5 both need three accepted, conservation-checked steps, not just a nonempty sequence. |

Additional existing negative controls include the deliberately exhausted outer iteration and corrupted mass, pool and wall ledgers in `~/WinterGuard-ENG-01/tests/test_simulation_engine.py`. Its pumping heat assertion at line 265 caught an early exploratory variant; that assertion passes unmodified with the delivered correction. The nearby `assertIn` at `~/WinterGuard-ENG-01/tests/test_phase2_remediation_physics.py:124` is tautological and was not counted as evidence or edited. The actual injected leak assertion is at line 168.

To reproduce from the remediation working-copy root with Python 3.12.6 and bytecode writes disabled, run `python -m unittest discover -s tests -p test_eng01_convergence.py -v`, then both full commands listed in [the integrated handoff](../../frontend-handoff.md). No credentials, field inputs or live equipment are needed.
