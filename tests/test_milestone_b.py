"""Deterministic LAB-only transition, evidence and advisory acceptance tests."""
from phase4_support import Lab, DUTY, OWNER, WORKER, OTHER, PIPE, profiles, run_data
from simulation.engine import LabExperiment
from backend.phase4.advisory import CHECKS, heating_decision
from backend.phase3.monitoring import recovery


class Transition(Lab):
    def test_transition_is_not_initial_outage(self):
        self.weather()
        snap = self.call('snapshots', dict(target='network', as_of=None))['snapshot']
        steady = self.solve('S0', snap)
        outage = self.solve('S4', snap)
        job = self.solve(LabExperiment.SHUTDOWN.value, snap, target='network', parameter_version='phase2-ENG01-05')
        self.assertEqual(job['state'], 'COMPLETED')
        baseline = steady['result']['series']['trial']
        trial = job['result']['series']['trial']
        self.assertEqual(job['result']['series']['baseline'], baseline)
        self.assertEqual(trial[0], baseline[0])
        self.assertNotEqual(trial[0]['pressure_absolute_pa'], outage['result']['series']['trial'][0]['pressure_absolute_pa'])
        for i in (1, 2):
            self.assertTrue(trial[i]['conservation']['passed'])
            self.assertGreater(trial[i]['pressure_absolute_pa']['join'], baseline[i]['pressure_absolute_pa']['join'])
            self.assertEqual(trial[i]['flow_kg_s'][PIPE], baseline[i]['flow_kg_s'][PIPE])
            self.assertGreater(trial[i]['flow_kg_s']['header'], 0)
        self.assertNotEqual(trial[-1]['drain_kg'], baseline[-1]['drain_kg'])
        path = 'runs/'+steady['id']+'/compare/'+job['id']
        self.assertEqual(self.call(path)['trial'], trial[-1])
        self.call(path, who=OWNER, status=403)

    def test_requires_two_intervals_and_like_for_like_comparison(self):
        self.weather()
        config = dict(run_data('S0'), scenario=LabExperiment.SHUTDOWN.value)
        self.call('runs', dict(config, steps=1), status=422)
        baseline = self.solve('S0')
        other = self.solve('S0', baseline['snapshot'], steps=2)
        self.call('runs/'+baseline['id']+'/compare/'+other['id'], status=409)
        self.clock.advance(1)
        later = self.solve('S0')
        self.call('runs/'+baseline['id']+'/compare/'+later['id'], status=409)


class Advisory(Lab):
    def plan(self, scenario='S3'):
        self.setup_stream()
        self.tick(0)
        self.weather()
        run = self.solve(scenario)
        return 'runs/'+run['id']+'/interventions'

    def test_fresh_observation_expires_advice_but_not_stored_run(self):
        path = self.plan()
        before = self.call(path)
        self.assertEqual(before['advisory_status'], 'REVIEW_ONLY')
        self.assertEqual(before['heating']['status'], 'BOUNDS_UNAVAILABLE')
        options = [o['option'] for o in before['options']]
        self.assertFalse(next(o for o in options if o['action_id'] == 'targeted_pipe_heating')['feasible'])
        self.tick()
        after = self.call(path)
        self.assertIn('INPUTS_CHANGED', after['invalidation_reasons'])
        self.assertFalse(any(o['option']['feasible'] for o in after['options']))
        self.assertEqual(self.call(path.rsplit('/', 1)[0])['result']['alternatives']['options'], options)
        for actor in (OWNER, WORKER, OTHER):
            self.call(path, who=actor, status=403)

    def test_stale_plan_and_weather_clear(self):
        path = self.plan()
        self.clock.advance(91)
        stale = self.call(path)
        self.assertEqual(stale['advisory_status'], 'REPLAN_REQUIRED')
        self.assertEqual(stale['heating']['status'], 'HEATING_WITHHELD')
        self.s.active_weather_id = None
        self.assertIn('WEATHER_INACTIVE', self.call(path)['invalidation_reasons'])

    def test_sensor_mask_never_filled_with_model_temperature(self):
        self.assertEqual(self.call(self.plan('S5'))['heating']['status'], 'REQUIRED_INPUT_MISSING')

    def test_trusted_predicates_only_no_numeric_policy_assumed(self):
        checks = dict.fromkeys(CHECKS, True)
        outcome = heating_decision(False, False, verified_checks=checks)
        self.assertEqual(outcome['status'], 'HEATING_ALLOWED_WITHIN_BOUNDS')
        self.assertFalse(outcome['authorized'])
        for key in CHECKS:
            for value, code in [(False, 'HEATING_WITHHELD'), (None, 'BOUNDS_UNAVAILABLE'), (1, 'BOUNDS_UNAVAILABLE')]:
                decision = heating_decision(False, False, verified_checks={**checks, key:value})
                self.assertEqual(decision['status'], code)
        self.assertEqual(heating_decision(True, False, verified_checks=checks)['status'], 'REQUIRED_INPUT_MISSING')
        self.assertEqual(heating_decision(False, True, verified_checks=checks)['status'], 'HEATING_WITHHELD')


class RecoveryHolds(Lab):
    def held(self):
        incident = self.s.cases[self.case_id]
        self.assertIsNone(recovery(self.s, incident, self.clock()))
        self.assertNotIn(incident.state, ('READY_FOR_REVIEW', 'CLOSED'))

    def test_flow_return_without_wall_temperature(self):
        self.alert()
        self.inject('missing', 'wall')
        self.tick()
        data = self.call('assessment/'+PIPE)
        self.assertEqual(data['health']['flow'], 'VALID')
        self.assertIn('wall', data['missing'])
        self.held()

    def test_only_one_good_frame_cannot_recover(self):
        self.alert()
        self.tick()
        self.held()

    def test_clean_window_does_not_replace_inspection(self):
        self.alert()
        for _ in range(3):
            self.tick()
        self.assertIsNotNone(recovery(self.s, self.s.cases[self.case_id], self.clock()))
        self.call(self.case+'/propose', dict(expected_version=2, resolution='lab'), OWNER, status=409)
        self.assertEqual(self.s.cases[self.case_id].state, 'ACKNOWLEDGED')

    def test_old_window_does_not_count(self):
        self.inspect()
        self.clock.advance(91)
        self.held()

    def test_fresh_but_asynchronous(self):
        self.inspect()
        self.inject('drop', 'wall')
        self.tick()
        self.assertEqual(self.call('assessment/'+PIPE)['health']['wall'], 'VALID')
        self.held()

    def test_gas_conflict_even_with_restored_flow(self):
        self.inspect()
        self.inject('disagreement', 'oxygen', .45)
        self.tick()
        self.assertTrue(self.call('assessment/'+PIPE)['inconsistencies'])
        self.held()
