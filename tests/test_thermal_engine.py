"""Tests for Phase 2 Hansville thermal diagnostics and surveyed thermal solver."""
from math import exp, log, pi
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from physics.data import DataClass, SourceCitation, UnavailableResult  # noqa: E402
from physics.gas import GasComposition, compute_gas_properties, solve_surveyed_gas_network  # noqa: E402
from physics.network.engineering import wall_benchmark  # noqa: E402
from physics.network.geometry import geometry  # noqa: E402
from physics.network.partial import (  # noqa: E402
    EvidenceKind,
    HANSVILLE_DATASET_SCOPE,
    HANSVILLE_FACILITY_ID,
    VerificationClaim,
    VerifiedEvidenceRecord,
    assess_capabilities,
    build_hansville_partial_facility,
    build_synthetic_regression_facility,
)
from physics.thermal import (  # noqa: E402
    KELVIN_OFFSET,
    compute_blower_sensible_enthalpy,
    extract_blower_temp_rises,
    screen_hansville_thermal_records,
    step_surveyed_thermal,
)


def _ev(claim: VerificationClaim, basis):
    return VerifiedEvidenceRecord(
        facility_id=HANSVILLE_FACILITY_ID,
        dataset_scope=HANSVILLE_DATASET_SCOPE,
        claim=claim,
        evidence_kind=EvidenceKind.SOURCE_DOCUMENTED,
        citation=SourceCitation("Test SOP (TH-01)", "p. 2"),
        verified_basis=basis,
    )


class HansvilleThermalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hansville = build_hansville_partial_facility()
        cls.matrix_default = assess_capabilities(cls.hansville)

    def test_observed_blower_temp_rise_is_derived_and_enthalpy_is_gated(self):
        rises = extract_blower_temp_rises(self.hansville)
        self.assertEqual(len(rises), 4)
        for r in rises:
            self.assertEqual(r.observed_temp_rise_k.data_class, DataClass.DERIVED)
            self.assertIn("not compression work or motor heat", r.limitations)

        # Default enthalpy query must return UnavailableResult
        blocked = compute_blower_sensible_enthalpy(
            self.hansville,
            self.matrix_default,
            (),
            "Q4_2024",
            {"CH4": 0.024, "CO2": 0.153, "O2": 0.037, "N2": 0.786},
        )
        self.assertIsInstance(blocked, UnavailableResult)

        # Unlock WITHOUT barometric weather or inH2O calibration
        ev = (
            _ev(VerificationClaim.SCFM_STANDARD_CONDITIONS, {"p_std_pa": 101325.0, "t_std_k": 288.7056}),
            _ev(VerificationClaim.BALANCE_GAS_SPECIATION, {"species": ("N2",)}),
            _ev(VerificationClaim.DRY_WET_MOISTURE_BASIS, {"gas_basis": "dry", "moisture_basis": "dry"}),
            _ev(VerificationClaim.MOLECULAR_WEIGHT_BASIS, {"method": "ideal-gas"}),
            _ev(VerificationClaim.BLOWER_STEADY_FLOW, {"criterion": "steady port sampling"}),
            _ev(VerificationClaim.HEAT_CAPACITY_BASIS, {"method": "ideal-gas cp(T)"}),
        )
        matrix_unlocked = assess_capabilities(self.hansville, verified_evidence=ev)
        enth = compute_blower_sensible_enthalpy(
            self.hansville,
            matrix_unlocked,
            ev,
            "Q4_2024",
            {"CH4": 0.024, "CO2": 0.153, "O2": 0.037, "N2": 0.786},
        )
        self.assertNotIsInstance(enth, UnavailableResult)
        self.assertEqual(enth.sensible_enthalpy_rate_w.data_class, DataClass.DERIVED)
        self.assertGreater(enth.sensible_enthalpy_rate_w.value, 500.0)

    def test_screening_excludes_tr7_anomaly_and_spatial_thermal_unavailable(self):
        screened = screen_hansville_thermal_records(self.hansville)
        tr7_q3 = next(s for s in screened if s.asset_id == "TR-7" and s.quarter == "Q3_2024")
        self.assertTrue(tr7_q3.anomaly_excluded)
        self.assertIsNone(tr7_q3.margin_above_zero_c)

        comp = GasComposition({"CH4": 0.5, "CO2": 0.5}, basis_label="dry", data_class=DataClass.SIMULATED)
        props = compute_gas_properties(comp, 280.0, 100000.0)
        spatial = step_surveyed_thermal(
            self.hansville,
            None,
            props,
            None,
            source_gas_temp_k={},
            ambient_temp_k=270.0,
            soil_temp_k=280.0,
            wind_m_s=3.0,
            dt_s=60.0,
        )
        self.assertIsInstance(spatial, UnavailableResult)


class SurveyedThermalSolverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.synthetic = build_synthetic_regression_facility()
        comp = GasComposition({"CH4": 0.45, "CO2": 0.35, "N2": 0.20}, basis_label="dry", data_class=DataClass.SIMULATED)
        cls.props = compute_gas_properties(comp, 280.0, 100000.0)

    def test_analytical_single_node_transient_and_timestep_refinement(self):
        # Zero mass flow isolates pipe wall transient cooling against exact analytical exponential
        sol_zero = solve_surveyed_gas_network(
            self.synthetic,
            self.props,
            fixed_pressures_pa={"well-a": 100000.0, "well-b": 100000.0, "join": 100000.0, "blower": 100000.0},
        )
        p0 = self.synthetic.raw_facility["pipes"][0]  # branch-a (exposed)
        geom = self.synthetic.validation_report["geometry"]["branch-a"]
        length = float(geom["length_m"])
        bench = wall_benchmark(p0)
        c_wall = float(bench["heat_capacity_J_mK"]) * length
        h_ext = 10.0
        r_ext_per_m = 1.0 / (pi * float(p0["od_m"]) * h_ext)
        g_ext = length / (float(bench["radial_resistance_K_m_W"]) + r_ext_per_m)
        tau = c_wall / g_ext

        t_init, t_amb, total_t = 290.0, 265.0, 300.0
        exact_t = t_amb + (t_init - t_amb) * exp(-total_t / tau)

        def run_steps(n_steps: int) -> float:
            dt = total_t / n_steps
            state = None
            from physics.thermal import SurveyedThermalState
            state = SurveyedThermalState(
                time_s=0.0,
                pipe_wall_temp_k={"branch-a": t_init, "branch-b": t_init, "header": t_init},
                pipe_gas_in_k={}, pipe_gas_out_k={}, node_gas_temp_k={},
                exposed_heat_loss_w=0.0, buried_heat_loss_w=0.0,
                pipe_heat_loss_w={}, wall_stored_energy_j={},
                max_energy_residual_w=0.0, data_class=DataClass.SIMULATED,
            )
            for _ in range(n_steps):
                state = step_surveyed_thermal(
                    self.synthetic, sol_zero, self.props, state,
                    source_gas_temp_k={"well-a": t_init, "well-b": t_init},
                    ambient_temp_k=t_amb, soil_temp_k=280.0, wind_m_s=0.0, dt_s=dt,
                    exposed_h_override_w_m2k=h_ext,
                )
            return state.pipe_wall_temp_k["branch-a"]

        err_coarse = abs(run_steps(5) - exact_t)
        err_fine = abs(run_steps(100) - exact_t)
        self.assertLess(err_fine, err_coarse)
        self.assertLess(err_fine, 0.05)

    def test_exposed_and_buried_heat_losses_separated_and_energy_conserved(self):
        sol = solve_surveyed_gas_network(
            self.synthetic, self.props,
            fixed_pressures_pa={"blower": 99000.0},
            nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
        )
        state = step_surveyed_thermal(
            self.synthetic, sol, self.props, None,
            source_gas_temp_k={"well-a": 290.0, "well-b": 295.0},
            ambient_temp_k=260.0, soil_temp_k=280.0, wind_m_s=4.0, dt_s=60.0,
        )
        self.assertLess(state.max_energy_residual_w, 1e-9)
        self.assertGreater(state.exposed_heat_loss_w, 0.0)
        self.assertGreater(state.buried_heat_loss_w, 0.0)
        self.assertEqual(state.data_class, DataClass.SIMULATED)
