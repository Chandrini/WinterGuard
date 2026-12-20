"""Integration regressions for ENG-01: test the interval that used to stall, not just its first step."""
from copy import deepcopy
from dataclasses import replace
from math import fsum
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from physics.data import DataClass
from physics.gas import GasComposition
from physics.network import coupled
from physics.network.partial import build_synthetic_regression_facility
from simulation import ScenarioId, run_synthetic_coupled_scenario


class WinterCouplingRegression(unittest.TestCase):
    formerly_stalled = {(255, .6): 8, (255, .95): 5, (260, .95): 9, (276, .95): 17}

    @classmethod
    def setUpClass(cls):
        cls.fac = build_synthetic_regression_facility()
        cls.gas = GasComposition({'CH4': .45, 'CO2': .35, 'N2': .20},
                                 basis_label='dry', data_class=DataClass.SIMULATED)

    def run_case(self, temperature, rh, dt, count):
        state = None
        net_heat = []
        net_water = []
        for step in range(count):
            res = coupled.step_coupled(
                self.fac, self.gas, state,
                fixed_pressures_pa={'blower': 99000.0},
                nodal_mass_sources_kg_s={'well-a': .02, 'well-b': .03},
                source_gas_temp_k={'well-a': 295.0, 'well-b': 295.0},
                ambient_temp_k=temperature, inlet_rh_fraction=rh,
                soil_temp_k=278.0, wind_m_s=4.0, dt_s=dt,
            )
            self.assertTrue(res.converged, (temperature, rh, step, res.unavailable_reason))
            state = res.state
            self.assertEqual(state.accepted_steps, step + 1)
            self.assertEqual(state.time_s, (step + 1) * dt)
            self.assertTrue(res.conservation_diagnostics.passed)
            c, f, t = state.condensate, state.freezing, state.thermal
            # Accumulate directly from the component fluxes, not the coordinator's residual.
            formed = fsum(c.pipe_condensation_kg_s.values()) * dt
            pumped = fsum(c.drain_pumped_out_kg.values())
            removed = fsum(c.pipe_other_removed_kg.values())
            net_water.append(formed - pumped - removed)
            water = fsum([*f.liquid_mass_kg.values(), *f.ice_mass_kg.values(), *c.drain_mass_kg.values()])
            self.assertAlmostEqual(water, fsum(net_water), delta=1e-11)
            self.assertAlmostEqual(.05, c.pipe_outlet_mass_flow_kg_s['header'] + formed / dt, delta=1e-12)
            net_heat.append(fsum([
                dt * fsum(t.pipe_gas_to_wall_heat_w.values()), -dt * fsum(t.pipe_heat_loss_w.values()),
                formed * coupled.WATER_LATENT_VAP_J_KG, fsum(f.pool_advected_in_j.values()),
                -fsum(f.pool_advected_out_j.values()),
            ]))
            stored = fsum([*t.wall_stored_energy_j.values(), *f.pool_enthalpy_j.values()])
            self.assertAlmostEqual(stored - state.initial_total_energy_j, fsum(net_heat), delta=1e-6)
        return state

    def test_original_four_stalls_and_ten_controls(self):
        for temperature in (250, 255, 260, 265, 270, 276, 282):
            for rh in (.6, .95):
                with self.subTest(ambient=temperature, rh=rh, old_failure=self.formerly_stalled.get((temperature, rh))):
                    self.run_case(temperature, rh, 60.0, 20)

    def test_timestep_refinement_and_deterministic_replay(self):
        states = [self.run_case(260, .95, dt, int(1200 / dt)) for dt in (30., 60., 120.)]
        fine, medium, coarse = [s.freezing.ice_mass_kg['branch-a'] for s in states]
        self.assertGreater(min(fine, medium, coarse), 0.0)
        self.assertLess(abs(fine - medium), abs(medium - coarse))
        self.assertEqual(states[1], self.run_case(260, .95, 60., 20))

    def test_unresolved_cycle_cannot_commit(self):
        state = self.run_case(260, .95, 60., 9)
        prior = deepcopy(state)
        thermal = coupled.step_surveyed_thermal

        def inconsistent_transfer(*args, **kwargs):
            result = thermal(*args, **kwargs)
            latent = dict(result.pipe_condensation_latent_w)
            latent['header'] += 1e-4  # 0.006 J per step, independent of the iteration history
            return replace(result, pipe_condensation_latent_w=latent)

        with patch.object(coupled, 'step_surveyed_thermal', side_effect=inconsistent_transfer):
            rejected = coupled.step_coupled(
                self.fac, self.gas, state, fixed_pressures_pa={'blower': 99000.},
                nodal_mass_sources_kg_s={'well-a': .02, 'well-b': .03},
                source_gas_temp_k={'well-a': 295., 'well-b': 295.},
                ambient_temp_k=260., inlet_rh_fraction=.95, soil_temp_k=278., wind_m_s=4., dt_s=60.,
            )
        self.assertEqual(rejected.status, 'UNAVAILABLE')
        self.assertFalse(rejected.converged)
        self.assertIsNone(rejected.state)
        self.assertIn('pipe:header:latent_heat_consistency', rejected.conservation_diagnostics.failed_checks)
        self.assertEqual(state, prior)

    def test_freezing_then_melting_preserves_latent_energy(self):
        state = None
        history = []
        for n in range(25):
            cold = n < 10
            result = coupled.step_coupled(
                self.fac, self.gas, state, fixed_pressures_pa={'blower': 99000.},
                nodal_mass_sources_kg_s={'well-a': .02, 'well-b': .03},
                source_gas_temp_k={'well-a': 265. if cold else 305., 'well-b': 265. if cold else 295.},
                ambient_temp_k=245. if cold else 298., soil_temp_k=276. if cold else 278.,
                wind_m_s=8., inlet_rh_fraction=0., dt_s=180.,
                initial_pipe_liquid_kg={'branch-a': 1.} if state is None else None,
                initial_pool_temp_k={'branch-a': 274.5} if state is None else None,
            )
            self.assertTrue(result.converged, result.unavailable_reason)
            state = result.state
            pool = state.freezing
            ice, liquid = pool.ice_mass_kg['branch-a'], pool.liquid_mass_kg['branch-a']
            history.append(ice)
            self.assertAlmostEqual(ice + liquid, 1., delta=1e-12)
            if 0. < ice < 1.:
                self.assertAlmostEqual(pool.pool_temp_k['branch-a'], 273.15, delta=1e-10)
                self.assertAlmostEqual(pool.pool_enthalpy_j['branch-a'],
                                       liquid * coupled.WATER_LATENT_FUSION_J_KG, delta=1e-7)
        self.assertTrue(any(0. < m < 1. for m in history[:10]))
        self.assertTrue(any(0. < m < 1. for m in history[10:]))
        self.assertEqual(history[9], 1.)
        self.assertEqual(history[-1], 0.)

    def test_all_scenario_pairs_finish_every_requested_step(self):
        for scenario in ScenarioId:
            with self.subTest(scenario=scenario):
                comparison = run_synthetic_coupled_scenario(scenario, steps=3)
                for series in (comparison.baseline_steps, comparison.disrupted_steps):
                    self.assertEqual(len(series), 3)
                    for index, result in enumerate(series, 1):
                        self.assertTrue(result.converged, result.unavailable_reason)
                        self.assertTrue(result.conservation_diagnostics.passed)
                        self.assertEqual(result.state.accepted_steps, index)
