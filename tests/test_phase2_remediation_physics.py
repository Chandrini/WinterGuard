"""Independent validation for the Phase 2 remediation (D1-D5, D3/D8, scenarios S3-S5, D9, D11).

Checks are recomputed by routes independent of the implementation where practical:
alternative saturation-pressure formula, brute-force sag integration, NIST reference
tables, and junction/system mass ledgers rebuilt from reported per-pipe quantities.
"""
import copy
from dataclasses import replace
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from physics.condensate.model import (  # noqa: E402
    humidity_ratio_kg_per_kg_dry,
    retention_pool_geometry,
    saturation_vapour_pressure_pa,
)
from physics.data import DataClass  # noqa: E402
from physics.gas import GasComposition, compute_gas_properties, solve_surveyed_gas_network  # noqa: E402
from physics.gas.properties import (  # noqa: E402
    SPECIES_PROPERTY_VALIDITY_K,
    _species_cp_molar,
    _species_k,
    _species_viscosity,
    mixture_validity_range_k,
)
from physics.network import facility as phase1_facility  # noqa: E402
from physics.network.coupled import step_coupled  # noqa: E402
from physics.network.geometry import liquid_area_m2  # noqa: E402
from physics.network.partial import (  # noqa: E402
    SyntheticRegressionFacility,
    _freeze_value,
    build_synthetic_regression_facility,
)
from physics.thermal.model import _dry_air_properties  # noqa: E402
from simulation import RiskOutcome, ScenarioId, assess_risk, run_hansville_scenario, run_synthetic_coupled_scenario  # noqa: E402

COMP = GasComposition({"CH4": 0.45, "CO2": 0.35, "N2": 0.20}, basis_label="dry", data_class=DataClass.SIMULATED)
BASE = dict(
    fixed_pressures_pa={"blower": 99000.0},
    nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
    source_gas_temp_k={"well-a": 295.0, "well-b": 295.0},
    ambient_temp_k=268.0, soil_temp_k=276.0, wind_m_s=4.0, inlet_rh_fraction=0.95, dt_s=60.0,
)
# NIST Chemistry WebBook isobaric data at 1 bar: T -> (viscosity uPa*s, conductivity W/m/K, cp J/mol/K)
NIST = {
    "N2": {200: (12.911, 0.018280, 29.230), 250: (15.499, 0.022251, 29.182), 300: (17.890, 0.025968, 29.171),
           350: (20.117, 0.029475, 29.198), 400: (22.208, 0.032806, 29.273)},
    "CH4": {200: (7.6973, 0.021648, 33.784), 250: (9.4709, 0.027647, 34.414), 300: (11.136, 0.034214, 35.869),
            350: (12.700, 0.041581, 38.025), 400: (14.176, 0.049779, 40.652)},
    "CO2": {220: (11.107, 0.010964, 34.357), 250: (12.581, 0.013051, 35.428), 280: (14.041, 0.015255, 36.673),
            310: (15.480, 0.017545, 37.940), 340: (16.894, 0.019897, 39.169), 370: (18.280, 0.022293, 40.340),
            400: (19.635, 0.024718, 41.446)},
    "O2": {200: (14.717, 0.018238, 29.266), 250: (17.795, 0.022463, 29.278), 300: (20.652, 0.026485, 29.435),
           350: (23.324, 0.030332, 29.728), 400: (25.839, 0.034028, 30.132)},
    "Ar": {200: (15.998, 0.012539, 20.918), 250: (19.481, 0.015277, 20.861), 300: (22.741, 0.017837, 20.834),
           350: (25.806, 0.020243, 20.819), 400: (28.704, 0.022516, 20.810)},
}


def loop_facility():
    raw = copy.deepcopy(phase1_facility.load())
    tie = copy.deepcopy(next(p for p in raw["pipes"] if p["id"] == "branch-b"))
    tie.update(id="tie", start="well-a", end="well-b", profile_m=[[0, 1], [15, 2]])
    raw["pipes"].append(tie)
    report = phase1_facility.validate(raw)
    return SyntheticRegressionFacility(facility_id="validation-loop", is_synthetic=True, data_class=DataClass.SIMULATED,
                                       connectivity_known=True, raw_facility=_freeze_value(raw),
                                       validation_report=_freeze_value(report))


def run_steps(fac, n, **kwargs):
    state = None
    results = []
    for _ in range(n):
        res = step_coupled(fac, COMP, state, **kwargs)
        assert res.converged, res.unavailable_reason
        results.append(res)
        state = res.state
    return results


class WholeStreamMassTests(unittest.TestCase):
    """D1: dry gas + vapour + condensate balances rebuilt from reported per-pipe quantities."""

    @classmethod
    def setUpClass(cls):
        cls.fac = build_synthetic_regression_facility()

    def _ledger(self, state, production):
        c = state.condensate
        flows = state.gas.edge_mass_flows_kg_s
        for pid in flows:
            self.assertAlmostEqual(c.pipe_inlet_mass_flow_kg_s[pid], abs(flows[pid]), delta=1e-15)
            self.assertAlmostEqual(c.pipe_inlet_mass_flow_kg_s[pid] - c.pipe_outlet_mass_flow_kg_s[pid],
                                   c.pipe_condensation_kg_s[pid], delta=1e-15)
            self.assertAlmostEqual(c.pipe_vapour_in_kg_s[pid] - c.pipe_vapour_out_kg_s[pid],
                                   c.pipe_condensation_kg_s[pid], delta=1e-15)
            self.assertGreaterEqual(c.pipe_vapour_out_kg_s[pid], 0.0)
        # Junction: header inlet equals the sum of branch outlets; dry gas is conserved.
        branch_out = c.pipe_outlet_mass_flow_kg_s["branch-a"] + c.pipe_outlet_mass_flow_kg_s["branch-b"]
        self.assertAlmostEqual(c.pipe_inlet_mass_flow_kg_s["header"], branch_out, delta=1e-12)
        self.assertAlmostEqual(c.pipe_dry_gas_kg_s["header"],
                               c.pipe_dry_gas_kg_s["branch-a"] + c.pipe_dry_gas_kg_s["branch-b"], delta=1e-12)
        mixed = (c.pipe_vapour_out_kg_s["branch-a"] + c.pipe_vapour_out_kg_s["branch-b"]) / (
            c.pipe_dry_gas_kg_s["branch-a"] + c.pipe_dry_gas_kg_s["branch-b"])
        self.assertAlmostEqual(c.pipe_vapour_in_kg_s["header"] / c.pipe_dry_gas_kg_s["header"], mixed, delta=1e-12)
        # System: production = delivery to the blower boundary + water removed from the gas phase.
        delivered = c.pipe_outlet_mass_flow_kg_s["header"]
        self.assertAlmostEqual(sum(production.values()), delivered + sum(c.pipe_condensation_kg_s.values()), delta=1e-12)

    def test_single_branch_multiple_branches_and_repeated_condensation(self):
        single = run_steps(self.fac, 3, **dict(BASE, nodal_mass_sources_kg_s={"well-a": 0.02}))
        for res in single:
            c = res.state.condensate
            self.assertGreater(c.pipe_condensation_kg_s["branch-a"], 0.0)
            self.assertAlmostEqual(c.pipe_inlet_mass_flow_kg_s["header"], c.pipe_outlet_mass_flow_kg_s["branch-a"], delta=1e-12)
        for res in run_steps(self.fac, 6, **BASE):
            self._ledger(res.state, BASE["nodal_mass_sources_kg_s"])
            self.assertLessEqual(res.conservation_diagnostics.gas_mass_residual_kg_s,
                                 res.conservation_diagnostics.gas_mass_tolerance_kg_s)
            self.assertNotIn("stream:mass_balance", res.conservation_diagnostics.failed_checks)

    def test_source_humidity_matches_independent_magnus_formula(self):
        res = run_steps(self.fac, 1, **dict(BASE, nodal_mass_sources_kg_s={"well-a": 0.02}))[0]
        c = res.state.condensate
        t_c = 295.0 - 273.15
        p_in = res.state.gas.node_pressures_pa["well-a"]
        psat_magnus = 610.94 * math.exp(17.625 * t_c / (t_c + 243.04))  # Alduchov & Eskridge (1996)
        m_dry = COMP_molar_mass()
        w_ref = (0.01801528 / m_dry) * (0.95 * psat_magnus) / (p_in - 0.95 * psat_magnus)
        w_model = c.pipe_vapour_in_kg_s["branch-a"] / c.pipe_dry_gas_kg_s["branch-a"]
        self.assertAlmostEqual(w_model / w_ref, 1.0, delta=5e-3)

    def test_condensate_removal_and_mixed_compositions(self):
        removal = dict(BASE, gravity_drain_kg_s_by_pipe={"branch-a": 1e-5},
                       pump_out_kg_s_by_drain={"trap-a": 5e-6}, pump_reported_on_by_drain={"trap-a": True})
        state = None
        for _ in range(8):
            res = step_coupled(self.fac, COMP, state, **removal)
            self.assertTrue(res.converged, res.unavailable_reason)
            state = res.state
            self._ledger(state, BASE["nodal_mass_sources_kg_s"])
        self.assertGreater(state.cumulative_drain_pumped_kg, 0.0)
        for fractions in ({"CH4": 0.6, "CO2": 0.4}, {"CH4": 0.05, "CO2": 0.1, "N2": 0.8, "O2": 0.05}):
            comp = GasComposition(fractions, basis_label="dry", data_class=DataClass.SIMULATED)
            res = step_coupled(self.fac, comp, None, **BASE)
            self.assertTrue(res.converged, res.unavailable_reason)
            self._ledger(res.state, BASE["nodal_mass_sources_kg_s"])

    def test_injected_vapour_leak_is_rejected(self):
        import physics.network.coupled as coupled_mod
        from unittest.mock import patch
        original = coupled_mod.step_surveyed_condensate

        def leak(*args, **kwargs):
            sol = original(*args, **kwargs)
            outlet = dict(sol.pipe_outlet_mass_flow_kg_s)
            outlet["branch-b"] -= 1e-7
            return replace(sol, pipe_outlet_mass_flow_kg_s=outlet)

        with patch.object(coupled_mod, "step_surveyed_condensate", side_effect=leak):
            res = step_coupled(self.fac, COMP, None, **BASE)
        self.assertFalse(res.converged)
        self.assertIn("stream:mass_balance", res.conservation_diagnostics.failed_checks)


def COMP_molar_mass():
    return compute_gas_properties(COMP, 295.0, 99000.0).molar_mass_kg_mol


class HydraulicRobustnessTests(unittest.TestCase):
    """D2: loops, multiple pressure boundaries, dead ends, genuine reverse flows, stopped blower."""

    @classmethod
    def setUpClass(cls):
        cls.fac = build_synthetic_regression_facility()
        cls.loop = loop_facility()
        cls.props = compute_gas_properties(COMP, 290.0, 99000.0)

    def test_dead_end_under_two_pressure_boundaries_is_exactly_zero(self):
        for p_well in (99000.0, 99000.001, 99010.0, 98990.0, 101000.0):
            res = step_coupled(self.fac, COMP, None, **dict(
                BASE, fixed_pressures_pa={"blower": 99000.0, "well-a": p_well}, nodal_mass_sources_kg_s={},
                source_gas_temp_k={"well-a": 295.0}))
            self.assertTrue(res.converged, res.unavailable_reason)
            self.assertEqual(res.state.gas.edge_mass_flows_kg_s["branch-b"], 0.0)
            self.assertIn("branch-b", res.state.gas.determinate_edges)

    def test_genuine_reverse_flow_is_preserved_not_clamped(self):
        # well-b sits 1 m above the junction, so it must be well below the blower pressure to draw gas in.
        sol = solve_surveyed_gas_network(self.fac, self.props, fixed_pressures_pa={"blower": 99000.0, "well-b": 98900.0},
                                         nodal_mass_sources_kg_s={"well-a": 0.0})
        self.assertTrue(sol.converged)
        self.assertLess(sol.edge_mass_flows_kg_s["branch-b"], -10 * sol.flow_resolution_kg_s)
        self.assertLess(sol.edge_mass_flows_kg_s["header"], 0.0)  # gas flows from the blower boundary to well-b
        res = step_coupled(self.fac, COMP, None, **dict(
            BASE, fixed_pressures_pa={"blower": 99000.0, "well-b": 98900.0}, nodal_mass_sources_kg_s={},
            source_gas_temp_k={"blower": 290.0}, inlet_rh_fraction=0.0))
        self.assertTrue(res.converged, res.unavailable_reason)
        self.assertLess(res.state.gas.edge_mass_flows_kg_s["branch-b"], 0.0)
        with self.assertRaises(ValueError):  # a real inflow still needs its boundary temperature
            step_coupled(self.fac, COMP, None, **dict(
                BASE, fixed_pressures_pa={"blower": 99000.0, "well-b": 98900.0}, nodal_mass_sources_kg_s={},
                source_gas_temp_k={"well-a": 290.0}, inlet_rh_fraction=0.0))

    def test_loop_mass_balance_small_flows_and_no_inflow(self):
        for sources in ({"well-a": 0.02, "well-b": 0.03}, {"well-a": 1e-9, "well-b": 0.0}):
            sol = solve_surveyed_gas_network(self.loop, self.props, fixed_pressures_pa={"blower": 99000.0},
                                             nodal_mass_sources_kg_s=sources)
            f = sol.edge_mass_flows_kg_s
            self.assertTrue(sol.converged)
            self.assertAlmostEqual(sources["well-a"] - f["branch-a"] - f["tie"], 0.0, delta=1e-11)
            self.assertAlmostEqual(sources["well-b"] - f["branch-b"] + f["tie"], 0.0, delta=1e-11)
            self.assertEqual(f["header"], sum(sources.values()))  # exact: determinate bridge
            self.assertGreater(f["branch-a"], 0.0)  # genuine 1e-9 kg/s flows are resolved, not zeroed
        idle = step_coupled(self.loop, COMP, None, **dict(BASE, nodal_mass_sources_kg_s={"well-a": 0.0, "well-b": 0.0}))
        self.assertTrue(idle.converged, idle.unavailable_reason)
        gas = idle.state.gas
        self.assertEqual(gas.edge_mass_flows_kg_s["header"], 0.0)
        for pid in gas.unresolved_edges:
            self.assertLessEqual(abs(gas.edge_mass_flows_kg_s[pid]), gas.flow_resolution_kg_s)
            self.assertEqual(idle.state.condensate.pipe_condensation_kg_s[pid], 0.0)

    def test_stopped_blower_on_tree_loop_and_two_boundaries(self):
        for fac in (self.fac, self.loop):
            vent = step_coupled(fac, COMP, None, **dict(BASE, fixed_pressures_pa={"blower": 101325.0}))
            self.assertTrue(vent.converged, vent.unavailable_reason)
            self.assertGreater(vent.state.gas.node_pressures_pa["well-a"], 101325.0 - 20.0)
            stopped = step_coupled(fac, COMP, None, **dict(BASE, fixed_pressures_pa={"blower": 101325.0},
                                                            nodal_mass_sources_kg_s={"well-a": 0.0, "well-b": 0.0}))
            self.assertTrue(stopped.converged, stopped.unavailable_reason)
            self.assertEqual(stopped.state.gas.edge_mass_flows_kg_s["header"], 0.0)
        two = step_coupled(self.fac, COMP, None, **dict(BASE, fixed_pressures_pa={"blower": 101325.0, "well-b": 101320.0},
                                                         nodal_mass_sources_kg_s={"well-a": 0.0},
                                                         source_gas_temp_k={"blower": 285.0, "well-a": 285.0, "well-b": 285.0}))
        self.assertTrue(two.converged, two.unavailable_reason)

    def test_isolated_production_returns_structured_unavailable(self):
        res = step_coupled(self.fac, COMP, None, **dict(BASE, closed_pipes=("branch-a",)))
        self.assertFalse(res.converged)
        self.assertEqual(res.status, "UNAVAILABLE")
        self.assertIsNone(res.state)


class CorrelationValidityTests(unittest.TestCase):
    """D3/D8: published ranges enforced; accuracy checked against reference data."""

    def test_buck_range_enforced_and_accuracy_vs_reference(self):
        refs = {-60.0: 1.08, -40.0: 12.84, -20.0: 103.26, -5.0: 401.76, 0.01: 611.66, 20.0: 2339.3, 50.0: 12352.0}
        for t_c, ref in refs.items():
            self.assertAlmostEqual(saturation_vapour_pressure_pa(t_c) / ref, 1.0, delta=2e-3)
        for t_c in (-80.0, 0.0, 50.0):
            saturation_vapour_pressure_pa(t_c)
        for t_c in (-80.01, 50.01, 99.0, -120.0):
            with self.assertRaises(ValueError):
                saturation_vapour_pressure_pa(t_c)
        self.assertEqual(humidity_ratio_kg_per_kg_dry(80.0, 101325.0, 0.0, 0.028), 0.0)
        with self.assertRaises(ValueError):
            humidity_ratio_kg_per_kg_dry(60.0, 101325.0, 0.5, 0.028)
        for bad in ((20.0, -1.0, 0.5), (20.0, 101325.0, 1.2), (20.0, 101325.0, -0.1)):
            with self.assertRaises(ValueError):
                humidity_ratio_kg_per_kg_dry(*bad, 0.028)

    def test_species_correlations_against_nist(self):
        for sp, table in NIST.items():
            for t_k, (mu_ref, k_ref, cp_ref) in table.items():
                self.assertAlmostEqual(_species_viscosity(sp, float(t_k)) * 1e6 / mu_ref, 1.0, delta=0.02, msg=(sp, t_k))
                self.assertAlmostEqual(_species_k(sp, float(t_k)) / k_ref, 1.0, delta=0.005, msg=(sp, t_k))
                # Ideal-gas cp vs real-gas 1 bar cp: allow the real-gas departure (<3 %).
                self.assertAlmostEqual(_species_cp_molar(sp, float(t_k)) / cp_ref, 1.0, delta=0.03, msg=(sp, t_k))

    def test_every_species_correlation_publishes_range_and_extrapolation_rejected(self):
        for sp, ranges in SPECIES_PROPERTY_VALIDITY_K.items():
            self.assertEqual(set(ranges), {"cp", "viscosity", "conductivity"})
            for lo, hi, source in ranges.values():
                self.assertLess(lo, hi)
                self.assertTrue(source)
        self.assertEqual(mixture_validity_range_k({"CH4": 1, "CO2": 1}), (220.0, 400.0))
        for t_k in (219.0, 401.0):
            with self.assertRaises(ValueError):
                compute_gas_properties(COMP, t_k, 1e5)
        compute_gas_properties(COMP, 220.0, 1e5)
        compute_gas_properties(GasComposition({"N2": 1.0}, basis_label="dry", data_class=DataClass.SIMULATED), 200.0, 1e5)

    def test_air_properties_against_incropera_and_no_clamping(self):
        table = {200.0: (7.590e-6, 0.0181, 0.737), 250.0: (11.44e-6, 0.0223, 0.720),
                 300.0: (15.89e-6, 0.0263, 0.707), 350.0: (20.92e-6, 0.0300, 0.700)}
        for t_k, (nu, k, pr) in table.items():
            got = _dry_air_properties(t_k)
            self.assertAlmostEqual(got[0] / nu, 1.0, delta=0.02)
            self.assertAlmostEqual(got[1] / k, 1.0, delta=0.03)
            self.assertAlmostEqual(got[2] / pr, 1.0, delta=0.03)
        for t_k in (199.0, 351.0):
            with self.assertRaises(ValueError):
                _dry_air_properties(t_k)


class PoolGeometryAndPumpTests(unittest.TestCase):
    """D4/D5: profile-derived retention capacity and structured over-discharge rejection."""

    @classmethod
    def setUpClass(cls):
        cls.fac = build_synthetic_regression_facility()
        cls.pipes = {p["id"]: p for p in cls.fac.raw_facility["pipes"]}

    def _brute_force_volume(self, pipe, level, n=20000):
        d = float(pipe["id_m"])
        total = 0.0
        pts = pipe["profile_m"]
        for (x1, z1), (x2, z2) in zip(pts, pts[1:]):
            length = math.hypot(x2 - x1, z2 - z1)
            cos_t = (x2 - x1) / length
            for i in range(n):
                s = (i + 0.5) / n
                depth = (level - (z1 + s * (z2 - z1))) * cos_t
                if depth > 0.0:
                    total += (math.pi * d * d / 4.0 if depth >= d else liquid_area_m2(d, depth)) * length / n
        return total

    def test_sag_volume_matches_brute_force_integration(self):
        pipe = self.pipes["branch-a"]
        for vol in (1e-4, 2e-3, 1.5e-2):
            geom = retention_pool_geometry(pipe, vol)
            level = 0.0 + geom["depth_m"] / max(4.0 / math.hypot(4.0, 1.0), 4.0 / math.hypot(4.0, 1.0))
            self.assertAlmostEqual(self._brute_force_volume(pipe, level) / vol, 1.0, delta=2e-3)
            self.assertGreater(geom["wetted_length_m"], 0.0)
            self.assertLessEqual(geom["wetted_length_m"], self.fac.validation_report["geometry"]["branch-a"]["length_m"])
            self.assertEqual(geom["basis"], "FACILITY_PROFILE_SAG")

    def test_capacity_sloping_pipe_and_override_labelled(self):
        cap = retention_pool_geometry(self.pipes["branch-a"], 1e-6)["capacity_m3"]
        ok = step_coupled(self.fac, COMP, None, **dict(BASE, inlet_rh_fraction=0.0, initial_pipe_liquid_kg={"branch-a": 0.9 * cap * 1000}))
        self.assertTrue(ok.converged, ok.unavailable_reason)
        over = step_coupled(self.fac, COMP, None, **dict(BASE, initial_pipe_liquid_kg={"branch-a": 1.05 * cap * 1000}))
        self.assertFalse(over.converged)
        self.assertEqual(over.rejection_details["code"], "COMPLETE_FLOW_AREA_BLOCKAGE")
        self.assertAlmostEqual(over.rejection_details["capacity_m3"], cap)
        sloping = step_coupled(self.fac, COMP, None, **dict(BASE, initial_pipe_liquid_kg={"branch-b": 0.5}))
        self.assertEqual(sloping.rejection_details["code"], "LIQUID_IN_PIPE_WITHOUT_LOW_POINT")
        self.assertIsNone(sloping.state)
        humid = step_coupled(self.fac, COMP, None, **BASE).state.condensate
        self.assertEqual(humid.pipe_liquid_mass_kg["branch-b"], 0.0)
        self.assertGreater(humid.pipe_free_drained_kg["branch-b"], 0.0)
        self.assertEqual(humid.pipe_free_drain_node["branch-b"], "join")
        override = step_coupled(self.fac, COMP, None, **dict(BASE, pool_length_m_by_pipe={"branch-a": 1.0}))
        self.assertEqual(override.state.condensate.pipe_pool_geometry_basis["branch-a"], "HYPOTHETICAL_POOL_LENGTH_OVERRIDE")

    def test_freezing_expansion_cannot_exceed_capacity(self):
        from physics.network.rejections import PhysicalStateRejected
        pipe = self.pipes["branch-a"]
        cap = retention_pool_geometry(pipe, 1e-6)["capacity_m3"]
        liquid_kg = 0.98 * cap * 1000.0
        retention_pool_geometry(pipe, liquid_kg / 1000.0)  # liquid alone fits
        with self.assertRaises(PhysicalStateRejected) as ctx:
            retention_pool_geometry(pipe, liquid_kg / 917.0)  # same mass as ice (~9 % expansion) does not
        self.assertEqual(ctx.exception.code, "COMPLETE_FLOW_AREA_BLOCKAGE")
        # Coupled: the approach to blockage never commits an over-capacity state.
        state = None
        for _ in range(40):
            res = step_coupled(self.fac, COMP, state, **dict(BASE, inlet_rh_fraction=0.0, ambient_temp_k=240.0, wind_m_s=12.0,
                                                              initial_pipe_liquid_kg={"branch-a": liquid_kg} if state is None else None,
                                                              initial_pool_temp_k={"branch-a": 273.15} if state is None else None,
                                                              dt_s=600.0))
            if not res.converged:
                self.assertIsNone(res.state)
                self.assertEqual(res.status, "UNAVAILABLE")
                break
            vol = (res.state.freezing.liquid_mass_kg["branch-a"] / 1000.0
                   + res.state.freezing.ice_mass_kg["branch-a"] / 917.0)
            self.assertLess(vol, cap)
            state = res.state
        else:
            self.fail("approach to blockage should end in an uncommitted interval")

    def test_pump_boundary_and_over_discharge(self):
        kwargs = dict(BASE, inlet_rh_fraction=0.0, initial_drain_mass_kg={"trap-a": 0.6})
        exact = step_coupled(self.fac, COMP, None, **dict(kwargs, pump_out_kg_s_by_drain={"trap-a": 0.01}))
        self.assertTrue(exact.converged, exact.unavailable_reason)
        self.assertEqual(exact.state.condensate.drain_mass_kg["trap-a"], 0.0)
        over = step_coupled(self.fac, COMP, None, **dict(kwargs, pump_out_kg_s_by_drain={"trap-a": 0.0101}))
        self.assertFalse(over.converged)
        self.assertIsNone(over.state)
        details = over.rejection_details
        self.assertEqual(details["code"], "PUMP_DISCHARGE_EXCEEDS_INVENTORY")
        self.assertAlmostEqual(details["requested_discharge_kg"], 0.606)
        self.assertAlmostEqual(details["available_inventory_kg"], 0.6)
        self.assertIn("exceeds available inventory", over.unavailable_reason.reason)


class ScenarioAndRiskTests(unittest.TestCase):
    """S3/S4/S5 behaviour and D9 uncertainty-aware risk; D11 data-driven tank figures."""

    def test_s3_is_physically_derived_ice_restriction(self):
        comp = run_synthetic_coupled_scenario(ScenarioId.SCENARIO_3_ICE_RESTRICTION, steps=3)
        state = comp.disrupted_steps[-1].state
        self.assertEqual(comp.hypothetical_inputs["restriction_basis"], "RETAINED_LIQUID_AND_ICE_IN_PROFILE_SAG")
        self.assertGreater(sum(state.freezing.ice_mass_kg.values()), 0.0)
        self.assertLess(state.freezing.effective_flow_area_m2["branch-a"], 0.7 * math.pi * 0.2 ** 2 / 4)
        self.assertGreater(comp.pressure_deltas_pa["well-a"], 0.0)
        self.assertNotIn("pipe_k_minor", comp.hypothetical_inputs)

    def test_s5_masks_measurement_without_fabrication(self):
        comp = run_synthetic_coupled_scenario(ScenarioId.SCENARIO_5_TEMP_SENSOR_FAILURE, steps=2)
        b, d = comp.baseline_steps[-1].state, comp.disrupted_steps[-1].state
        self.assertEqual(b.thermal.pipe_wall_temp_k, d.thermal.pipe_wall_temp_k)  # physics unchanged
        self.assertIsNotNone(comp.baseline_observations["branch-a"]["wall_c"])
        self.assertIsNone(comp.disrupted_observations["branch-a"]["wall_c"])
        self.assertEqual(comp.disrupted_observations["branch-a"]["missing"], ["wall_c"])
        risk = assess_risk(comp)
        self.assertEqual(risk.outcome, RiskOutcome.UNCERTAIN_DATA_HOLD)
        self.assertIn("targeted_pipe_heating", risk.withheld_actions)
        self.assertIn("wall_temperature:branch-a", risk.evidence_coverage["unevaluable_criteria"])
        baseline_only = replace(comp, disrupted_observations=comp.baseline_observations, masked_measurements=())
        self.assertEqual(assess_risk(baseline_only).outcome, RiskOutcome.MONITOR_NOMINAL)
        degraded = copy.deepcopy(comp.baseline_observations)
        degraded["well-b"]["pressure_abs_pa"] = None
        self.assertEqual(assess_risk(replace(comp, disrupted_observations=degraded)).outcome, RiskOutcome.UNCERTAIN_DATA_HOLD)

    def test_risk_ignores_insignificant_changes_and_flags_significant_ones(self):
        s1 = assess_risk(run_synthetic_coupled_scenario(ScenarioId.SCENARIO_1_CONDENSATE_ACCUMULATION, steps=2))
        self.assertFalse(any(d.startswith("Suction margin") for d in s1.drivers))
        for crit in s1.criteria:
            if crit.criterion_id.startswith("suction:"):
                self.assertEqual(crit.status, "CLEAR")
        s4 = assess_risk(run_synthetic_coupled_scenario(ScenarioId.SCENARIO_4_BLOWER_FAILURE, steps=2))
        self.assertEqual(s4.tier, "intervention")
        s0 = assess_risk(run_synthetic_coupled_scenario(ScenarioId.SCENARIO_0_NORMAL_WINTER_BASELINE, steps=2))
        self.assertEqual(s0.tier, "nominal")
        self.assertFalse(s0.evidence_coverage["comprehensive_assessment"])
        comp = run_synthetic_coupled_scenario(ScenarioId.SCENARIO_2_EXTREME_COLD, steps=1)
        failed = replace(comp, disrupted_steps=(replace(comp.disrupted_steps[-1], converged=False),))
        self.assertEqual(assess_risk(failed).outcome, RiskOutcome.UNCERTAIN_DATA_HOLD)

    def test_hansville_risk_depends_on_values_not_only_scenario_id(self):
        slow = run_hansville_scenario(ScenarioId.SCENARIO_1_CONDENSATE_ACCUMULATION,
                                      hypothetical_params={"hypothetical_tank_rate_gal_day": 5.0})
        fast = run_hansville_scenario(ScenarioId.SCENARIO_1_CONDENSATE_ACCUMULATION)
        self.assertEqual(assess_risk(slow).outcome, RiskOutcome.MONITOR_NOMINAL)
        self.assertEqual(assess_risk(fast).outcome, RiskOutcome.ELEVATED_COMPONENT_WATCH)
        mild = run_hansville_scenario(ScenarioId.SCENARIO_2_EXTREME_COLD, hypothetical_params={"hypothetical_ambient_c": 5.0})
        self.assertEqual(assess_risk(mild).outcome, RiskOutcome.MONITOR_NOMINAL)
        base = assess_risk(run_hansville_scenario(ScenarioId.SCENARIO_0_NORMAL_WINTER_BASELINE))
        self.assertEqual(base.outcome, RiskOutcome.MONITOR_NOMINAL)
        self.assertFalse(base.evidence_coverage["comprehensive_assessment"])
        self.assertGreaterEqual(len(base.evidence_coverage["unavailable_capabilities"]), 6)

    def test_d11_tank_figures_come_from_reference_record(self):
        sens = run_hansville_scenario(ScenarioId.SCENARIO_1_CONDENSATE_ACCUMULATION).simulated_sensitivity
        self.assertAlmostEqual(sens["tank_capacity_gal_from_record"], 2000.0, places=6)
        self.assertAlmostEqual(sens["tank_remaining_gal_from_record"], 1100.0, places=6)
        self.assertAlmostEqual(sens["simulated_days_to_tank_capacity"], 1100.0 / 15.0, places=6)
        s3 = run_hansville_scenario(ScenarioId.SCENARIO_3_ICE_RESTRICTION).simulated_sensitivity
        self.assertEqual(s3["scenario_basis"], "IMPOSED_HYPOTHETICAL_HYDRAULIC_RESTRICTION")
        self.assertTrue(s3["not_an_ice_simulation"])


if __name__ == "__main__":
    unittest.main()
