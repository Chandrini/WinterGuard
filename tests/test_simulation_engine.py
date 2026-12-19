"""Tests for coupled coordinator, GENERATED weather, and Scenarios 0-5."""
from dataclasses import replace
from datetime import datetime, timezone
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from physics.condensate import WATER_LATENT_VAP_J_KG  # noqa: E402
from physics.data import DataClass, UnavailableResult  # noqa: E402
from physics.data.weather import HYPOTHETICAL_SENSITIVITY_TAG  # noqa: E402
from physics.freezing import ICE_FREEZE_TEMP_K, WATER_LATENT_FUSION_J_KG  # noqa: E402
from physics.gas import GasComposition  # noqa: E402
from physics.network import coupled as coupled_mod  # noqa: E402
from physics.network.coupled import (  # noqa: E402
    DEFAULT_ENERGY_CONSERVATION_TOL_J,
    DEFAULT_MASS_CONSERVATION_TOL_KG,
    scale_aware_energy_tolerance_j,
    scale_aware_mass_tolerance_kg,
    step_coupled,
)
from physics.network.partial import (  # noqa: E402
    build_hansville_partial_facility,
    build_synthetic_regression_facility,
)
from simulation import (  # noqa: E402
    ScenarioId,
    generate_hypothetical_weather_series,
    run_hansville_scenario,
    run_synthetic_coupled_scenario,
)


class CoupledCoordinatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hansville = build_hansville_partial_facility()
        cls.synthetic = build_synthetic_regression_facility()
        cls.comp = GasComposition({"CH4": 0.45, "CO2": 0.35, "N2": 0.20}, basis_label="dry", data_class=DataClass.SIMULATED)

    def test_coupled_step_blocks_hansville_and_commits_once_on_synthetic(self):
        unavail = step_coupled(
            self.hansville,
            self.comp,
            None,
            fixed_pressures_pa={"BLOWER-COMP": 99000.0},
            source_gas_temp_k={"R-1": 290.0},
            ambient_temp_k=270.0,
            soil_temp_k=280.0,
            wind_m_s=3.0,
            inlet_rh_fraction=0.9,
            dt_s=60.0,
        )
        self.assertFalse(unavail.converged)
        self.assertEqual(unavail.status, "UNAVAILABLE")
        self.assertIsInstance(unavail.unavailable_reason, UnavailableResult)

        step1 = step_coupled(
            self.synthetic,
            self.comp,
            None,
            fixed_pressures_pa={"blower": 99000.0},
            nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
            source_gas_temp_k={"well-a": 292.0, "well-b": 292.0},
            ambient_temp_k=268.0,
            soil_temp_k=278.0,
            wind_m_s=4.0,
            inlet_rh_fraction=0.95,
            dt_s=60.0,
        )
        self.assertTrue(step1.converged)
        self.assertEqual(step1.status, "ACCEPTED")
        self.assertEqual(step1.state.accepted_steps, 1)

        # Failed convergence (max_iter=1 with unrealistically tiny tol) does NOT commit or mutate prior state
        prev_snapshot = step1.state
        failed = step_coupled(
            self.synthetic,
            self.comp,
            prev_snapshot,
            fixed_pressures_pa={"blower": 99000.0},
            nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
            source_gas_temp_k={"well-a": 260.0, "well-b": 260.0},
            ambient_temp_k=245.0,
            soil_temp_k=278.0,
            wind_m_s=10.0,
            inlet_rh_fraction=1.0,
            dt_s=60.0,
            max_iter=1,
            t_tol_k=1e-12,
        )
        self.assertFalse(failed.converged)
        self.assertEqual(failed.status, "UNAVAILABLE")
        self.assertIsNone(failed.state)
        self.assertEqual(prev_snapshot.accepted_steps, 1)


class WinterScenarioTests(unittest.TestCase):
    def test_invalid_boundaries_fail_explicitly(self):
        valid = dict(
            fixed_pressures_pa={"blower": 99000.0}, nodal_mass_sources_kg_s={"well-a": 0.02},
            source_gas_temp_k={"well-a": 290.0}, ambient_temp_k=270.0, soil_temp_k=275.0,
            wind_m_s=3.0, inlet_rh_fraction=0.9, dt_s=60.0,
        )
        for override in (
            {"fixed_pressures_pa": {}},
            {"source_gas_temp_k": {}},
            {"max_iter": True},
            {"pump_reported_on_by_drain": {"trap-a": "yes"}},
        ):
            with self.assertRaises(ValueError):
                step_coupled(
                    build_synthetic_regression_facility(),
                    GasComposition({"CH4": 0.5, "CO2": 0.5}, basis_label="dry", data_class=DataClass.SIMULATED),
                    None,
                    **{**valid, **override},
                )
        for steps in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                run_synthetic_coupled_scenario(ScenarioId.SCENARIO_0_NORMAL_WINTER_BASELINE, steps=steps)

    def test_generated_weather_is_hypothetical_sensitivity_only(self):
        series = generate_hypothetical_weather_series(
            start_utc=datetime(2024, 12, 26, 15, 0, tzinfo=timezone.utc),
            hours=2,
            air_temps_c=(-10.0, -12.0),
        )
        self.assertEqual(series.data_class, DataClass.GENERATED)
        self.assertIn(HYPOTHETICAL_SENSITIVITY_TAG, series.limitations)

    def test_all_six_hansville_scenarios_preserve_provenance_and_unavailable_network(self):
        for sid in ScenarioId:
            res = run_hansville_scenario(sid)
            self.assertEqual(res.scope, "HANSVILLE_COMPONENT_SENSITIVITY_AND_DIAGNOSTICS")
            self.assertGreaterEqual(len(res.unavailable_calculations), 6)
            self.assertEqual(res.real_anchors["blower_inlet"]["quarter"], "Q4_2024")
            if sid == ScenarioId.SCENARIO_2_EXTREME_COLD:
                self.assertEqual(len(res.generated_inputs), 1)
                self.assertEqual(res.generated_inputs[0].data_class, DataClass.GENERATED)
            if sid == ScenarioId.SCENARIO_5_TEMP_SENSOR_FAILURE:
                self.assertIsInstance(res.derived_diagnostics["q4_inlet_freeze_margin_k"], UnavailableResult)
                self.assertIsInstance(res.derived_diagnostics["q4_inlet_psat_pa"], UnavailableResult)

    def test_stopped_blower_keeps_production_and_has_no_spurious_flow(self):
        # S4 no longer assumes production stops: wells keep producing, extraction suction is lost.
        result = run_synthetic_coupled_scenario(ScenarioId.SCENARIO_4_BLOWER_FAILURE)
        for step in result.disrupted_steps:
            self.assertTrue(step.converged)
            flows = step.state.gas.edge_mass_flows_kg_s
            self.assertEqual(flows["branch-a"], 0.02)
            self.assertEqual(flows["branch-b"], 0.03)
            self.assertLess(flows["header"], 0.05)  # condensed water left the gas phase upstream
        base_p = result.baseline_steps[-1].state.gas.node_pressures_pa
        dis_p = result.disrupted_steps[-1].state.gas.node_pressures_pa
        self.assertGreater(dis_p["well-a"], base_p["well-a"] + 2000.0)
        self.assertEqual(result.hypothetical_inputs["extraction_mode"], "PASSIVE_VENT_TO_HYPOTHETICAL_ATMOSPHERE")
        # Zero production with the blower stopped: every flow is exactly zero (no noise-born source).
        stopped = step_coupled(
            build_synthetic_regression_facility(),
            GasComposition({"CH4": 0.5, "CO2": 0.5}, basis_label="dry", data_class=DataClass.SIMULATED),
            None,
            fixed_pressures_pa={"blower": 101325.0}, nodal_mass_sources_kg_s={"well-a": 0.0, "well-b": 0.0},
            source_gas_temp_k={"well-a": 290.0, "well-b": 290.0}, ambient_temp_k=270.0, soil_temp_k=275.0,
            wind_m_s=3.0, inlet_rh_fraction=0.9, dt_s=60.0,
        )
        self.assertTrue(stopped.converged)
        self.assertEqual(set(stopped.state.gas.edge_mass_flows_kg_s.values()), {0.0})
        self.assertEqual(stopped.state.gas.max_mass_residual_kg_s, 0.0)
        self.assertEqual(sum(stopped.state.condensate.pipe_condensed_kg.values()), 0.0)
        tiny = step_coupled(
            build_synthetic_regression_facility(),
            GasComposition({"CH4": 0.5, "CO2": 0.5}, basis_label="dry", data_class=DataClass.SIMULATED),
            None,
            fixed_pressures_pa={"blower": 99000.0}, nodal_mass_sources_kg_s={"well-a": 1e-13},
            source_gas_temp_k={"well-a": 290.0}, ambient_temp_k=270.0, soil_temp_k=275.0,
            wind_m_s=3.0, inlet_rh_fraction=0.9, dt_s=60.0,
        )
        self.assertTrue(tiny.converged)
        self.assertGreater(tiny.state.gas.edge_mass_flows_kg_s["header"], 0.0)

    def test_synthetic_baseline_vs_disrupted_comparison_for_all_scenarios(self):
        for sid in ScenarioId:
            comp = run_synthetic_coupled_scenario(sid, steps=2, dt_s=60.0)
            self.assertEqual(comp.data_class, DataClass.SIMULATED)
            self.assertTrue(comp.baseline_steps[-1].converged)
            self.assertTrue(comp.disrupted_steps[-1].converged)
            self.assertTrue(comp.unaffected_branch_preserved)
            if sid == ScenarioId.SCENARIO_3_ICE_RESTRICTION:
                # Retained liquid/ice restriction on branch-a raises upstream well-a pressure vs intact baseline
                self.assertGreater(comp.pressure_deltas_pa["well-a"], 0.0)
                self.assertGreater(sum(comp.disrupted_steps[-1].state.freezing.ice_mass_kg.values()), 0.0)
            if sid == ScenarioId.SCENARIO_5_TEMP_SENSOR_FAILURE:
                self.assertTrue(comp.missing_sensor_masked)
                self.assertTrue(comp.unavailable_outputs)


class CoupledConservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.synthetic = build_synthetic_regression_facility()
        cls.comp = GasComposition({"CH4": 0.45, "CO2": 0.35, "N2": 0.20}, basis_label="dry", data_class=DataClass.SIMULATED)

    def _assert_cumulative_conservation(self, test_case, state, *, mass_tol_kg: float = 1e-11, energy_tol_j: float = 1e-5):
        total_water_now = (
            sum(state.freezing.liquid_mass_kg.values())
            + sum(state.freezing.ice_mass_kg.values())
            + sum(state.condensate.drain_mass_kg.values())
        )
        expected_water = (
            state.initial_total_water_kg
            + state.cumulative_condensed_kg
            - state.cumulative_drain_pumped_kg
            - state.cumulative_other_removed_kg
        )
        test_case.assertLessEqual(state.max_water_mass_residual_kg, mass_tol_kg)
        test_case.assertAlmostEqual(total_water_now, expected_water, delta=mass_tol_kg)

        stored_energy_now = sum(state.thermal.wall_stored_energy_j.values()) + sum(
            state.freezing.pool_enthalpy_j.values()
        )
        expected_energy = (
            state.initial_total_energy_j
            + state.cumulative_gas_heat_in_j
            + state.cumulative_condensation_latent_j
            - state.cumulative_energy_loss_j
            + state.cumulative_pool_advected_in_j
            - state.cumulative_pool_advected_out_j
        )
        test_case.assertLessEqual(state.max_energy_residual_j, energy_tol_j)
        test_case.assertAlmostEqual(stored_energy_now, expected_energy, delta=energy_tol_j)

    def test_25_steps_repeated_condensation_drainage_and_pumping(self):
        state = None
        sum_cond_mass_kg = 0.0
        sum_therm_lat_j = 0.0
        for step_idx in range(25):
            # Pump trap-a only after first step builds a positive liquid trap buffer
            pump_rate = 0.00005 if step_idx >= 2 else 0.0
            dt_s = 60.0
            res = step_coupled(
                self.synthetic,
                self.comp,
                state,
                fixed_pressures_pa={"blower": 99000.0},
                nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
                source_gas_temp_k={"well-a": 295.0, "well-b": 295.0},
                ambient_temp_k=276.0,
                soil_temp_k=278.0,
                wind_m_s=4.0,
                inlet_rh_fraction=0.95,
                dt_s=dt_s,
                gravity_drain_kg_s_by_pipe={"branch-a": 0.00015},
                pump_out_kg_s_by_drain={"trap-a": pump_rate},
                pump_reported_on_by_drain={"trap-a": pump_rate > 0.0},
            )
            self.assertTrue(res.converged)
            self.assertLess(res.water_mass_residual_kg, 1e-12)
            self.assertLess(res.energy_residual_j, 1e-6)
            state = res.state
            step_cond_m = sum(state.condensate.pipe_condensed_kg.values())
            step_therm_l = sum(state.thermal.pipe_condensation_latent_w.values()) * dt_s
            self.assertAlmostEqual(step_cond_m * WATER_LATENT_VAP_J_KG, step_therm_l, delta=1e-10)
            sum_cond_mass_kg += step_cond_m
            sum_therm_lat_j += step_therm_l
        self.assertEqual(state.accepted_steps, 25)
        self.assertGreater(state.cumulative_condensed_kg, 0.0)
        self.assertGreater(state.cumulative_drain_pumped_kg, 0.0)
        self.assertGreater(state.condensate.drain_mass_kg["trap-a"], 0.0)
        self.assertAlmostEqual(sum_cond_mass_kg * WATER_LATENT_VAP_J_KG, sum_therm_lat_j, delta=1e-9)
        self.assertAlmostEqual(state.cumulative_condensed_kg * WATER_LATENT_VAP_J_KG, state.cumulative_condensation_latent_j, delta=1e-9)
        self._assert_cumulative_conservation(self, state)

    def test_20_steps_initial_liquid_consecutive_freezing_without_mass_duplication(self):
        state = None
        ice_history = []
        for _ in range(20):
            res = step_coupled(
                self.synthetic,
                self.comp,
                state,
                fixed_pressures_pa={"blower": 99000.0},
                nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
                source_gas_temp_k={"well-a": 265.0, "well-b": 265.0},
                ambient_temp_k=245.0,
                soil_temp_k=276.0,
                wind_m_s=6.0,
                inlet_rh_fraction=0.0,
                dt_s=120.0,
                initial_pipe_liquid_kg={"branch-a": 2.0} if state is None else None,
                initial_pool_temp_k={"branch-a": 276.0} if state is None else None,
            )
            self.assertTrue(res.converged)
            self.assertLess(res.water_mass_residual_kg, 1e-12)
            self.assertLess(res.energy_residual_j, 1e-6)
            state = res.state
            tot_branch_a = state.freezing.liquid_mass_kg["branch-a"] + state.freezing.ice_mass_kg["branch-a"]
            self.assertAlmostEqual(tot_branch_a, 2.0, places=12)
            ice_history.append(state.freezing.ice_mass_kg["branch-a"])

        # Ice grew monotonically from cooling initial liquid without any mass inflation
        self.assertEqual(ice_history, sorted(ice_history))
        self.assertGreater(ice_history[-1], 0.5)
        self._assert_cumulative_conservation(self, state)

    def test_25_steps_freeze_then_melt_transition_across_melting_point(self):
        state = None
        seen_ice_plateau = False
        seen_fully_frozen = False
        seen_melting = False
        seen_reliquid = False
        # First 10 steps: freeze 1.0 kg completely below 273.15 K
        for _ in range(10):
            res = step_coupled(
                self.synthetic,
                self.comp,
                state,
                fixed_pressures_pa={"blower": 99000.0},
                nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
                source_gas_temp_k={"well-a": 265.0, "well-b": 265.0},
                ambient_temp_k=245.0,
                soil_temp_k=276.0,
                wind_m_s=8.0,
                inlet_rh_fraction=0.0,
                dt_s=180.0,
                initial_pipe_liquid_kg={"branch-a": 1.0} if state is None else None,
                initial_pool_temp_k={"branch-a": 274.5} if state is None else None,
            )
            self.assertTrue(res.converged)
            state = res.state
            frac = state.freezing.ice_fraction["branch-a"]
            if 0.0 < frac < 1.0 and abs(state.freezing.pool_temp_k["branch-a"] - ICE_FREEZE_TEMP_K) < 1e-9:
                seen_ice_plateau = True
            if frac == 1.0 and state.freezing.pool_temp_k["branch-a"] < ICE_FREEZE_TEMP_K:
                seen_fully_frozen = True
            self.assertAlmostEqual(
                state.freezing.liquid_mass_kg["branch-a"] + state.freezing.ice_mass_kg["branch-a"],
                1.0,
                places=12,
            )

        self.assertTrue(seen_ice_plateau)
        self.assertTrue(seen_fully_frozen)
        area_frozen = state.freezing.effective_flow_area_m2["branch-a"]

        # Next 15 steps: warm gas and ambient above 273.15 K to melt ice back to liquid
        for _ in range(15):
            res = step_coupled(
                self.synthetic,
                self.comp,
                state,
                fixed_pressures_pa={"blower": 99000.0},
                nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
                source_gas_temp_k={"well-a": 305.0, "well-b": 295.0},
                ambient_temp_k=298.0,
                soil_temp_k=278.0,
                wind_m_s=8.0,
                inlet_rh_fraction=0.0,
                dt_s=180.0,
            )
            self.assertTrue(res.converged)
            state = res.state
            frac = state.freezing.ice_fraction["branch-a"]
            if 0.0 < frac < 1.0 and abs(state.freezing.pool_temp_k["branch-a"] - ICE_FREEZE_TEMP_K) < 1e-9:
                seen_melting = True
            if frac == 0.0 and state.freezing.pool_temp_k["branch-a"] > ICE_FREEZE_TEMP_K:
                seen_reliquid = True

        self.assertEqual(state.accepted_steps, 25)
        self.assertTrue(seen_melting)
        self.assertTrue(seen_reliquid)
        self.assertGreater(state.freezing.effective_flow_area_m2["branch-a"], area_frozen)
        self._assert_cumulative_conservation(self, state)

    def test_20_steps_drainage_while_ice_remains_present(self):
        state = None
        for _ in range(20):
            res = step_coupled(
                self.synthetic,
                self.comp,
                state,
                fixed_pressures_pa={"blower": 99000.0},
                nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
                source_gas_temp_k={"well-a": 272.0, "well-b": 272.0},
                ambient_temp_k=271.5,
                soil_temp_k=274.0,
                wind_m_s=4.0,
                inlet_rh_fraction=0.95,
                dt_s=60.0,
                gravity_drain_kg_s_by_pipe={"branch-a": 0.01},
                initial_pipe_liquid_kg={"branch-a": 0.4} if state is None else None,
                initial_pipe_ice_kg={"branch-a": 1.6} if state is None else None,
                initial_pool_temp_k={"branch-a": ICE_FREEZE_TEMP_K} if state is None else None,
            )
            self.assertTrue(res.converged)
            self.assertLess(res.water_mass_residual_kg, 1e-12)
            self.assertLess(res.energy_residual_j, 1e-6)
            state = res.state
            # Ice stays trapped in pipe while available liquid drains into trap-a
            self.assertGreaterEqual(state.freezing.ice_mass_kg["branch-a"], 1.6)

        self.assertGreaterEqual(state.condensate.drain_mass_kg["trap-a"], 0.4)
        self.assertAlmostEqual(
            state.freezing.liquid_mass_kg["branch-a"]
            + state.freezing.ice_mass_kg["branch-a"]
            + state.condensate.drain_mass_kg["trap-a"],
            2.0 + state.cumulative_condensed_kg,
            places=11,
        )
        self._assert_cumulative_conservation(self, state)

    def test_20_steps_subzero_steady_and_small_inventory(self):
        # Sub-zero steady frozen branch-a alongside completely dry branch-b/header
        state = None
        for _ in range(20):
            res = step_coupled(
                self.synthetic,
                self.comp,
                state,
                fixed_pressures_pa={"blower": 99000.0},
                nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
                source_gas_temp_k={"well-a": 260.0, "well-b": 265.0},
                ambient_temp_k=260.0,
                soil_temp_k=265.0,
                wind_m_s=5.0,
                inlet_rh_fraction=0.0,
                dt_s=1800.0,
                initial_pipe_ice_kg={"branch-a": 1.0} if state is None else None,
                initial_pool_temp_k={"branch-a": 260.0} if state is None else None,
            )
            self.assertTrue(res.converged)
            state = res.state
            self.assertEqual(state.freezing.ice_mass_kg["branch-b"], 0.0)
            self.assertEqual(state.freezing.ice_mass_kg["header"], 0.0)
            self.assertEqual(state.freezing.ice_mass_kg["branch-a"], 1.0)
            self.assertAlmostEqual(state.freezing.pool_temp_k["branch-a"], 260.0, places=6)
        self._assert_cumulative_conservation(self, state)

    def test_closed_pipe_liquid_and_ice_isolated_across_multiple_steps(self):
        # Closed pipe with liquid at 285 K in cold 255 K ambient stays insulated on Step 1 and Step 2+
        state_liq = None
        for idx in range(3):
            res = step_coupled(
                self.synthetic,
                self.comp,
                state_liq,
                fixed_pressures_pa={"blower": 99000.0},
                nodal_mass_sources_kg_s={"well-b": 0.03},
                source_gas_temp_k={"well-b": 280.0},
                ambient_temp_k=255.0,
                soil_temp_k=276.0,
                wind_m_s=4.0,
                inlet_rh_fraction=0.0,
                dt_s=60.0,
                closed_pipes={"branch-a"},
                initial_pipe_liquid_kg={"branch-a": 1.0} if idx == 0 else None,
                initial_pool_temp_k={"branch-a": 285.0} if idx == 0 else None,
            )
            self.assertTrue(res.converged)
            self.assertEqual(res.water_mass_residual_kg, 0.0)
            self.assertLess(res.energy_residual_j, 1e-6)
            state_liq = res.state
            self.assertNotIn("branch-a", state_liq.thermal.pipe_wall_temp_k)
            self.assertEqual(state_liq.freezing.wall_to_pool_heat_w["branch-a"], 0.0)
            self.assertEqual(state_liq.freezing.liquid_mass_kg["branch-a"], 1.0)
            self.assertEqual(state_liq.freezing.ice_mass_kg["branch-a"], 0.0)
            self.assertEqual(state_liq.freezing.pool_temp_k["branch-a"], 285.0)
        self._assert_cumulative_conservation(self, state_liq)

        # Closed pipe with ice at 260 K in warm 295 K ambient remains unmelted across Step 1 and Step 2+
        state_ice = None
        for idx in range(3):
            res = step_coupled(
                self.synthetic,
                self.comp,
                state_ice,
                fixed_pressures_pa={"blower": 99000.0},
                nodal_mass_sources_kg_s={"well-b": 0.03},
                source_gas_temp_k={"well-b": 295.0},
                ambient_temp_k=295.0,
                soil_temp_k=280.0,
                wind_m_s=4.0,
                inlet_rh_fraction=0.0,
                dt_s=60.0,
                closed_pipes={"branch-a"},
                initial_pipe_ice_kg={"branch-a": 1.5} if idx == 0 else None,
                initial_pool_temp_k={"branch-a": 260.0} if idx == 0 else None,
            )
            self.assertTrue(res.converged)
            self.assertEqual(res.water_mass_residual_kg, 0.0)
            self.assertLess(res.energy_residual_j, 1e-6)
            state_ice = res.state
            self.assertNotIn("branch-a", state_ice.thermal.pipe_wall_temp_k)
            self.assertEqual(state_ice.freezing.wall_to_pool_heat_w["branch-a"], 0.0)
            self.assertEqual(state_ice.freezing.ice_mass_kg["branch-a"], 1.5)
            self.assertEqual(state_ice.freezing.liquid_mass_kg["branch-a"], 0.0)
            self.assertEqual(state_ice.freezing.pool_temp_k["branch-a"], 260.0)
        self._assert_cumulative_conservation(self, state_ice)

    def test_warming_wall_with_omitted_initial_pool_temp_uses_initial_baseline(self):
        # Ambient starts below 273.15 K while hot gas warms the wall above 273.15 K;
        # omitted initial_pool_temp_k must stay 273.15 K at t=0 rather than adopting final t_wall.
        res = step_coupled(
            self.synthetic,
            self.comp,
            None,
            fixed_pressures_pa={"blower": 99000.0},
            nodal_mass_sources_kg_s={"well-a": 0.1, "well-b": 0.03},
            source_gas_temp_k={"well-a": 330.0, "well-b": 280.0},
            ambient_temp_k=272.0,
            soil_temp_k=276.0,
            wind_m_s=1.0,
            inlet_rh_fraction=0.0,
            dt_s=60.0,
            initial_pipe_liquid_kg={"branch-a": 2.0},
        )
        self.assertTrue(res.converged)
        st = res.state
        self.assertGreater(st.thermal.pipe_wall_temp_k["branch-a"], ICE_FREEZE_TEMP_K)
        self.assertAlmostEqual(st.freezing.initial_pool_enthalpy_j["branch-a"], 2.0 * WATER_LATENT_FUSION_J_KG, places=6)
        self.assertGreater(st.freezing.wall_to_pool_heat_w["branch-a"], 0.0)
        self.assertAlmostEqual(
            st.freezing.pool_enthalpy_j["branch-a"] - st.freezing.initial_pool_enthalpy_j["branch-a"],
            st.freezing.wall_to_pool_heat_w["branch-a"] * 60.0,
            delta=1e-7,
        )
        self.assertLess(res.energy_residual_j, 1e-6)

    def test_equal_opposite_condensate_rate_faults_rejected_per_pipe(self):
        original = coupled_mod.step_surveyed_condensate

        def corrupt_rates(*args, **kwargs):
            result = original(*args, **kwargs)
            rates = dict(result.pipe_condensation_kg_s)
            rates["branch-a"] += 1e-6
            rates["branch-b"] -= 1e-6
            return replace(result, pipe_condensation_kg_s=rates)

        with patch.object(coupled_mod, "step_surveyed_condensate", side_effect=corrupt_rates):
            rejected = step_coupled(
                self.synthetic, self.comp, None, fixed_pressures_pa={"blower": 99000.0},
                nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
                source_gas_temp_k={"well-a": 295.0, "well-b": 295.0},
                ambient_temp_k=276.0, soil_temp_k=278.0, wind_m_s=4.0,
                inlet_rh_fraction=0.95, dt_s=60.0,
            )
        self.assertFalse(rejected.converged)
        self.assertIsNone(rejected.state)
        diagnostics = rejected.conservation_diagnostics
        for pipe in ("branch-a", "branch-b"):
            self.assertIn(f"pipe:{pipe}:mass_balance", diagnostics.failed_checks)
            self.assertAlmostEqual(diagnostics.pipe_mass_residuals_kg[pipe], 6e-5)

    def test_conservation_gate_rejects_commit_and_preserves_residuals(self):
        # Establish valid prior state, then force conservation check to fail even after Picard converges
        base = step_coupled(
            self.synthetic,
            self.comp,
            None,
            fixed_pressures_pa={"blower": 99000.0},
            nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
            source_gas_temp_k={"well-a": 295.0, "well-b": 295.0},
            ambient_temp_k=276.0,
            soil_temp_k=278.0,
            wind_m_s=4.0,
            inlet_rh_fraction=0.95,
            dt_s=60.0,
        )
        self.assertTrue(base.converged)

        rejected_e = step_coupled(
            self.synthetic,
            self.comp,
            base.state,
            fixed_pressures_pa={"blower": 99000.0},
            nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
            source_gas_temp_k={"well-a": 295.0, "well-b": 295.0},
            ambient_temp_k=276.0,
            soil_temp_k=278.0,
            wind_m_s=4.0,
            inlet_rh_fraction=0.95,
            dt_s=60.0,
            energy_tol_j=1e-16,
        )
        self.assertFalse(rejected_e.converged)
        self.assertEqual(rejected_e.status, "UNAVAILABLE")
        self.assertIsNone(rejected_e.state)
        self.assertGreater(rejected_e.energy_residual_j, 1e-16)
        self.assertLessEqual(rejected_e.max_delta_temp_k, 1e-3)
        self.assertIn("Conservation check exceeded tolerance", rejected_e.unavailable_reason.reason)

        rejected_m = step_coupled(
            self.synthetic,
            self.comp,
            base.state,
            fixed_pressures_pa={"blower": 99000.0},
            nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
            source_gas_temp_k={"well-a": 295.0, "well-b": 295.0},
            ambient_temp_k=276.0,
            soil_temp_k=278.0,
            wind_m_s=4.0,
            inlet_rh_fraction=0.95,
            dt_s=60.0,
            mass_tol_kg=1e-20,
        )
        self.assertFalse(rejected_m.converged)
        self.assertEqual(rejected_m.status, "UNAVAILABLE")
        self.assertIsNone(rejected_m.state)
        self.assertGreater(rejected_m.water_mass_residual_kg, 1e-20)
        self.assertIn("Conservation check exceeded tolerance", rejected_m.unavailable_reason.reason)
        self.assertIsNotNone(rejected_m.conservation_diagnostics)
        self.assertFalse(rejected_m.conservation_diagnostics.passed)

    def test_scale_aware_tolerance_formulas_and_micro_acceptance(self):
        self.assertEqual(scale_aware_mass_tolerance_kg(0.0), 1e-24)
        self.assertEqual(scale_aware_mass_tolerance_kg(1e-13), 1e-24)
        self.assertAlmostEqual(scale_aware_mass_tolerance_kg(5e-13), 5e-24, delta=1e-36)
        self.assertEqual(scale_aware_mass_tolerance_kg(1e-12), 1e-23)
        self.assertAlmostEqual(scale_aware_mass_tolerance_kg(5e-12), 5e-23, delta=1e-35)
        self.assertEqual(scale_aware_mass_tolerance_kg(10.0), DEFAULT_MASS_CONSERVATION_TOL_KG)

        self.assertEqual(scale_aware_energy_tolerance_j(0.0), 1e-21)
        self.assertAlmostEqual(scale_aware_energy_tolerance_j(6e-8), 6e-17, delta=1e-30)
        self.assertEqual(scale_aware_energy_tolerance_j(1e6), DEFAULT_ENERGY_CONSERVATION_TOL_J)

        for micro_kg in (1e-13, 5e-13, 1e-12, 5e-12):
            res = step_coupled(
                self.synthetic,
                self.comp,
                None,
                fixed_pressures_pa={"blower": 99000.0},
                nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.02},
                source_gas_temp_k={"well-a": 270.0, "well-b": 270.0},
                ambient_temp_k=265.0,
                soil_temp_k=271.0,
                wind_m_s=4.0,
                inlet_rh_fraction=0.0,
                dt_s=60.0,
                initial_pipe_liquid_kg={"branch-a": micro_kg},
            )
            self.assertTrue(res.converged)
            self.assertEqual(res.status, "ACCEPTED")
            diag = res.conservation_diagnostics
            self.assertIsNotNone(diag)
            self.assertTrue(diag.passed)
            self.assertEqual(diag.failed_checks, ())
            self.assertIsNone(diag.rejection_reason)
            self.assertAlmostEqual(diag.pipe_mass_tolerances_kg["branch-a"], 2.0 * micro_kg * 1e-11, delta=1e-28)
            self.assertLessEqual(diag.pipe_mass_residuals_kg["branch-a"], diag.pipe_mass_tolerances_kg["branch-a"])
            self.assertLessEqual(diag.pool_energy_residuals_j["branch-a"], diag.pool_energy_tolerances_j["branch-a"])
            self.assertLessEqual(
                diag.wall_pool_exchange_residuals_j["branch-a"],
                diag.wall_pool_exchange_tolerances_j["branch-a"],
            )

    def test_injected_complete_and_partial_micro_losses_rejected(self):
        orig_frz = coupled_mod.step_surveyed_freezing
        for micro_kg in (1e-13, 5e-13, 1e-12, 5e-12):
            for frac_keep, label in ((0.0, "complete"), (0.5, "partial_50pct")):
                def fake_frz(*args, _frac=frac_keep, **kwargs):
                    sol = orig_frz(*args, **kwargs)
                    liq = dict(sol.liquid_mass_kg)
                    ice = dict(sol.ice_mass_kg)
                    liq["branch-a"] *= _frac
                    ice["branch-a"] *= _frac
                    return replace(sol, liquid_mass_kg=liq, ice_mass_kg=ice)

                # Include 10.0 kg in drain trap-a (sloping branch-b cannot retain water under D4)
                # so a large system inventory would mask a pure-absolute tolerance.
                with patch.object(coupled_mod, "step_surveyed_freezing", side_effect=fake_frz):
                    res = step_coupled(
                        self.synthetic,
                        self.comp,
                        None,
                        fixed_pressures_pa={"blower": 99000.0},
                        nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.02},
                        source_gas_temp_k={"well-a": 270.0, "well-b": 270.0},
                        ambient_temp_k=265.0,
                        soil_temp_k=271.0,
                        wind_m_s=4.0,
                        inlet_rh_fraction=0.0,
                        dt_s=60.0,
                        initial_pipe_liquid_kg={"branch-a": micro_kg},
                        initial_drain_mass_kg={"trap-a": 10.0},
                    )
                self.assertFalse(res.converged, msg=f"{label} {micro_kg}")
                self.assertEqual(res.status, "UNAVAILABLE")
                self.assertIsNone(res.state)
                diag = res.conservation_diagnostics
                self.assertIsNotNone(diag)
                self.assertFalse(diag.passed)
                self.assertIn("pipe:branch-a:mass_balance", diag.failed_checks)
                self.assertGreater(diag.pipe_mass_residuals_kg["branch-a"], diag.pipe_mass_tolerances_kg["branch-a"])
                self.assertIn("Conservation check exceeded tolerance", diag.rejection_reason)

    def test_injected_lost_pipe_to_drain_transfers_rejected(self):
        orig_cond = coupled_mod.step_surveyed_condensate
        for micro_kg in (1e-13, 5e-13, 1e-12, 5e-12):
            def fake_cond(*args, **kwargs):
                sol = orig_cond(*args, **kwargs)
                dm = dict(sol.drain_mass_kg)
                dm["trap-a"] = 0.0
                return replace(sol, drain_mass_kg=dm)

            with patch.object(coupled_mod, "step_surveyed_condensate", side_effect=fake_cond):
                res = step_coupled(
                    self.synthetic,
                    self.comp,
                    None,
                    fixed_pressures_pa={"blower": 99000.0},
                    nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.02},
                    source_gas_temp_k={"well-a": 275.0, "well-b": 275.0},
                    ambient_temp_k=275.0,
                    soil_temp_k=275.0,
                    wind_m_s=4.0,
                    inlet_rh_fraction=0.0,
                    dt_s=60.0,
                    initial_pipe_liquid_kg={"branch-a": micro_kg},
                    gravity_drain_kg_s_by_pipe={"branch-a": micro_kg / 60.0},
                )
            self.assertFalse(res.converged, msg=f"lost_transfer {micro_kg}")
            self.assertEqual(res.status, "UNAVAILABLE")
            self.assertIsNone(res.state)
            diag = res.conservation_diagnostics
            self.assertIsNotNone(diag)
            self.assertFalse(diag.passed)
            self.assertIn("drain:trap-a:mass_balance", diag.failed_checks)
            self.assertGreater(diag.drain_mass_residuals_kg["trap-a"], diag.drain_mass_tolerances_kg["trap-a"])
            self.assertIn("Conservation check exceeded tolerance", res.unavailable_reason.reason)

    def test_injected_pool_and_wall_pool_energy_faults_rejected(self):
        orig_frz = coupled_mod.step_surveyed_freezing

        def corrupt_pool_enthalpy(*args, **kwargs):
            sol = orig_frz(*args, **kwargs)
            ph = dict(sol.pool_enthalpy_j)
            ph["branch-a"] += 1e-14
            return replace(sol, pool_enthalpy_j=ph)

        with patch.object(coupled_mod, "step_surveyed_freezing", side_effect=corrupt_pool_enthalpy):
            res_pool = step_coupled(
                self.synthetic,
                self.comp,
                None,
                fixed_pressures_pa={"blower": 99000.0},
                nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.02},
                source_gas_temp_k={"well-a": 270.0, "well-b": 270.0},
                ambient_temp_k=265.0,
                soil_temp_k=271.0,
                wind_m_s=4.0,
                inlet_rh_fraction=0.0,
                dt_s=60.0,
                initial_pipe_liquid_kg={"branch-a": 1e-13},
                initial_drain_mass_kg={"trap-a": 10.0},
            )
        self.assertFalse(res_pool.converged)
        self.assertIsNone(res_pool.state)
        self.assertIn("pool:branch-a:enthalpy_balance", res_pool.conservation_diagnostics.failed_checks)
        self.assertGreater(
            res_pool.conservation_diagnostics.pool_energy_residuals_j["branch-a"],
            res_pool.conservation_diagnostics.pool_energy_tolerances_j["branch-a"],
        )

        orig_therm = coupled_mod.step_surveyed_thermal

        def corrupt_wall_pool_exchange(*args, **kwargs):
            sol = orig_therm(*args, **kwargs)
            pph = dict(sol.pipe_pool_heat_w)
            pph["branch-a"] += 1e-14
            return replace(sol, pipe_pool_heat_w=pph)

        with patch.object(coupled_mod, "step_surveyed_thermal", side_effect=corrupt_wall_pool_exchange):
            res_wp = step_coupled(
                self.synthetic,
                self.comp,
                None,
                fixed_pressures_pa={"blower": 99000.0},
                nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.02},
                source_gas_temp_k={"well-a": 270.0, "well-b": 270.0},
                ambient_temp_k=265.0,
                soil_temp_k=271.0,
                wind_m_s=4.0,
                inlet_rh_fraction=0.0,
                dt_s=60.0,
                initial_pipe_liquid_kg={"branch-a": 1e-13},
                initial_drain_mass_kg={"trap-a": 10.0},
            )
        self.assertFalse(res_wp.converged)
        self.assertIsNone(res_wp.state)
        self.assertIn("pipe:branch-a:wall_pool_exchange", res_wp.conservation_diagnostics.failed_checks)

    def test_valid_mixed_scale_and_25_step_condensation_drainage_accepted(self):
        mixed = step_coupled(
            self.synthetic,
            self.comp,
            None,
            fixed_pressures_pa={"blower": 99000.0},
            nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.05},
            source_gas_temp_k={"well-a": 272.0, "well-b": 310.0},
            ambient_temp_k=268.0,
            soil_temp_k=272.0,
            wind_m_s=4.0,
            inlet_rh_fraction=0.95,
            dt_s=60.0,
            initial_pipe_liquid_kg={"branch-a": 1e-13},
            initial_drain_mass_kg={"trap-a": 10.0},
        )
        self.assertTrue(mixed.converged)
        self.assertEqual(mixed.status, "ACCEPTED")
        self.assertTrue(mixed.conservation_diagnostics.passed)

        state = None
        for idx in range(25):
            r = step_coupled(
                self.synthetic,
                self.comp,
                state,
                fixed_pressures_pa={"blower": 99000.0},
                nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
                source_gas_temp_k={"well-a": 295.0, "well-b": 295.0},
                ambient_temp_k=275.0,
                soil_temp_k=276.0,
                wind_m_s=4.0,
                inlet_rh_fraction=0.95,
                dt_s=60.0,
                gravity_drain_kg_s_by_pipe={"branch-a": 5e-4},
                pump_out_kg_s_by_drain={"trap-a": 2e-4 if idx % 2 == 1 else 0.0},
            )
            self.assertTrue(r.converged)
            self.assertEqual(r.status, "ACCEPTED")
            self.assertTrue(r.conservation_diagnostics.passed)
            state = r.state
        self.assertEqual(state.accepted_steps, 25)
        self._assert_cumulative_conservation(self, state)
