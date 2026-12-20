# Cross-module effects | matched three-step runs

Identical scenario IDs, initial data, timestep (60 s) and number of intervals (3) before and after. New synthetic runs include an explicit gray-surface boundary and finite-residence drainage on monotone pipes. Gauge diagnostics use local atmosphere. The table uses the **disrupted** branch; all intact and disrupted branches finished. These are simulations, not observations at Hansville.

| Scenario | Synthetic tier, before → after | Branch-a wall K | Total ice kg | Hansville component tier |
|---|---|---:|---:|---|
| 0 | nominal → nominal | 269.119 → 269.002 | 0.000000 → 0.000000 | nominal → nominal |
| 1 | watch → watch | 269.271 → 269.151 | 0.027523 → 0.027589 | watch → watch |
| 2 | watch → watch | 251.685 → 251.612 | 0.000000 → 0.000000 | watch → watch |
| 3 | intervention → intervention | 255.713 → 255.600 | 0.245841 → 0.246843 | watch → uncertain |
| 4 | intervention → intervention | 269.106 → 268.988 | 0.000000 → 0.000000 | intervention → intervention |
| 5 | uncertain → uncertain | 269.119 → 269.002 | 0.000000 → 0.000000 | uncertain → uncertain |

S0 and S5: the surface cools slightly more; S5 still removes its selected temperature reading from decisions. S1 and S3: branch-a remains a retained sag, not a mobile film. Greater surface loss slightly increases the ice; it does not create blockage from ice fraction alone. In S2, extra cooling does not imply that all newly condensed water freezes. For S4 the hydraulic boundaries remain absolute: the passive vent is at locally specified atmospheric pressure, continued well injection drives positive local gauge pressures, and the interpretation changes from nearly lost suction to above ambient. The tier was already intervention. For Hansville S3 only, evidence gating withholds the default segment calculation, so the pressure-drop criterion becomes unevaluable. S1 still has a tank criterion even though its speculative pipe losses are withheld.

## Combined runs beyond the three-step scenarios

Both combined sweeps produced identical full step records (14 trajectories, 20 committed intervals each, 60 s). Across those 280 intervals the maximum system energy residual was 3.22e−8 J, the maximum cumulative energy-ledger difference 1.64e−7 J, the maximum water residual 9.72e−17 kg and the maximum gas/stream residual 1.43e−13 kg/s. No existing commit gate was removed. One combined case at 276 K, RH 0.95 required recognizing that incoming film enthalpy follows the same binary64 saturation cycle as condensed mass. The added film-only term uses 1% of the existing energy budget **only** within the ENG-01 last-pass adjacent-temperature/two-cycle guard. Ordinary convergence and final checks are unchanged.

A separate cold-soil case did produce attached ice on the slope after several intervals of sensible cooling. A warming sequence melted it; the coupled water/heat checks continued to pass. Deliberately removing a necessary film boundary produced no committed next state. The API now refuses a rejected synthetic result before saving a run, report or idempotency record; the existing independent audit failure issue is outside this work.
