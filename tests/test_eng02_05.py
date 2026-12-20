"""Synthetic verification of ENG-02..05; no site calibration is asserted."""
import json
import math
import sys
import unittest
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import BackendAPI, LocalStore
from physics.condensate.film import FilmBoundary, SYNTHETIC_FILM, advance_film
from physics.data import DataClass, SourceCitation, UnavailableResult, not_available
from physics.gas import GasComposition
from physics.gas.scenario_composition import identified_dry_mix, independent_test_mix, raw_percentages
from physics.network.atmosphere import local_air_pressure, node_atmospheres
from physics.network.coupled import step_coupled
from physics.network.partial import (EvidenceKind, VerificationClaim, VerifiedEvidenceRecord, assess_capabilities,
                                    build_hansville_partial_facility, build_synthetic_regression_facility)
from physics.network.rejections import PhysicalStateRejected
from physics.thermal.radiation import RadiationBoundary
from simulation import ScenarioId, run_hansville_scenario, run_synthetic_coupled_scenario, assess_risk

FAC = build_synthetic_regression_facility()
GAS = GasComposition({'CH4': .45, 'CO2': .35, 'N2': .2}, basis_label='dry', data_class=DataClass.SIMULATED)
KW = dict(fixed_pressures_pa={'blower': 99000.}, nodal_mass_sources_kg_s={'well-a': .02, 'well-b': .03},
          source_gas_temp_k={'well-a': 295., 'well-b': 295.}, soil_temp_k=265., wind_m_s=4.,
          dt_s=60., ambient_temp_k=255., inlet_rh_fraction=.95)
FILMS = {p: SYNTHETIC_FILM for p in ('branch-b', 'header')}
S3 = ScenarioId.SCENARIO_3_ICE_RESTRICTION
S4 = ScenarioId.SCENARIO_4_BLOWER_FAILURE


class MovingFilmTests(unittest.TestCase):
    def cell(self, *, drop=1., wall=268., dt=10., rate=.001, prior=None, arrival=274.):
        return advance_film({'id_m': .2, 'profile_m': ((0., drop),(10., 0.))}, SYNTHETIC_FILM,
                            liquid=prior.mobile_kg if prior else 0., ice=prior.attached_ice_kg if prior else 0.,
                            initial_j=prior.stored_j if prior else 0., condensate=dt*rate, arrival_k=arrival,
                            wall_k=wall, dt=dt)

    def test_finite_residence_and_sensible_cooling(self):
        first = self.cell(arrival=283.15)
        self.assertGreater(first.temperature_k, 273.15)
        self.assertLess(first.temperature_k, 283.15)
        self.assertEqual(first.attached_ice_kg, 0.)
        self.assertGreater(first.residence_s, 0.)
        self.assertGreater(first.mobile_kg, first.drained_kg)
        self.assertLess(self.cell(drop=2.).residence_s, self.cell(drop=.5).residence_s)
        self.assertLess(self.cell(rate=.002).residence_s, self.cell(rate=.001).residence_s)
        with self.assertRaises(PhysicalStateRejected):
            self.cell(drop=0.)

    def test_cold_then_warm_inventory_and_enthalpy(self):
        state = None
        history = []
        for step in range(100):
            state = self.cell(wall=264. if step < 50 else 287., prior=state, rate=.0005 if step < 50 else 0.)
            history.append(state)
            self.assertAlmostEqual(state.undrained_mass_kg, state.mobile_kg + state.attached_ice_kg + state.drained_kg, delta=1e-13)
            self.assertAlmostEqual(state.stored_j - state.initial_j,
                                   state.incoming_j + 10.*state.wall_heat_w - state.discharged_j, delta=1e-8)
            if state.attached_ice_kg > 0 and state.mobile_kg > 0:
                self.assertAlmostEqual(state.temperature_k, 273.15)
        self.assertGreater(history[49].attached_ice_kg, 0.)
        self.assertEqual(history[-1].attached_ice_kg, 0.)
        self.assertEqual(self.cell(wall=278.).attached_ice_kg, 0.)
        self.assertEqual(self.cell(wall=248., rate=0.).attached_ice_kg, 0.)

    def test_refinement_at_equal_elapsed_time(self):
        def solve(dt):
            state = None
            for _ in range(int(600/dt)):
                state = self.cell(prior=state, dt=dt)
            return state.attached_ice_kg
        coarse, mid, fine = [solve(dt) for dt in (20, 10, 5)]
        self.assertGreater(min(coarse, mid, fine), 0.)
        self.assertLess(abs(mid-fine), abs(coarse-mid))

    def test_coupled_cold_wall_no_freezing_shortcut(self):
        state = None
        history = []
        for _ in range(15):
            result = step_coupled(FAC, GAS, state, **KW, film_boundaries=FILMS)
            self.assertTrue(result.converged, result.unavailable_reason)
            state = result.state
            film = state.condensate.moving_films['branch-b']
            history.append(film.attached_ice_kg)
            self.assertEqual(film.mobile_kg, state.freezing.liquid_mass_kg['branch-b'])
            self.assertAlmostEqual(film.wall_heat_w, state.thermal.pipe_pool_heat_w['branch-b'], delta=1e-9)
            self.assertTrue(result.conservation_diagnostics.passed)
        self.assertEqual(history[0], 0.)
        self.assertGreater(max(history), 0.)
        self.assertEqual(history[-1], 0.)
        snapshot = deepcopy(state)
        rejected = step_coupled(FAC, GAS, state, **KW, film_boundaries={})
        self.assertFalse(rejected.converged)
        self.assertIsNone(rejected.state)
        self.assertEqual(state, snapshot)


class RadiationTests(unittest.TestCase):
    def test_sign_limits_and_quartic_law(self):
        b = RadiationBoundary(.8, 250., 280., .4)
        self.assertLess(b.exchange(240., 1.), 0.)
        self.assertGreater(b.exchange(285., 1.), 0.)
        self.assertEqual(b.exchange(285., 0.), 0.)
        self.assertEqual(replace(b, emissivity=0.).exchange(240., 1.), 0.)
        expected = .8 * 5.670374419e-8 * 2 * (290.**4 - .4*250.**4 - .6*280.**4)
        self.assertAlmostEqual(b.exchange(290., 2.), expected, delta=1e-12)
        self.assertGreater(b.exchange(300., 1.)-b.exchange(290., 1.), b.exchange(290., 1.)-b.exchange(280., 1.))

    def test_exposed_skin_insulation_and_energy(self):
        boundary = RadiationBoundary(.9, 245., 255., .5)
        def one(b):
            res = step_coupled(FAC, GAS, None, **dict(KW,inlet_rh_fraction=0.,initial_wall_temp_k={'branch-a':295.}), radiation=b)
            self.assertTrue(res.converged, res.unavailable_reason)
            return res.state.thermal
        bare = one(boundary)
        insulated = one(replace(boundary, insulation_m=.05))
        for s in (bare, insulated):
            self.assertEqual(set(s.radiation_loss_w), {'branch-a'})
            self.assertLess(s.outer_surface_k['branch-a'], s.pipe_wall_temp_k['branch-a'])
            self.assertAlmostEqual(s.radiation_loss_w['branch-a'] + s.convection_loss_w['branch-a'],
                                   s.pipe_heat_loss_w['branch-a'], delta=1e-8)
        self.assertLess(insulated.exposed_heat_loss_w, bare.exposed_heat_loss_w)
        self.assertAlmostEqual(one(replace(boundary, emissivity=0.)).exposed_heat_loss_w,
                               one(None).exposed_heat_loss_w, delta=1e-8)


class AtmosphericTests(unittest.TestCase):
    def test_datum_and_measured_pressure(self):
        p = dict(reference_z_m=0., reference_pa=101325., air_temp_k=285.)
        self.assertEqual(local_air_pressure(0., **p), 101325.)
        self.assertLess(local_air_pressure(100., **p), local_air_pressure(50., **p))
        self.assertIsInstance(local_air_pressure(None, **p), UnavailableResult)
        self.assertEqual(local_air_pressure(None, **p, measured_pa=99900.), 99900.)
        with self.assertRaises(ValueError):
            local_air_pressure(4000., **p)
        refs = node_atmospheres(FAC, 285., 101325., station_pressures={'blower': 99000., 'join': 98500.})
        self.assertEqual(refs['join'], 98500.)
        self.assertEqual(refs['blower'], 99000.)
        self.assertLess(refs['well-b'], 99000.)

    def test_s4_independent_air_column_and_gauge_sign(self):
        s = run_synthetic_coupled_scenario(S4, steps=3)
        for node, dz in [('well-a',1.),('join',1.),('well-b',2.)]:
            obs = s.disrupted_observations[node]
            air_rho = 101325. / (287.05 * 268.)
            gauge = obs['pressure_abs_pa'] - (101325. - air_rho*9.80665*dz)
            self.assertAlmostEqual(obs['pressure_gauge_pa'], gauge, delta=.004)
            self.assertGreater(obs['pressure_gauge_pa'], 0.)
            self.assertGreater(101325.-obs['pressure_abs_pa'], 0.)
        self.assertTrue(any('Suction lost' in d for d in assess_risk(s).drivers))
        measured = run_synthetic_coupled_scenario(S4, steps=1, station_pressures_pa={'blower':100100.})
        self.assertEqual(measured.disrupted_observations['blower']['pressure_gauge_pa'], 0.)
        self.assertEqual(measured.disrupted_steps[-1].state.gas.node_pressures_pa['blower'], 100100.)


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.fac = build_hansville_partial_facility()
        self.row = next(b for b in self.fac.dataset.blowers if b.port == 'Blower Inlet' and b.quarter == 'Q4_2024')

    def synthetic_evidence_matrix(self, fac):
        # Isolated registry fixtures exercise the success path, not site verification.
        basis = [(VerificationClaim.BALANCE_GAS_SPECIATION, {'species': ('N2',)}),
                 (VerificationClaim.DRY_WET_MOISTURE_BASIS, {'gas_basis': 'dry','moisture_basis':'dry analyzer'}),
                 (VerificationClaim.MOLECULAR_WEIGHT_BASIS, {'method':'ideal gas'})]
        records = tuple(VerifiedEvidenceRecord(facility_id=fac.facility_id, dataset_scope=fac.dataset_scope,
                            claim=claim, evidence_kind=EvidenceKind.SOURCE_DOCUMENTED,
                            citation=SourceCitation('Laboratory calibration SOP-07', 'p. 1'), verified_basis=data)
                        for claim, data in basis)
        return assess_capabilities(fac, verified_evidence=records)

    def test_real_record_distinct_from_identified_gas(self):
        raw = raw_percentages(self.row)
        for qty in raw.values():
            self.assertEqual(qty.data_class, DataClass.REAL)
            self.assertEqual(qty.unit, '% vol')
            self.assertTrue(qty.citation.recorded_at)
        self.assertEqual(raw['unidentified_balance'].value, 78.6)
        self.assertNotIn('N2', raw)
        r = run_hansville_scenario(S3)
        self.assertIsInstance(r.simulated_sensitivity['dp_restricted_pa'], UnavailableResult)
        derived = run_hansville_scenario(S3, self.fac, self.synthetic_evidence_matrix(self.fac))
        mix = derived.simulated_sensitivity['mixture_context']['site_composition']
        self.assertEqual(mix.data_class, DataClass.DERIVED)
        self.assertAlmostEqual(mix.fractions['N2'], 1. - sum(mix.fractions[s] for s in ('CH4','CO2','O2')))
        self.assertGreater(derived.simulated_sensitivity['dp_restricted_pa'], 0.)

    def test_hypothetical_recipe_never_supplies_site_evidence(self):
        r = run_hansville_scenario(S3, hypothetical_dry_fractions={'CH4':.5,'N2':.5})
        context = r.simulated_sensitivity['mixture_context']
        self.assertEqual(context['component_mixture'].data_class, DataClass.SIMULATED)
        self.assertIsInstance(context['site_composition'], UnavailableResult)
        self.assertIn('assumption', context['basis'])
        for values in ({'CH4':.4}, {'CH4':1.1,'N2':-.1}, {'CH4':.9999,'N2':.001}, {'X':1.}):
            with self.assertRaises(ValueError):
                independent_test_mix(values)

    def test_missing_and_contradictory_observations(self):
        for qty, expected in [(not_available('vol_fraction'), 'unavailable'),
                              (replace(self.row.ch4_fraction, value=.99,raw_value='99'), 'invalid'),
                              (replace(self.row.ch4_fraction, value=.04), 'invalid')]:
            row = replace(self.row,ch4_fraction=qty)
            fac = replace(self.fac,dataset=replace(self.fac.dataset,blowers=tuple(row if r==self.row else r for r in self.fac.dataset.blowers)))
            matrix = self.synthetic_evidence_matrix(fac)
            if expected == 'invalid':
                with self.assertRaises(ValueError):
                    identified_dry_mix(fac,matrix,row)
            else:
                self.assertIsInstance(identified_dry_mix(fac,matrix,row),UnavailableResult)

    def test_backend_report_and_failed_run_transaction(self):
        api = BackendAPI(LocalStore(clock=lambda: datetime(2026,12,18,12,30,tzinfo=timezone.utc)))
        _, actor = api.store.sessions.issue('demo-duty')
        api.post_weather(actor,dict(event_id='eng-storm',action='declare',at='2026-12-18T12:00:00Z'))
        ran = api.post_simulation(actor,dict(target='hansville',scenario_id=S3.value,idempotency_key='verified-case'))
        report = json.loads(json.dumps(api.get_report(actor,ran.body['run_id']).body,allow_nan=False))
        self.assertEqual(report['real_data']['blower_inlet']['analyzer_percentages']['CO2']['data_class'], 'REAL')
        self.assertEqual(report['simulated_outputs']['dp_restricted_pa']['status'], 'UNAVAILABLE')
        case = run_synthetic_coupled_scenario(S3, steps=1)
        rejected = step_coupled(FAC,GAS,None,**KW,film_boundaries={})
        self.assertFalse(rejected.converged)
        with patch('backend.api.run_synthetic_coupled_scenario', return_value=replace(case,disrupted_steps=(rejected,))):
            resp = api.post_simulation(actor,dict(target='synthetic_regression',scenario_id=S3.value,idempotency_key='cannot-save'))
        self.assertEqual(resp.status_code,503)
        self.assertNotIn('cannot-save', api.store.sim_idempotency)
        self.assertEqual(len(api.store.reports),1)
        self.assertEqual(len(api.store.simulation_runs),1)
