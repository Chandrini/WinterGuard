from phase3_support import Lab, OWNER, DUTY, T0, channel, reading, forecast_config, batch
from dataclasses import replace
from unittest.mock import patch
from backend.phase3.model import Policy
from backend.phase3.demo import demonstrate
from backend.store import utc_text


CONFIRM = dict(operation_id='confirmed', expected_version=4, decision='HUMAN_CONFIRM_CLOSURE', safe=True)


class Operations(Lab):
    def test_monitoring_traces_signal_sources_without_diagnosis(self):
        case = self.alarm()
        risk = self.call('assessment/station', actor=self.owner)
        self.assertEqual(risk['severity'], 'WATCH')
        self.assertIn('instrument failure', risk['possible_causes'])
        self.assertIn('frozen condensate', risk['possible_causes'])
        self.assertGreaterEqual(len(risk['possible_causes']),9)
        self.assertNotIn('diagnosis',risk)
        derived = {v['kind']: v for v in risk['derived']}
        methane = derived['methane_delivery']
        self.assertAlmostEqual(methane['value'], .0016)
        self.assertEqual(methane['provenance'],'SIMULATED')
        self.assertEqual([self.s.observations[k].kind for k in methane['inputs']],['flow','methane'])
        self.assertEqual(derived['gas_absolute_pressure']['value'],99600.)
        self.assertEqual(self.s.cases[case].owner, OWNER)
        self.assertEqual(self.s.outbox[0]['recipients'],[OWNER])
        self.assertFalse(self.s.studies)
        self.assertEqual(self.call('sector/A',actor=self.owner)['assets']['station'],'WATCH')

    def test_composition_and_pressure_contradiction_withhold_derived(self):
        kinds = ('methane','oxygen','carbon_dioxide','flow','pressure','atmosphere','absolute_pressure')
        self.start(sensors=[channel(k) for k in kinds])
        rows = [reading(k, v) for k,v in zip(kinds,(.8,.2,.4,.01,-500,100000,90000))]
        self.call('batches',dict(operation_id='inputs',rows=rows))
        risk = self.call('assessment/station')
        self.assertEqual(len(risk['inconsistencies']),2)
        self.assertFalse(risk['derived'])
        self.assertIn('UNCERTAIN',risk['severity'])

    def test_sweep_detects_outage_not_duplicate_alerts(self):
        self.load('base')
        self.assertFalse(self.s.cases)
        self.clock.advance(91)
        self.assertEqual(self.call('sweep',dict(operation_id='schedule'))['active'],1)
        self.call('sweep',dict(operation_id='again'))
        self.assertEqual(len(self.s.outbox),1)
        self.assertEqual(self.call('assessment/station')['health']['flow'],'STALE')
        self.assertTrue(self.s.verify_audit_chain()[0])

    def test_assignment_fallback_reset_and_previous_owner(self):
        case = self.acknowledge()
        data = dict(operation_id='assign',expected_version=2,reason_ref='handoff',owner=DUTY)
        self.call(f'cases/{case}/reassign',data,actor=self.owner,status=403)
        self.call(f'cases/{case}/reassign',data)
        self.assertEqual(self.s.cases[case].state,'OPEN')
        ack = dict(operation_id='next',expected_version=3)
        self.call(f'cases/{case}/ack',ack,actor=self.owner,status=403)
        self.call(f'cases/{case}/ack',ack)
        self.assertEqual(self.s.cases[case].version,4)
        self.start()
        del self.s.roster['gas','A']
        fallback = self.alarm()
        self.assertEqual(self.s.cases[fallback].owner,DUTY)
        self.call('cases/'+fallback,actor=self.owner,status=403)

    def test_single_recovered_reading_inadequate_and_unsafe_escalates(self):
        case = self.acknowledge()
        self.clock.advance(60)
        row = self.load('one')['results'][0]
        inspection = dict(expected_version=2,operation_id='visit',reference='ref',safe=True,evidence=[row['id']])
        self.call(f'cases/{case}/inspect',inspection,actor=self.owner,status=409)
        self.assertEqual(self.s.cases[case].version,2)
        self.call(f'cases/{case}/inspect',dict(inspection,safe=False,evidence=[]),actor=self.owner)
        self.assertEqual(self.s.cases[case].state,'ACKNOWLEDGED')
        self.assertIn(DUTY,self.s.outbox[-1]['recipients'])

    def test_hold_gap_and_no_approved_policy(self):
        case = self.acknowledge()
        self.clock.advance(60)
        self.load('start')
        self.clock.advance(120)
        ref = self.load('end')['results'][0]['id']
        data = dict(expected_version=2,operation_id='i',reference='visit',safe=True,evidence=[ref])
        self.call(f'cases/{case}/inspect',data,actor=self.owner,status=409)
        self.start(policy=Policy('absent',5,10))
        case = self.acknowledge()
        self.call(f'cases/{case}/inspect',self.stabilize(),actor=self.owner,status=409)

    def test_final_confirmation_is_explicit_human_action_not_forecast(self):
        case = self.review()
        self.assertEqual(self.s.cases[case].state,'READY_FOR_REVIEW')
        endpoint = f'cases/{case}/confirm'
        _, device = self.s.sessions.issue(OWNER,is_human=False)
        for denied in (device,self.duty,self.other):
            self.call(endpoint,CONFIRM,actor=denied,status=403)
        self.call(endpoint,dict(CONFIRM,decision='auto'),actor=self.owner,status=403)
        self.call(endpoint,dict(CONFIRM,safe=False),actor=self.owner,status=403)
        self.call(endpoint,CONFIRM,actor=self.owner)
        self.assertEqual(self.s.cases[case].state,'CLOSED')
        self.assertTrue(self.s.cases[case].synthetic_fixture)
        self.assertTrue(self.s.verify_audit_chain()[0])
        self.assertEqual(self.s.actions[case,5]['subject'],OWNER)
        self.assertEqual(self.api.get_incident(self.owner,case).status_code,403)
        self.call(endpoint,CONFIRM,actor=self.owner,status=409)

    def test_new_bad_signal_or_stale_evidence_invalidates_approval(self):
        case = self.review()
        self.clock.advance(1)
        self.load('interruption',flow=None)
        self.assertEqual(self.s.cases[case].state,'ACKNOWLEDGED')
        self.assertIsNone(self.s.cases[case].review_snapshot)
        self.call(f'cases/{case}/confirm',CONFIRM,actor=self.owner,status=409)
        self.start()
        case = self.review()
        self.clock.advance(61)
        self.call(f'cases/{case}/confirm',CONFIRM,actor=self.owner,status=409)

    def test_component_gate_mask_and_conservative_energy_accounting(self):
        self.load('start')
        self.call('forecast',forecast_config(),status=403)
        self.weather()
        cold = self.study('forecast',forecast_config())
        self.assertEqual(cold['status'],'SIMULATED')
        self.assertGreater(cold['result']['ice_kg'],cold['baseline']['ice_kg'])
        self.assertTrue(all(row['provenance']=='SIMULATED' for row in cold['inputs']))
        removal = next(o['comparison'] for o in cold['alternatives'] if o['comparison'])
        self.assertAlmostEqual(removal['liquid_kg']+removal['ice_kg']+removal['removed_kg'],2.)
        self.assertAlmostEqual(removal['initial_enthalpy_j'] + removal['wall_heat_j'],
                               removal['end_enthalpy_j'] + removal['removed_enthalpy_j'],places=6)
        self.assertFalse(any(not p['human_approval_required'] for p in cold['alternatives']))
        self.assertEqual(cold['alternatives'][0]['option']['action'],'inspection')
        self.assertFalse(cold['alternatives'][-1]['feasible_for_comparison'])
        masked = self.study('forecast',forecast_config('sensor_loss'))
        self.assertIn('wall',masked['missing'])
        self.assertNotIn('result',masked)
        self.assertFalse(any(r['kind']=='wall' for r in masked['inputs']))
        self.api.post_weather(self.duty,dict(action='clear',event_id='exercise',at=utc_text(self.clock())))
        self.call('forecast',forecast_config('baseline'),status=403)

    def test_adverse_invalid_input_withholds_physics_even_when_old_data_good(self):
        self.load('ok')
        self.weather()
        self.clock.advance(1)
        self.write('bad',reading('wall', -5,self.clock()))
        with patch('backend.phase3.forecast.solve_pool_enthalpy_implicit') as solver:
            report = self.study('forecast',forecast_config())
            solver.assert_not_called()
        self.assertEqual(report['status'],'UNAVAILABLE')
        self.assertIn('wall',report['missing'])
        self.assertFalse(report['alternatives'])

    def test_freezing_thaw_and_bounds(self):
        self.load('ice',pool_temperature=273.15,ice_mass=.5)
        self.weather()
        thaw = self.study('forecast',forecast_config('thaw'))
        self.assertLess(thaw['result']['ice_kg'],.5)
        self.clock.advance(1)
        self.load('over', liquid_mass=12.)
        self.assertEqual(self.study('forecast',forecast_config('cold'))['status'],'UNAVAILABLE')

    def test_S0_to_S5_native_lab_only_engine(self):
        self.weather()
        scenarios = []
        for i in range(6):
            if i == 5:
                self.clock.advance(61)
            data = dict(forecast_config(f'S{i}',steps=2),asset='regression-network',parameter_version='phase2-ENG01-05')
            forecast = self.study('forecast',data)
            self.assertEqual(forecast['scope'],'SEPARATE_REGRESSION_NETWORK')
            self.assertEqual(len(forecast['residuals']),4)
            self.assertTrue(all(abs(r['energy_j']) <= 1e-6 for r in forecast['residuals']))
            scenarios.append(forecast)
        self.assertEqual(scenarios[0]['baseline'],scenarios[0]['disrupted'])
        self.assertGreater(scenarios[4]['disrupted']['well-a']['pressure_gauge_pa'],0)
        self.assertIsNone(scenarios[5]['disrupted']['branch-a']['wall_c'])
        self.assertTrue(all(x['baseline'] != x['disrupted'] for x in scenarios[1:]))

    def test_end_to_end_advisory_stops_at_review(self):
        report = demonstrate()
        self.assertEqual(report['state'],'READY_FOR_REVIEW')
        self.assertNotIn('V2_CONFIRM',report['audit_events'])
        self.assertEqual(report['pilot'],'UNAVAILABLE')
        self.assertTrue(report['audit_ok'])

    def test_earlier_excursion_in_a_batch_is_not_lost(self):
        self.load('first')
        self.clock.advance(30)
        excursion = reading('flow', .001, self.clock())
        self.clock.advance(30)
        payload = batch('pulse', self.clock())
        payload['rows'].append(excursion)
        job = self.call('batches', payload)
        self.assertEqual(len(job['incidents']), 1)
        case = job['incidents'][0]
        self.assertIn(job['results'][-1]['id'], self.s.actions[case,1]['detail']['inputs'])
        self.assertEqual(self.s.cases[case].state,'OPEN')
        self.assertEqual(self.call('assessment/station')['severity'],'NOMINAL')

    def test_safety_escalation_invalidates_resolution(self):
        key = self.review()
        payload = dict(operation_id='unsafe',reason_ref='access-denied',expected_version=4)
        self.call(f'cases/{key}/escalate',payload,actor=self.owner)
        self.assertEqual(self.s.cases[key].state,'OPEN')
        self.assertIsNone(self.s.cases[key].inspection_ref)
        self.assertIn(DUTY,self.s.outbox[-1]['recipients'])
        self.call(f'cases/{key}/confirm',CONFIRM,actor=self.owner,status=409)

    def test_common_horizon_refinement_and_no_invented_gain(self):
        self.load('start')
        self.weather()
        study = self.study('forecast',forecast_config())
        self.assertEqual([s['dt_s'] for s in study['refinement']['samples']],[30,60,120])
        self.assertEqual(study['refinement']['horizon_s'],240)
        option = next(o for o in study['alternatives'] if o['comparison'])
        self.assertLess(option['ice_reduction_proxy_kg'],0.)
        self.assertEqual(option['priority'],'NO_ICE_BENEFIT')
        self.assertEqual(option['risk_reduction'],'UNAVAILABLE')
        short = self.study('forecast',forecast_config('baseline',steps=1))
        self.assertEqual(short['refinement']['status'],'UNAVAILABLE')
