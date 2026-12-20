from phase3_support import Lab, T0, batch, timedelta, utc_text, parameters, reading
from backend.phase3.pilot import event_score, readiness, backtest


class Pilot(Lab):
    def historical(self):
        times = [T0 + timedelta(seconds=60*i) for i in range(-4,1)]
        rows = []
        for i, at in enumerate(times):
            rows.extend([reading(kind, value, at) for kind,value in
                         [('flow', [.02,.002,.02,.02,.003][i]), ('pressure',-500.),
                          ('liquid_mass',2.), ('ice_mass',0.), ('pool_temperature',274.), ('wall',272.)]])
        self.history('winter',rows)
        return times

    def test_ordered_replay_delay_misses_and_false_positives(self):
        times = self.historical()
        labels = dict(source='LAB-events',sensor='flow',complete=True,events=[
            dict(start=utc_text(times[0]),end=utc_text(times[1])),
            dict(start=utc_text(times[2]),end=utc_text(times[3]))])
        args = dict(operation_id='back',asset='station',parameter_version='p1',dataset='winter',dt_s=60,labels=labels)
        result = self.study('backtest',args)
        self.assertEqual(result['detection']['delays_s'],[60.])
        self.assertEqual(result['detection']['missed'],[utc_text(times[2])])
        self.assertEqual(result['detection']['false_positives'],[utc_text(times[4])])
        self.assertEqual(result['mode'],'RETROSPECTIVE')
        self.assertEqual(result['ice_kg']['n'],4)
        self.assertEqual(result['ice_kg']['mae'],0.)
        self.assertFalse(self.s.cases or self.s.weather_episodes or self.s.outbox)
        again = self.study('backtest',dict(args,operation_id='back2'))
        self.assertEqual(result,again)
        self.assertTrue(self.s.verify_audit_chain()[0])

    def test_no_lookahead_no_labels_no_nearest_target_substitution(self):
        self.historical()
        report = backtest(self.s,'station','winter',parameters(),30)
        self.assertEqual(report['detection']['status'],'UNAVAILABLE')
        self.assertEqual(report['ice_kg']['status'],'UNAVAILABLE')
        for step in report['steps']:
            for ref in step['input_ids']:
                self.assertLessEqual(self.s.observations[ref].observed_at,step['at'])

    def test_incomplete_data_returns_gaps_not_estimates(self):
        self.history('short',[reading('flow',.005,T0-timedelta(seconds=100)),reading('flow',.001,T0)])
        result = backtest(self.s,'station','short',parameters(),60)
        for step in result['steps']:
            self.assertIn('wall',step['missing'])
            self.assertNotIn('prediction',step)
        self.assertEqual(result['ice_kg']['n'],0)
        with self.assertRaises(ValueError):
            backtest(self.s,'station','live',parameters(),60)

    def test_bad_event_coverage_is_not_negative_evidence(self):
        a,b = T0,T0+timedelta(seconds=60)
        for invalid in (None, [1], [{'start':utc_text(b),'end':utc_text(a)}]):
            with self.assertRaises(ValueError):
                event_score([],dict(source='test',sensor='flow',complete=True,events=invalid),a,b)
        self.assertEqual(event_score([a],None,a,b)['status'],'UNAVAILABLE')

    def test_event_score_requires_identified_sensor_and_coverage(self):
        times = self.historical()
        labels = dict(source='lab-events', complete=True, events=[])
        with self.assertRaises(ValueError):
            backtest(self.s,'station','winter',parameters(),60,labels)
        wall = backtest(self.s,'station','winter',parameters(),60,dict(labels,sensor='wall'))
        self.assertEqual(wall['detection_onsets'],[utc_text(times[0])])
        t = utc_text(times[0] + timedelta(seconds=30))
        no_sample = dict(labels, sensor='flow', events=[dict(start=t,end=t)])
        score = backtest(self.s,'station','winter',parameters(),60,no_sample)['detection']
        self.assertEqual(score['no_coverage'],[t])
        self.assertFalse(score['missed'])
        self.assertEqual(score['covered_events'],0)

    def test_matrix_and_explicit_not_ready(self):
        report = self.call('readiness')
        self.assertEqual(report,readiness())
        self.assertEqual(len(report['matrix']),11)
        self.assertEqual(report['requirements']['calibration']['status'],'UNAVAILABLE')
        self.assertTrue(all(row['field_evidence']=='UNAVAILABLE' for row in report['matrix']))
        self.assertTrue(report['advisory_only'])
        self.assertFalse(report['pilot_started'])
        self.assertEqual(report['status'],'UNAVAILABLE')
