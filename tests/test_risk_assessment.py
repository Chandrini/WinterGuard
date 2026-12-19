"""Tests for deterministic Phase 2 risk assessment and intervention comparison."""
from dataclasses import replace
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from simulation import (  # noqa: E402
    RiskOutcome,
    ScenarioId,
    assess_risk,
    compare_interventions,
    run_hansville_scenario,
    run_synthetic_coupled_scenario,
)


class RiskAndInterventionTests(unittest.TestCase):
    def test_four_distinct_risk_outcomes_on_hansville_scenarios(self):
        r0 = assess_risk(run_hansville_scenario(ScenarioId.SCENARIO_0_NORMAL_WINTER_BASELINE))
        r1 = assess_risk(run_hansville_scenario(ScenarioId.SCENARIO_1_CONDENSATE_ACCUMULATION))
        r4 = assess_risk(run_hansville_scenario(ScenarioId.SCENARIO_4_BLOWER_FAILURE))
        r5 = assess_risk(run_hansville_scenario(ScenarioId.SCENARIO_5_TEMP_SENSOR_FAILURE))
        self.assertEqual(r0.outcome, RiskOutcome.MONITOR_NOMINAL)
        self.assertEqual(r1.outcome, RiskOutcome.ELEVATED_COMPONENT_WATCH)
        self.assertEqual(r4.outcome, RiskOutcome.CRITICAL_OUTAGE_OR_RESTRICTION)
        self.assertEqual(r5.outcome, RiskOutcome.UNCERTAIN_DATA_HOLD)
        self.assertIn("targeted_heating_advice", r5.withheld_actions)

    def test_withholds_unsupported_heating_and_reranks_after_ineffective_action(self):
        hansville_s2 = run_hansville_scenario(ScenarioId.SCENARIO_2_EXTREME_COLD)
        comp_s2 = compare_interventions(hansville_s2)
        heating = next(o for o in comp_s2.options if o.action_id == "targeted_pipe_heating")
        self.assertFalse(heating.feasible)
        self.assertIsNotNone(heating.withheld_reason)

        syn_s3 = run_synthetic_coupled_scenario(ScenarioId.SCENARIO_3_ICE_RESTRICTION, steps=2)
        first_rank = compare_interventions(syn_s3)
        self.assertEqual(first_rank.options[0].action_id, "inspect_drain_trap_and_sump")

        reranked = compare_interventions(
            syn_s3,
            prior_ineffective_actions=("inspect_drain_trap_and_sump",),
            prior_spent_energy_j=1200.0,
        )
        self.assertEqual(reranked.total_prior_spent_energy_j, 1200.0)
        self.assertEqual(reranked.options[0].action_id, "schedule_vac_truck_haul")
        demoted = next(o for o in reranked.options if o.action_id == "inspect_drain_trap_and_sump")
        self.assertTrue(demoted.deprioritized_due_to_prior_ineffectiveness)
        self.assertGreater(demoted.rank, reranked.options[0].rank)

    def test_coupled_risk_uses_physical_deltas_and_baseline_validity(self):
        outcomes = {
            sid: assess_risk(run_synthetic_coupled_scenario(sid, steps=2))
            for sid in ScenarioId
        }
        self.assertEqual(outcomes[ScenarioId.SCENARIO_0_NORMAL_WINTER_BASELINE].outcome, RiskOutcome.MONITOR_NOMINAL)
        self.assertEqual(outcomes[ScenarioId.SCENARIO_4_BLOWER_FAILURE].outcome, RiskOutcome.CRITICAL_OUTAGE_OR_RESTRICTION)
        self.assertTrue(any("minimum open flow area" in d for d in outcomes[ScenarioId.SCENARIO_3_ICE_RESTRICTION].drivers))
        self.assertTrue(any("ice inventory" in d for d in outcomes[ScenarioId.SCENARIO_1_CONDENSATE_ACCUMULATION].drivers))
        self.assertTrue(any("wall cooled" in d for d in outcomes[ScenarioId.SCENARIO_2_EXTREME_COLD].drivers))

        comparison = run_synthetic_coupled_scenario(ScenarioId.SCENARIO_3_ICE_RESTRICTION, steps=1)
        failed = replace(comparison.baseline_steps[-1], converged=False)
        broken = replace(comparison, baseline_steps=(failed,))
        self.assertEqual(assess_risk(broken).outcome, RiskOutcome.UNCERTAIN_DATA_HOLD)

    def test_partial_hansville_suction_is_not_classified_by_invented_threshold(self):
        partial = run_hansville_scenario(
            ScenarioId.SCENARIO_4_BLOWER_FAILURE,
            hypothetical_params={"hypothetical_suction_fraction": 0.05},
        )
        self.assertEqual(assess_risk(partial).outcome, RiskOutcome.ELEVATED_COMPONENT_WATCH)

    def test_energy_accounting_is_cumulative_and_validated(self):
        result = run_hansville_scenario(ScenarioId.SCENARIO_4_BLOWER_FAILURE)
        ranked = compare_interventions(result, prior_spent_energy_j=2.5e5)
        restore = next(o for o in ranked.options if o.action_id == "restore_or_switch_blower")
        self.assertEqual(restore.cumulative_energy_j, 1.75e6)
        for invalid in (-1.0, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                compare_interventions(result, prior_spent_energy_j=invalid)
