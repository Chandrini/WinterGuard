"""Tests for Phase 2 condensate moisture, tank inventory, and freezing/restriction."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from physics.condensate import (  # noqa: E402
    WATER_LATENT_VAP_J_KG,
    SurveyedCondensateState,
    hansville_condensate_inventory_summary,
    hansville_single_point_saturation_limits,
    saturation_vapour_pressure_pa,
    step_surveyed_condensate,
)
from physics.condensate.model import open_channel_segment_geometry  # noqa: E402
from physics.data import DataClass, UnavailableResult  # noqa: E402
from physics.freezing import (  # noqa: E402
    ICE_FREEZE_TEMP_K,
    WATER_LATENT_FUSION_J_KG,
    hansville_freeze_margin_diagnostics,
    step_surveyed_freezing,
)
from physics.gas import GasComposition, compute_gas_properties, solve_surveyed_gas_network  # noqa: E402
from physics.network.coupled import step_coupled  # noqa: E402
from physics.network.partial import (  # noqa: E402
    assess_capabilities,
    build_hansville_partial_facility,
    build_synthetic_regression_facility,
)
from physics.thermal import SurveyedThermalState, step_surveyed_thermal  # noqa: E402


class HansvilleCondensateAndFreezingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hansville = build_hansville_partial_facility()
        cls.matrix = assess_capabilities(cls.hansville)

    def test_single_point_saturation_and_unavailable_actual_rates(self):
        self.assertAlmostEqual(saturation_vapour_pressure_pa(0.0), 611.21, places=1)
        limits = hansville_single_point_saturation_limits(self.hansville)
        self.assertGreater(len(limits), 80)
        self.assertEqual(limits[0].saturation_pressure_pa.data_class, DataClass.DERIVED)

        summary = hansville_condensate_inventory_summary(self.hansville, self.matrix)
        self.assertEqual(len(summary.tank_records), 5)
        self.assertEqual(len(summary.sump_s2_records), 4)
        self.assertIsInstance(summary.accumulation_rate_result, UnavailableResult)
        self.assertIsInstance(summary.sump_s2_volume_result, UnavailableResult)
        self.assertIsInstance(summary.actual_condensation_rate_result, UnavailableResult)

    def test_hansville_freeze_margin_and_blockage_unavailable(self):
        margins, ice_gate = hansville_freeze_margin_diagnostics(self.hansville, self.matrix)
        self.assertGreater(len(margins), 80)
        self.assertIsInstance(ice_gate, UnavailableResult)
        # Step calls on Hansville return UnavailableResult
        self.assertIsInstance(
            step_surveyed_condensate(
                self.hansville, None, None, None,
                dry_molar_mass_kg_mol=0.03, inlet_rh_fraction=1.0, dt_s=60.0,
            ),
            UnavailableResult,
        )
        self.assertIsInstance(
            step_surveyed_freezing(self.hansville, None, None, None, dt_s=60.0),
            UnavailableResult,
        )


class SurveyedCondensateAndFreezingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.synthetic = build_synthetic_regression_facility()
        cls.comp = GasComposition({"CH4": 0.45, "CO2": 0.35, "N2": 0.20}, basis_label="dry", data_class=DataClass.SIMULATED)
        cls.props = compute_gas_properties(cls.comp, 280.0, 100000.0)
        cls.gas_sol = solve_surveyed_gas_network(
            cls.synthetic, cls.props,
            fixed_pressures_pa={"blower": 99000.0},
            nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
        )
        cls.thermal = step_surveyed_thermal(
            cls.synthetic, cls.gas_sol, cls.props, None,
            source_gas_temp_k={"well-a": 300.0, "well-b": 300.0},
            ambient_temp_k=260.0, soil_temp_k=275.0, wind_m_s=4.0, dt_s=60.0,
        )

    def test_closed_water_balance_and_pump_on_zero_drainage(self):
        cond = step_surveyed_condensate(
            self.synthetic, self.gas_sol, self.thermal, None,
            dry_molar_mass_kg_mol=self.props.molar_mass_kg_mol,
            inlet_rh_fraction=1.0, dt_s=60.0,
            gravity_drain_kg_s_by_pipe={"branch-a": 1.0},
            pump_out_kg_s_by_drain={"trap-a": 0.0},
            pump_reported_on_by_drain={"trap-a": True},
        )
        self.assertLess(cond.water_balance_residual_kg, 1e-12)
        self.assertGreater(cond.pipe_condensation_kg_s["branch-a"], 0.0)
        self.assertEqual(cond.drain_pump_flags["trap-a"], "PUMP_REPORTED_ON_WITH_ZERO_DRAINAGE")
        self.assertGreater(cond.drain_mass_kg["trap-a"], 0.0)

    def test_dry_pipe_at_minus_30c_produces_zero_ice_and_zero_blockage(self):
        cold_thermal = SurveyedThermalState(
            time_s=60.0,
            pipe_wall_temp_k={"branch-a": 243.15, "branch-b": 243.15, "header": 243.15},
            pipe_gas_in_k={}, pipe_gas_out_k={}, node_gas_temp_k={},
            exposed_heat_loss_w=0.0, buried_heat_loss_w=0.0,
            pipe_heat_loss_w={}, wall_stored_energy_j={}, max_energy_residual_w=0.0,
            data_class=DataClass.SIMULATED,
        )
        dry_cond = SurveyedCondensateState(
            time_s=60.0,
            pipe_condensation_kg_s={"branch-a": 0.0, "branch-b": 0.0, "header": 0.0},
            pipe_latent_heat_w={"branch-a": 0.0, "branch-b": 0.0, "header": 0.0},
            pipe_liquid_mass_kg={"branch-a": 0.0, "branch-b": 0.0, "header": 0.0},
            pipe_pool_depth_m={"branch-a": 0.0, "branch-b": 0.0, "header": 0.0},
            pipe_liquid_area_m2={"branch-a": 0.0, "branch-b": 0.0, "header": 0.0},
            effective_flow_area_m2={}, drain_mass_kg={"trap-a": 0.0},
            drain_pump_flags={"trap-a": "IDLE"}, water_balance_residual_kg=0.0,
            data_class=DataClass.SIMULATED,
        )
        frz = step_surveyed_freezing(self.synthetic, cold_thermal, dry_cond, None, dt_s=60.0)
        self.assertEqual(frz.ice_mass_kg["branch-a"], 0.0)
        self.assertEqual(frz.ice_fraction["branch-a"], 0.0)

    def test_enthalpy_phase_change_plateau_at_freezing_temperature(self):
        cold_thermal = SurveyedThermalState(
            time_s=60.0,
            pipe_wall_temp_k={"branch-a": 253.15, "branch-b": 280.0, "header": 280.0},
            pipe_gas_in_k={}, pipe_gas_out_k={}, node_gas_temp_k={},
            exposed_heat_loss_w=0.0, buried_heat_loss_w=0.0,
            pipe_heat_loss_w={}, wall_stored_energy_j={}, max_energy_residual_w=0.0,
            data_class=DataClass.SIMULATED,
        )
        wet_cond = SurveyedCondensateState(
            time_s=60.0,
            pipe_condensation_kg_s={"branch-a": 0.0, "branch-b": 0.0, "header": 0.0},
            pipe_latent_heat_w={"branch-a": 0.0, "branch-b": 0.0, "header": 0.0},
            pipe_liquid_mass_kg={"branch-a": 2.0, "branch-b": 0.0, "header": 0.0},
            pipe_pool_depth_m={"branch-a": 0.02, "branch-b": 0.0, "header": 0.0},
            pipe_liquid_area_m2={"branch-a": 0.002, "branch-b": 0.0, "header": 0.0},
            effective_flow_area_m2={}, drain_mass_kg={"trap-a": 0.0},
            drain_pump_flags={"trap-a": "IDLE"}, water_balance_residual_kg=0.0,
            data_class=DataClass.SIMULATED,
        )
        frz = step_surveyed_freezing(self.synthetic, cold_thermal, wet_cond, None, dt_s=100.0)
        self.assertLess(frz.max_energy_residual_j, 1e-6)
        self.assertEqual(frz.pool_temp_k["branch-a"], ICE_FREEZE_TEMP_K)
        self.assertGreater(frz.ice_fraction["branch-a"], 0.0)
        self.assertLess(frz.ice_fraction["branch-a"], 1.0)

    def test_circular_segment_open_channel_hydraulic_diameter(self):
        from math import pi, sqrt
        d = 0.2
        a_bore = pi * d * d / 4.0

        depth0, blk0, a0, dh0 = open_channel_segment_geometry(d, 0.0)
        self.assertEqual(depth0, 0.0)
        self.assertEqual(blk0, 0.0)
        self.assertAlmostEqual(a0, a_bore, places=12)
        self.assertAlmostEqual(dh0, d, places=12)

        # Half-full horizontal pipe: A_open = 0.5 * pi * R^2, P_wet = pi*R + 2*R -> D_h = (pi/(pi+2))*D
        depth_half, blk_half, a_half, dh_half = open_channel_segment_geometry(d, 0.5 * a_bore)
        self.assertAlmostEqual(depth_half, 0.5 * d, places=9)
        self.assertAlmostEqual(blk_half, 0.5 * a_bore, places=9)
        self.assertAlmostEqual(a_half, 0.5 * a_bore, places=9)
        expected_dh_half = (pi / (pi + 2.0)) * d
        self.assertAlmostEqual(dh_half, expected_dh_half, places=9)
        self.assertNotAlmostEqual(dh_half, sqrt(4.0 * a_half / pi), places=2)

        # Interior fill fractions satisfy 0 < D_h < D and open area < A_bore
        for frac in (0.01, 0.1, 0.25, 0.75, 0.9, 0.99):
            _, _, a_open, dh = open_channel_segment_geometry(d, frac * a_bore)
            self.assertAlmostEqual(a_open, (1.0 - frac) * a_bore, places=9)
            self.assertGreater(dh, 0.0)
            self.assertLess(dh, d)

    def test_gravity_drainage_ignores_ice_and_excess_removal_raises(self):
        # All-ice inventory cannot drain into trap-a even when gravity drain capacity is large
        cond1 = step_surveyed_condensate(
            self.synthetic,
            self.gas_sol,
            self.thermal,
            None,
            dry_molar_mass_kg_mol=self.props.molar_mass_kg_mol,
            inlet_rh_fraction=0.0,
            dt_s=60.0,
            gravity_drain_kg_s_by_pipe={"branch-a": 1.0},
            initial_pipe_liquid_kg={"branch-a": 0.0},
            initial_pipe_ice_kg={"branch-a": 1.5},
        )
        self.assertEqual(cond1.pipe_gravity_drained_kg["branch-a"], 0.0)
        self.assertEqual(cond1.drain_mass_kg["trap-a"], 0.0)
        self.assertEqual(cond1.pipe_liquid_mass_kg["branch-a"], 0.0)
        self.assertLess(cond1.water_balance_residual_kg, 1e-12)

        cold_therm = SurveyedThermalState(
            time_s=60.0,
            pipe_wall_temp_k={"branch-a": 265.0, "branch-b": 280.0, "header": 280.0},
            pipe_gas_in_k={}, pipe_gas_out_k={}, node_gas_temp_k={},
            exposed_heat_loss_w=0.0, buried_heat_loss_w=0.0,
            pipe_heat_loss_w={}, wall_stored_energy_j={}, max_energy_residual_w=0.0,
            data_class=DataClass.SIMULATED,
        )
        frz1 = step_surveyed_freezing(self.synthetic, cold_therm, cond1, None, dt_s=60.0)
        self.assertEqual(frz1.ice_mass_kg["branch-a"], 1.5)
        self.assertEqual(frz1.liquid_mass_kg["branch-a"], 0.0)

        # Freezing liquid creates new ice; forgetting prev_freezing_state must fail loudly
        cond_wet = step_surveyed_condensate(
            self.synthetic,
            self.gas_sol,
            cold_therm,
            None,
            dry_molar_mass_kg_mol=self.props.molar_mass_kg_mol,
            inlet_rh_fraction=0.0,
            dt_s=60.0,
            initial_pipe_liquid_kg={"branch-a": 0.5},
        )
        frz_wet = step_surveyed_freezing(self.synthetic, cold_therm, cond_wet, None, dt_s=60.0)
        self.assertGreater(frz_wet.ice_mass_kg["branch-a"], 0.0)
        cond_stale = step_surveyed_condensate(
            self.synthetic,
            self.gas_sol,
            cold_therm,
            cond_wet,
            dry_molar_mass_kg_mol=self.props.molar_mass_kg_mol,
            inlet_rh_fraction=0.0,
            dt_s=60.0,
        )
        with self.assertRaises(ValueError):
            step_surveyed_freezing(self.synthetic, cold_therm, cond_stale, frz_wet, dt_s=60.0)

        # Attempting to remove more liquid than exists (trying to extract ice) raises ValueError
        with self.assertRaises(ValueError):
            step_surveyed_condensate(
                self.synthetic,
                self.gas_sol,
                cold_therm,
                cond1,
                dry_molar_mass_kg_mol=self.props.molar_mass_kg_mol,
                inlet_rh_fraction=0.0,
                dt_s=60.0,
                prev_freezing_state=frz1,
                other_removed_kg_s_by_pipe={"branch-a": 0.01},
            )

        # Attempting to pump more than trap mass raises ValueError (no silent clamping)
        with self.assertRaises(ValueError):
            step_surveyed_condensate(
                self.synthetic,
                self.gas_sol,
                cold_therm,
                cond1,
                dry_molar_mass_kg_mol=self.props.molar_mass_kg_mol,
                inlet_rh_fraction=0.0,
                dt_s=60.0,
                prev_freezing_state=frz1,
                pump_out_kg_s_by_drain={"trap-a": 0.1},
            )

        # Attempting to remove 5e-13 kg liquid when liquid is 0.0 (only ice) raises ValueError
        with self.assertRaises(ValueError):
            step_surveyed_condensate(
                self.synthetic,
                self.gas_sol,
                cold_therm,
                cond1,
                dry_molar_mass_kg_mol=self.props.molar_mass_kg_mol,
                inlet_rh_fraction=0.0,
                dt_s=1.0,
                prev_freezing_state=frz1,
                other_removed_kg_s_by_pipe={"branch-a": 5e-13},
            )

    def test_small_inventory_and_long_timestep_stability(self):
        for init_mass in (1e-4, 1e-6, 5e-12, 1e-12, 5e-13, 1e-13):
            state = None
            for _ in range(20):
                res = step_coupled(
                    self.synthetic,
                    self.comp,
                    state,
                    fixed_pressures_pa={"blower": 99000.0},
                    nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
                    source_gas_temp_k={"well-a": 285.0, "well-b": 285.0},
                    ambient_temp_k=245.0,
                    soil_temp_k=276.0,
                    wind_m_s=5.0,
                    inlet_rh_fraction=0.0,
                    dt_s=3600.0,
                    initial_pipe_liquid_kg={"branch-a": init_mass} if state is None else None,
                )
                self.assertTrue(res.converged)
                self.assertLessEqual(res.state.freezing.water_mass_residual_kg, 1e-24)
                self.assertLessEqual(res.water_mass_residual_kg, 1e-12)
                self.assertLessEqual(res.energy_residual_j, 1e-6)
                state = res.state
                t_pool = state.freezing.pool_temp_k["branch-a"]
                self.assertGreaterEqual(t_pool, 245.0)
                self.assertLessEqual(t_pool, 285.0)
            tot_final = state.freezing.liquid_mass_kg["branch-a"] + state.freezing.ice_mass_kg["branch-a"]
            self.assertLessEqual(abs(tot_final - init_mass), max(1e-24, 1e-12 * init_mass))
            self.assertEqual(state.freezing.ice_fraction["branch-a"], 1.0)

    def test_warming_wall_omitted_initial_pool_temp_has_no_phantom_energy(self):
        # Standalone step_surveyed_freezing with omitted initial_pool_temp_k starts at 273.15 K
        warm_therm = SurveyedThermalState(
            time_s=60.0,
            pipe_wall_temp_k={"branch-a": 285.0, "branch-b": 280.0, "header": 280.0},
            pipe_gas_in_k={}, pipe_gas_out_k={}, node_gas_temp_k={},
            exposed_heat_loss_w=0.0, buried_heat_loss_w=0.0,
            pipe_heat_loss_w={}, wall_stored_energy_j={}, max_energy_residual_w=0.0,
            data_class=DataClass.SIMULATED,
        )
        wet_cond = SurveyedCondensateState(
            time_s=60.0,
            pipe_condensation_kg_s={"branch-a": 0.0, "branch-b": 0.0, "header": 0.0},
            pipe_latent_heat_w={"branch-a": 0.0, "branch-b": 0.0, "header": 0.0},
            pipe_liquid_mass_kg={"branch-a": 2.0, "branch-b": 0.0, "header": 0.0},
            pipe_pool_depth_m={"branch-a": 0.02, "branch-b": 0.0, "header": 0.0},
            pipe_liquid_area_m2={"branch-a": 0.002, "branch-b": 0.0, "header": 0.0},
            effective_flow_area_m2={}, drain_mass_kg={"trap-a": 0.0},
            drain_pump_flags={"trap-a": "IDLE"}, water_balance_residual_kg=0.0,
            data_class=DataClass.SIMULATED,
        )
        frz = step_surveyed_freezing(self.synthetic, warm_therm, wet_cond, None, dt_s=60.0)
        self.assertAlmostEqual(frz.initial_pool_enthalpy_j["branch-a"], 2.0 * WATER_LATENT_FUSION_J_KG, places=6)
        self.assertGreater(frz.wall_to_pool_heat_w["branch-a"], 0.0)
        self.assertGreater(frz.pool_enthalpy_j["branch-a"], frz.initial_pool_enthalpy_j["branch-a"])
