"""Tests for Phase 2 gas mixture properties, Hansville diagnostics, and surveyed hydraulics."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from physics.data import (  # noqa: E402
    DataClass,
    MeasurementStatus,
    SourceCitation,
    TrackedQuantity,
    UnavailableResult,
)
from physics.gas import (  # noqa: E402
    DEFAULT_STD_PRESSURE_PA,
    DEFAULT_STD_TEMP_K,
    GasComposition,
    compute_gas_properties,
    compute_hansville_scfm_mass_flow,
    compute_wellhead_pressure_diagnostics,
    haaland_friction_factor,
    scfm_to_mass_flow_kg_s,
    simulate_component_hydraulic_sensitivity,
    solve_surveyed_gas_network,
    summarize_metered_scfm_by_date,
)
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


def _ev(claim: VerificationClaim, basis, report="Calibration SOP (SOP-01)", page="p. 1"):
    return VerifiedEvidenceRecord(
        facility_id=HANSVILLE_FACILITY_ID,
        dataset_scope=HANSVILLE_DATASET_SCOPE,
        claim=claim,
        evidence_kind=EvidenceKind.SOURCE_DOCUMENTED,
        citation=SourceCitation(report, page),
        verified_basis=basis,
    )


class GasPropertiesAndHansvilleDiagnosticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hansville = build_hansville_partial_facility()
        cls.matrix_default = assess_capabilities(cls.hansville)

    def test_gas_composition_rejects_invalid_species_or_non_unity_sum(self):
        with self.assertRaises(ValueError):
            GasComposition({"CH4": 0.5, "UNKNOWN_BAL": 0.5}, basis_label="dry", data_class=DataClass.SIMULATED)
        with self.assertRaises(ValueError):
            GasComposition({"CH4": 0.5, "CO2": 0.2}, basis_label="dry", data_class=DataClass.SIMULATED)

    def test_ideal_gas_properties_and_scfm_conversion(self):
        comp = GasComposition({"CH4": 0.45, "CO2": 0.35, "N2": 0.18, "O2": 0.02}, basis_label="dry", data_class=DataClass.SIMULATED)
        props = compute_gas_properties(comp, 280.0, 100000.0)
        self.assertGreater(props.density_kg_m3, 1.0)
        self.assertGreater(props.viscosity_pa_s, 1e-6)
        self.assertGreater(props.cp_j_kg_k, 800.0)
        m_dot = scfm_to_mass_flow_kg_s(100.0, props.molar_mass_kg_mol, p_std_pa=DEFAULT_STD_PRESSURE_PA, t_std_k=DEFAULT_STD_TEMP_K)
        self.assertGreater(m_dot, 0.04)

    def test_hansville_mass_flow_and_scfm_round_comparison_gated_by_default(self):
        q4_inlet = next(b for b in self.hansville.dataset.blowers if b.quarter == "Q4_2024" and b.port == "Blower Inlet")
        res = compute_hansville_scfm_mass_flow(
            self.hansville,
            self.matrix_default,
            (),
            q4_inlet.flow_rate_scfm,
            {"CH4": 0.024, "CO2": 0.153, "O2": 0.037, "N2": 0.786},
        )
        self.assertIsInstance(res, UnavailableResult)
        self.assertIsInstance(summarize_metered_scfm_by_date(self.hansville, self.matrix_default), UnavailableResult)

        # Unlock with explicit structured evidence and verify kg/s result + DERIVED class
        ev = (
            _ev(VerificationClaim.SCFM_STANDARD_CONDITIONS, {"p_std_pa": 101325.0, "t_std_k": 288.7056}),
            _ev(VerificationClaim.BALANCE_GAS_SPECIATION, {"species": ("N2",)}),
            _ev(VerificationClaim.DRY_WET_MOISTURE_BASIS, {"gas_basis": "dry", "moisture_basis": "dry analyzer"}),
            _ev(VerificationClaim.MOLECULAR_WEIGHT_BASIS, {"method": "ideal gas"}),
            _ev(VerificationClaim.ROUND_SYNCHRONIZATION, {"max_skew_seconds": 3600}),
        )
        matrix_unlocked = assess_capabilities(self.hansville, verified_evidence=ev)
        mass_qty = compute_hansville_scfm_mass_flow(
            self.hansville,
            matrix_unlocked,
            ev,
            q4_inlet.flow_rate_scfm,
            {"CH4": 0.024, "CO2": 0.153, "O2": 0.037, "N2": 0.786},
        )
        self.assertIsInstance(mass_qty, TrackedQuantity)
        self.assertEqual(mass_qty.data_class, DataClass.DERIVED)
        self.assertEqual(mass_qty.unit, "kg/s")
        self.assertGreater(mass_qty.value, 0.0)

        # Split Q3 dates (2024-09-25 vs 2024-09-30) must remain separate entries
        rounds = summarize_metered_scfm_by_date(self.hansville, matrix_unlocked)
        dates = {r.observation_date for r in rounds}
        self.assertIn("2024-09-25", dates)
        self.assertIn("2024-09-30", dates)
        for r in rounds:
            self.assertTrue(r.residual_allocation_forbidden)

    def test_round_inventory_without_timezone_does_not_unlock_comparison(self):
        evidence = (
            _ev(VerificationClaim.SCFM_STANDARD_CONDITIONS, {"p_std_pa": 101325.0, "t_std_k": 288.7}),
            _ev(VerificationClaim.ROUND_SYNCHRONIZATION, {"max_skew_seconds": 3600}),
        )
        matrix = assess_capabilities(self.hansville, verified_evidence=evidence)
        rounds = summarize_metered_scfm_by_date(self.hansville, matrix)
        self.assertTrue(rounds)
        for row in rounds:
            self.assertEqual(row.synchronization_status, "UNVERIFIED_TIMING")
            self.assertIsNone(row.blower_inlet_scfm)
            self.assertIsInstance(row.metered_scfm_sum, UnavailableResult)
        self.assertIsInstance(summarize_metered_scfm_by_date(
            self.hansville, matrix, verified_evidence=()), UnavailableResult)

    def test_hansville_wellhead_pressure_diagnostic_and_unmetered_unavailable(self):
        diags, calibrated = compute_wellhead_pressure_diagnostics(self.hansville, self.matrix_default)
        self.assertFalse(calibrated)
        self.assertEqual(len(diags), 84)
        # R-2 lacks static pressure -> UnavailableResult
        r2_diag = diags[1]
        self.assertIsInstance(r2_diag, UnavailableResult)
        # R-1 Q1 has -0.72 - (-1.66) = +0.94 inH2O
        r1_diag = diags[0]
        self.assertEqual(r1_diag.diagnostic_label, "OBSERVED_PRESSURE_DIAGNOSTIC")
        self.assertFalse(r1_diag.instrument_calibrated)
        self.assertAlmostEqual(r1_diag.static_minus_system_inh2o.value, 0.94, places=6)

    def test_component_sensitivity_and_hansville_network_solve_blocked(self):
        comp = GasComposition({"CH4": 0.45, "CO2": 0.35, "N2": 0.20}, basis_label="dry", data_class=DataClass.SIMULATED)
        props = compute_gas_properties(comp, 280.0, 100000.0)
        sens = simulate_component_hydraulic_sensitivity(
            diameter_m=0.15, length_m=50.0, mass_flow_kg_s=0.05, gas_props=props
        )
        self.assertEqual(sens.scope, "COMPONENT_SENSITIVITY_ONLY")
        self.assertEqual(sens.data_class, DataClass.SIMULATED)
        self.assertGreater(sens.pressure_drop_pa, 0.0)
        self.assertEqual(haaland_friction_factor(1000.0, 1e-4), 64.0 / 1000.0)

        # Calling network solver on Hansville PartialFacility must return UnavailableResult
        net_res = solve_surveyed_gas_network(
            self.hansville, props, fixed_pressures_pa={"BLOWER-COMP": 99000.0}
        )
        self.assertIsInstance(net_res, UnavailableResult)


class SurveyedGasNetworkSolverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.synthetic = build_synthetic_regression_facility()
        comp = GasComposition({"CH4": 0.45, "CO2": 0.35, "N2": 0.20}, basis_label="dry", data_class=DataClass.SIMULATED)
        cls.props = compute_gas_properties(comp, 280.0, 100000.0)

    def test_single_anchor_tree_flow_is_exact_and_tiny_sources_keep_direction(self):
        synthetic = build_synthetic_regression_facility()
        props = compute_gas_properties(
            GasComposition({"CH4": 0.5, "CO2": 0.5}, basis_label="dry", data_class=DataClass.SIMULATED),
            290.0, 101325.0,
        )
        for sources in ({"well-a": 0.02, "well-b": 0.03}, {"well-a": 1e-13, "well-b": 0.0}):
            sol = solve_surveyed_gas_network(
                synthetic, props, fixed_pressures_pa={"blower": 99000.0}, nodal_mass_sources_kg_s=sources
            )
            self.assertTrue(sol.converged)
            self.assertEqual(sol.edge_mass_flows_kg_s["branch-a"], sources["well-a"])
            self.assertEqual(sol.edge_mass_flows_kg_s["branch-b"], sources["well-b"])
            self.assertEqual(sol.edge_mass_flows_kg_s["header"], sources["well-a"] + sources["well-b"])
            newton_check = solve_surveyed_gas_network(
                synthetic, props, fixed_pressures_pa={"blower": 99000.0, "well-a": sol.node_pressures_pa["well-a"]},
                nodal_mass_sources_kg_s={"well-b": sources["well-b"]},
            )
            self.assertAlmostEqual(newton_check.edge_mass_flows_kg_s["branch-a"], sources["well-a"], delta=1e-10)

    def test_mass_conservation_signed_loss_and_branch_isolation(self):
        sol = solve_surveyed_gas_network(
            self.synthetic,
            self.props,
            fixed_pressures_pa={"blower": 99000.0},
            nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
        )
        self.assertTrue(sol.converged)
        self.assertLess(sol.max_mass_residual_kg_s, 1e-9)
        self.assertEqual(sol.disconnected_nodes, ())
        # Piezometric pressure (P + rho*g*z) strictly decreases along flow direction
        rho_g = self.props.density_kg_m3 * 9.80665
        self.assertGreater(sol.node_pressures_pa["well-a"] + rho_g * 1.0, sol.node_pressures_pa["join"] + rho_g * 1.0)
        self.assertGreater(sol.node_pressures_pa["join"] + rho_g * 1.0, sol.node_pressures_pa["blower"] + rho_g * 0.0)
        self.assertAlmostEqual(
            sol.edge_mass_flows_kg_s["branch-a"] + sol.edge_mass_flows_kg_s["branch-b"],
            sol.edge_mass_flows_kg_s["header"],
            places=9,
        )

        # Disconnected component (closed branch-a) handled cleanly without fake solution
        sol_closed = solve_surveyed_gas_network(
            self.synthetic,
            self.props,
            fixed_pressures_pa={"blower": 99000.0},
            nodal_mass_sources_kg_s={"well-b": 0.03},
            closed_pipes={"branch-a"},
        )
        self.assertTrue(sol_closed.converged)
        self.assertEqual(sol_closed.disconnected_nodes, ("well-a",))
        self.assertNotIn("branch-a", sol_closed.edge_mass_flows_kg_s)
        self.assertAlmostEqual(sol_closed.edge_mass_flows_kg_s["header"], 0.03, places=9)
