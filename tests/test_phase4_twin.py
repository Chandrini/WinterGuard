from phase4_support import Lab, run_data, PIPE, sensor, DUTY, OWNER, OTHER, utc_text
from unittest.mock import patch
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from backend.phase4 import twin
from backend.phase4.service import Phase4API
from backend.phase4.storage import OperationsStore
from backend.phase3.topology import hansville_graph
from simulation import ScenarioId, run_synthetic_coupled_scenario


class ManagedTwin(Lab):
    def test_as_known_reconstruction_and_sector_visibility(self):
        self.setup_stream()
        self.tick(0)
        when = utc_text(self.clock())
        self.tick()
        past = self.call('snapshots', dict(target=PIPE, as_of=when))
        frozen = self.call('snapshots/'+past['snapshot'])
        self.assertEqual(frozen['observations']['wall']['value'], 276.)
        self.assertEqual(self.call('twin/'+PIPE)['observations']['wall']['value'], 274.)
        self.assertTrue(frozen['generated'])
        self.assertTrue(frozen['parameter_versions'])
        self.assertTrue(frozen['operating'][PIPE]['assessment']['derived'])
        self.call('twin/'+PIPE, who=OTHER, status=403)
        self.call('snapshots/'+past['snapshot'], who=OWNER, status=403)
        self.assertNotIn('topology', self.call('twin/'+PIPE, who=OWNER))
        self.weather()
        r = self.call('runs', run_data('cold', past['snapshot']))
        self.call('runs/'+r['id']+'/start', {'expected_version':1}, status=409)

    def test_gate_invalid_controls_and_prestart_cancellation(self):
        self.call('runs', run_data('S0'), status=403)
        self.assertFalse(self.s.snapshots)
        self.weather()
        for delta in (dict(steps=11), dict(dt_s=0), dict(pressure=0), dict(scenario='S6'), dict(initial='unknown')):
            self.call('runs', dict(run_data('S0'), **delta), status=422)
        item = self.call('runs', run_data('S0'))
        base = 'runs/'+item['id']
        self.call(base+'/cancel', dict(expected_version=1))
        self.call(base+'/start', dict(expected_version=2), status=409)
        self.assertEqual(self.call(base)['state'], 'CANCELLED')
        self.assertNotIn('result', self.call(base))

    def test_real_archive_no_substitution_or_virtual_publish(self):
        g = hansville_graph()
        policy = replace(self.s.site, id=g.facility, scope='ARCHIVE')
        self.s = OperationsStore(':memory:', policy, g, (), clock=self.clock)
        self.addCleanup(self.s.close)
        self.api = Phase4API(self.s)
        self.people[DUTY] = self.s.sessions.issue(DUTY)
        self.duty = self.people[DUTY][1]
        self.call('virtual', dict(sensors=[sensor('flow', [1.])]), status=403)
        self.weather()
        with patch('backend.phase4.twin.regression_scenario') as solver:
            reply = self.solve('S0')
            solver.assert_not_called()
        self.assertEqual(reply['state'], 'UNAVAILABLE')
        self.assertEqual(reply['result']['topology'], 'INCOMPLETE')
        self.assertEqual(self.call('reference')['field_fit'], 'UNAVAILABLE')

    def test_same_snapshot_trial_and_coupled_conservation(self):
        self.setup_stream()
        self.tick(0)
        self.weather()
        ref = self.call('snapshots', dict(target='network', as_of=None))['snapshot']
        a = self.solve('S0', ref)
        b = self.solve('S3', ref)
        report = b['result']
        self.assertEqual(report['station_pressures_pa'], {'blower':101325.})
        self.assertEqual(len(report['inputs']), 1)
        self.assertEqual(self.s.observations[report['inputs'][0]].kind, 'atmosphere')
        self.assertEqual(len(report['series']['trial']), 3)
        for branch in report['series'].values():
            for step in branch:
                evidence = step['conservation']
                self.assertTrue(step['converged'] and step['gas_converged'] and evidence['passed'])
                self.assertLessEqual(abs(evidence['water_kg']), evidence['water_limit_kg'])
                self.assertLessEqual(abs(evidence['gas_kg_s']), evidence['gas_limit_kg_s'])
                self.assertLessEqual(abs(evidence['energy_j']), evidence['energy_limit_j'])
                self.assertGreater(step['iterations'], 0)
        comparison = self.call('runs/'+a['id']+'/compare/'+b['id'])
        self.assertEqual(comparison['effect'], 'MORE_ICE')
        self.assertGreater(comparison['delta_ice_kg'], 0)
        self.assertLess(comparison['trial']['effective_area_m2'][PIPE], comparison['baseline']['effective_area_m2'][PIPE])

    def test_all_scenarios_and_masks_reuse_real_engine(self):
        self.setup_stream()
        self.tick(0)
        self.weather()
        tiers = []
        for i in range(6):
            if i == 5:
                self.clock.advance(61)
            report = self.solve('S'+str(i))['result']
            self.assertEqual(report['status'], 'SIMULATED')
            tiers.append(report['risk']['tier'])
            if i == 4:
                self.assertGreater(report['disrupted']['well-a']['pressure_gauge_pa'], 0)
            if i == 5:
                self.assertIsNone(report['disrupted'][PIPE]['wall_c'])
                self.assertIsNone(report['series']['trial'][-1]['wall_k'][PIPE])
        self.assertEqual(tiers, ['nominal', 'watch', 'watch', 'intervention', 'intervention', 'uncertain'])

    def test_component_inputs_missing_parameter_and_intervention_effect(self):
        self.setup_stream()
        self.tick(0)
        self.weather()
        self.assertEqual(self.solve('cold', parameter_version='absent')['state'], 'UNAVAILABLE')
        self.tick()
        self.tick()
        result = self.solve('cold')['result']
        self.assertEqual({r['kind'] for r in result['inputs']}, {'liquid_mass', 'ice_mass', 'pool_temperature', 'wall'})
        self.assertEqual(result['result']['ice_kg'], result['series'][-1]['trial']['ice_kg'])
        removed = next(o for o in result['alternatives'] if o['comparison'])
        self.assertEqual(removed['effect_on_modelled_ice'], 'MORE')
        self.assertLess(removed['ice_reduction_proxy_kg'], 0.)
        self.assertTrue(removed['human_approval_required'])
        self.inject('invalid', 'wall')
        self.tick()
        bad = self.solve('cold')['result']
        self.assertIn('wall', bad['missing'])
        self.assertNotIn('series', bad)

    def test_replay_frozen_after_new_measurements(self):
        self.setup_stream()
        self.tick(0)
        self.weather()
        base = self.solve('cold')
        self.tick()
        clone = self.call('runs/'+base['id']+'/replay', {'expected_version':3})
        rerun = self.launch(clone['id'])
        self.assertEqual(rerun['snapshot'], base['snapshot'])
        self.assertEqual(rerun['result_digest'], base['result_digest'])
        self.assertNotEqual(rerun['id'], base['id'])
        changed = self.solve('cold')
        self.call('runs/'+base['id']+'/compare/'+changed['id'], status=409)

    def test_failed_solver_conservation_and_exceptions_do_not_publish_state(self):
        self.weather()
        base = run_synthetic_coupled_scenario(list(ScenarioId)[0], steps=1)
        step = base.baseline_steps[0]
        bad = replace(step, conservation_diagnostics=replace(step.conservation_diagnostics, passed=False))
        with patch('backend.phase3.forecast.run_synthetic_coupled_scenario', return_value=replace(base, baseline_steps=(bad,))):
            r = self.solve('S0', steps=1)
            self.assertEqual(r['state'], 'UNAVAILABLE')
            self.assertNotIn('series', r['result'])
        with patch('backend.phase4.twin.physics', side_effect=ArithmeticError('internal trace')):
            failed = self.solve('S0')
        self.assertEqual(failed['state'], 'FAILED')
        self.assertNotIn('internal trace', str(failed))
        self.assertEqual(list(self.s.timeline.values())[-1]['type'], 'SIMULATION_FAILED')

    def test_in_progress_is_visible_and_cancel_discards_result(self):
        self.weather()
        job = self.call('runs', run_data('S0'))
        route = 'runs/'+job['id']
        entered, release = Event(), Event()
        real = twin.physics
        def compute(*args):
            entered.set()
            if not release.wait(4):
                raise TimeoutError('completion barrier')
            return real(*args)
        with patch('backend.phase4.twin.physics', side_effect=compute), ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.call, route+'/start', dict(expected_version=1))
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(self.call(route)['state'], 'RUNNING')
                self.call(route+'/cancel', dict(expected_version=2))
            finally:
                release.set()
            self.assertEqual(future.result()['state'], 'RUNNING')
        self.assertEqual(self.call(route)['state'], 'CANCELLED')
        self.assertNotIn('result', self.call(route))

    def test_no_channel_before_registration_and_calibration_expiry_before_start(self):
        earliest = utc_text(self.clock())
        self.clock.advance(1)
        self.setup_stream([sensor('atmosphere', [101325], asset='blower', calibration_s=30)])
        self.tick(0)
        old = self.call('snapshots', dict(target='network', as_of=earliest))
        self.assertFalse(self.call('snapshots/'+old['snapshot'])['sensors'])
        self.weather()
        receipt = self.call('runs', run_data('S4'))
        self.clock.advance(30)
        response = self.call('runs/'+receipt['id']+'/start', dict(expected_version=1), status=409)
        self.assertEqual(response['code'], 'REFRESH_SNAPSHOT')
        self.assertIn('atmosphere', self.call('twin/network')['holds'])
        self.assertEqual(self.solve('S4')['state'], 'UNAVAILABLE')

    def test_second_run_busy_after_permission_check(self):
        self.weather()
        item = self.call('runs', run_data('S0'))
        with self.s.runner:
            for actor, status in ((OTHER, 403), (DUTY, 409)):
                self.call('runs/'+item['id']+'/start', dict(expected_version=1), actor, status=status)
        self.assertEqual(self.s.runs[item['id']]['state'], 'PREPARED')
        self.assertEqual(self.launch(item['id'])['state'], 'COMPLETED')

    def test_quantitative_component_and_advisory_network_interventions_are_distinct(self):
        self.setup_stream()
        self.tick(0)
        self.tick()
        self.tick()
        self.weather()
        a = self.solve('cold')
        b = self.solve('S3')
        path = 'runs/'+a['id']+'/interventions'
        self.call(path, who=OWNER, status=403)
        report = self.call(path)
        self.assertEqual(report['approval'], 'NOT_GRANTED')
        option = next(o for o in report['options'] if o['comparison'])
        self.assertEqual(option['changed_inputs']['removed_kg'], 1.)
        self.assertGreater(option['comparison']['ice_kg'], report['baseline']['ice_kg'])
        self.assertEqual(option['effect'], 'MORE')
        self.assertGreater(option['changed_inputs']['removed_enthalpy_j'], 0.)
        network = self.call('runs/'+b['id']+'/interventions')
        self.assertTrue(network['options'] and all(o['comparison'] is None for o in network['options']))
        self.assertEqual(network['snapshot'], b['snapshot'])
        self.assertEqual(len(b['result']['input_evidence']), 1)
        self.assertEqual(b['result']['input_evidence'][0]['value'], 101280.)

    def test_incident_analysis_references_only_actual_shared_inputs(self):
        self.alert()
        self.weather()
        result = self.solve('cold')
        self.solve('S3')
        endpoint = self.case+'/analyses/0/5'
        links = self.call(endpoint, who=OWNER)['items']
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]['run'], result['id'])
        used = {r['id'] for r in result['result']['inputs']}
        self.assertTrue(used)
        self.assertEqual(set(links[0]['shared_inputs']), used)
        self.assertEqual(self.s.cases[self.case_id].state, 'ACKNOWLEDGED')
        self.call(endpoint, who=OTHER, status=403)
