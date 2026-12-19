from phase4_support import Lab, sensor, PIPE, timedelta
from backend.phase3.demo import reading


class RemoteStatus(Lab):
    def status(self, sid='flow'):
        return self.call('diagnostics/'+sid)

    def test_communication_loss_evidence_distinct_from_stale_reading(self):
        self.setup_stream([sensor('flow', [.02])])
        self.assertEqual(self.status()['status'], 'UNKNOWN')
        self.tick(0)
        first = self.status()
        self.inject('drop')
        self.assertEqual(self.tick(100)['transmitted'], 0)
        self.assertEqual(self.status()['status'], 'STALE')
        self.tick()
        loss = self.status()
        self.assertEqual(loss['status'], 'FAILED')
        self.assertIn('COMMUNICATION_TIMEOUT', loss['reasons'])
        self.assertEqual(loss['last_communication'], first['last_communication'])
        self.assertEqual(loss['last_valid'], first['last_valid'])
        self.assertEqual(len(self.s.observations), 1)
        self.assertTrue(any(e['type'] == 'SENSOR_STALE' for e in self.s.timeline.values()))

    def test_recovery_requires_fresh_distinct_reports_not_repeated_sweeps(self):
        self.setup_stream([sensor('flow', [.02])])
        self.tick(0)
        self.inject('drop')
        self.tick(200)
        self.inject('clear')
        self.tick()
        for _ in range(3):
            self.call('sweep', {})
        self.assertEqual(self.status()['status'], 'SUSPECT')
        self.tick()
        self.assertEqual(self.status()['status'], 'SUSPECT')
        self.tick()
        self.assertEqual(self.status()['status'], 'HEALTHY')
        self.assertIn('RECOVERY_VERIFIED', self.status()['reasons'])
        self.assertIn('FAILED', [r['status'] for r in self.call('diagnostics/flow/0/20')['items']])

    def test_missing_invalid_stale_and_calibration_expiry(self):
        for fault, flag in [('missing', 'MISSING'), ('invalid', 'INVALID_UNIT'), ('stale', 'STALE')]:
            self.open()
            self.setup_stream([sensor('flow', [.02])])
            self.inject(fault)
            self.tick(0)
            r = next(iter(self.s.observations.values()))
            self.assertIn(flag, r.validation.flags)
            self.assertFalse(r.validation.usable)
            self.assertNotEqual(self.status()['status'], 'HEALTHY')
            self.assertTrue(any(e['type'] == 'MEASUREMENT_REJECTED' for e in self.s.timeline.values()))
        self.open()
        self.setup_stream([sensor('flow', [.02], calibration_s=60)])
        self.tick(0)
        self.tick()
        self.assertIn('CALIBRATION_INVALID', self.status()['reasons'])
        self.assertEqual(self.status()['status'], 'UNAVAILABLE')

    def test_stuck_policy_sample_window_resolution_and_true_stability(self):
        diag = dict(expected_variation=True, resolution=.0001, minimum=4, window_s=180)
        self.setup_stream([sensor('flow', [.02, .025, .03, .04], diagnostics=diag), sensor('wall', [276.])])
        self.tick(0)
        self.inject('stuck')
        self.tick()
        self.tick()
        self.assertEqual(self.status()['status'], 'HEALTHY')
        self.tick()
        self.assertEqual(self.status()['reasons'], ['STUCK_PATTERN'])
        self.assertEqual(self.status('wall')['status'], 'HEALTHY')
        self.assertFalse(self.call('assessment/'+PIPE)['derived'])
        self.assertEqual(len(self.status()['evidence']), 4)

    def test_sudden_change_suspected_never_proves_damage(self):
        self.setup_stream([sensor('flow', [.02], diagnostics={'jump_per_s':.0001})])
        self.tick(0)
        self.inject('jump', value=.04)
        self.tick()
        self.assertIn('RAPID_CHANGE', self.status()['reasons'])
        self.assertEqual(self.status()['status'], 'SUSPECT')
        self.assertIn('No assertion', self.status()['uncertainty'])
        self.assertEqual(self.call('history/'+PIPE+'/live/0/10')['items'][-1]['raw'], .04)

    def test_redundant_canonical_units_symmetric_disagreement(self):
        self.setup_stream([sensor('flow', [.02]), sensor('flow', [72.], unit='m3/h', sid='second')])
        self.tick(0)
        self.assertEqual(self.status()['status'], 'HEALTHY')
        self.inject('disagreement', 'second', 100.)
        self.tick()
        for sid in ('flow', 'second'):
            self.assertEqual(self.status(sid)['reasons'], ['PEER_DISAGREEMENT'])
            self.assertEqual(len(self.status(sid)['peers']), 2)
        self.call('virtual', dict(sensors=[sensor('flow', [.02], sid='third', role='elsewhere')]), status=422)

    def test_owner_cannot_spoof_publisher_or_calibration(self):
        self.setup_stream([sensor('flow', [.02])])
        self.call('measurements', {'row':reading('flow', .9)}, who='demo-gas-A', status=403)
        self.assertFalse(self.s.observations)
        self.call('virtual', dict(sensors=[sensor('methane', [1.5])]), status=422)

    def test_duplicate_handling_and_out_of_order_evidence(self):
        self.setup_stream([sensor('flow', [.02])])
        self.tick(0)
        original = next(iter(self.s.observations.values()))
        duplicate = reading('flow', .02, self.clock(), event=original.event)
        reply = self.call('measurements', dict(row=duplicate))
        self.assertEqual(reply['results'][0]['status'], 'DUPLICATE')
        self.assertEqual(len(self.s.observations), 1)
        self.assertIn('DUPLICATE_IGNORED', self.status()['arrival_flags'])
        self.tick()
        late = reading('flow', .034, self.clock()-timedelta(seconds=30))
        self.call('measurements', dict(row=late))
        self.assertIn('OUT_OF_ORDER', self.status()['arrival_flags'])
        self.assertEqual(self.status()['status'], 'SUSPECT')

    def test_no_first_contact_and_silence_without_sweep_require_new_stability(self):
        self.setup_stream([sensor('flow', [.02])])
        self.inject('drop')
        self.tick(0)
        self.tick(155)
        status = self.status()
        self.assertEqual(status['status'], 'FAILED')
        self.assertIn('NO_INITIAL_COMMUNICATION', status['reasons'])
        self.assertIsNone(status['last_communication'])
        self.inject('clear')
        for delay in (60, 60, 60):
            self.tick(delay)
        self.assertEqual(self.status()['status'], 'HEALTHY')
        self.clock.advance(180)
        self.assertEqual(self.status()['status'], 'FAILED')
        view = self.call('twin/'+PIPE)
        self.assertEqual(view['holds'], ['flow'])
        self.assertIn('COMMUNICATION_TIMEOUT', view['diagnostics']['flow']['reasons'])
        self.tick(0)
        self.assertIn('UNOBSERVED_GAP', self.status()['reasons'])
        self.tick()
        self.assertEqual(self.status()['status'], 'SUSPECT')
        self.tick()
        self.assertEqual(self.status()['status'], 'HEALTHY')

    def test_stale_reading_is_not_silence_and_future_quarantine_is_not_permanent(self):
        self.setup_stream([sensor('flow', [.02])])
        self.inject('stale')
        self.tick(0)
        self.assertEqual(self.status()['status'], 'STALE')
        self.assertIsNotNone(self.status()['last_communication'])
        self.inject('clear')
        future = reading('flow', .021, self.clock()+timedelta(hours=1), event='bad-clock')
        self.call('measurements', dict(row=future))
        self.assertEqual(self.status()['status'], 'SUSPECT')
        for _ in range(3):
            self.tick()
        self.assertEqual(self.status()['status'], 'HEALTHY')
        self.assertEqual(self.call('twin/'+PIPE)['observations']['flow']['value'], .02)

    def test_unaligned_peers_are_not_compared_as_disagreement(self):
        self.setup_stream([sensor('flow', [.02]), sensor('flow', [.04], sid='other', interval_s=120)])
        self.tick(0)
        self.tick()
        self.assertEqual(self.status()['reasons'], ['UNALIGNED_PEERS'])
        self.assertEqual(self.status('other')['status'], 'UNKNOWN')
        self.assertFalse(self.call('assessment/'+PIPE)['derived'])
