from phase4_support import Lab, DUTY, OWNER, sensor, plan, PIPE
from backend.phase4.streams import Playback
from backend.phase3.demo import reading
from dataclasses import replace
from unittest.mock import patch


class Streaming(Lab):
    def test_all_readings_pass_shared_pipeline_and_traceable_metadata(self):
        self.setup_stream()
        from backend.phase3.service import ingest
        with patch('backend.phase3.service.ingest', wraps=ingest) as actual:
            self.tick(0)
        self.assertEqual(actual.call_count, 16)
        self.assertEqual(len(self.s.observations), 16)
        for item in self.s.observations.values():
            linked = self.call('measurements/'+item.id)
            self.assertEqual(item.provenance, 'SIMULATED')
            self.assertEqual(linked['generation']['scenario'], 'LAB-cold-transition')
            self.assertEqual(linked['generation']['method'], 'piecewise-linear-v1')
            self.assertEqual(item.facility, self.s.site.id)
            self.assertTrue(item.calibration and item.basis and item.ingested_at and item.validation.usable)
            self.assertEqual(item.adapter, 'VIRTUAL')
        self.assertEqual(self.s.verify_audit_chain(), (True, None))
        self.assertEqual(next(iter(self.s.imports.values()))['accepted'], 16)

    def test_independent_schedules_loop_bounds_and_stream_history(self):
        self.setup_stream([sensor('flow', [.02, .025, .03])], key='a', samples=3)
        self.setup_stream([sensor('pressure', [-500, -450])], key='b', samples=2)
        self.tick(0, 'a')
        self.tick(0, 'b')
        self.control('pause', 'a')
        self.tick(60, 'a', status=409)
        self.assertEqual(self.tick(0, 'b')['state'], 'FINISHED')
        self.control('resume', 'a')
        self.tick(0, 'a')
        self.assertEqual(self.tick(60, 'a')['state'], 'FINISHED')
        self.assertEqual(len(self.call('streams/a/0/10')['items']), 3)
        self.control('restart', 'a')
        self.assertEqual(self.tick(60, 'a')['cycle'], 2)
        self.control('stop', 'a')
        self.tick(60, 'a', status=409)
        self.control('restart', 'b')
        self.control('cancel', 'b')
        self.tick(0, 'b', status=409)
        self.assertEqual(len(self.s.observations), 6)

    def test_speed_and_no_catchup_or_same_tick_duplicates(self):
        self.setup_stream([sensor('flow', [1, 2, 3]), sensor('pressure', [-50, -45], interval_s=120)])
        self.control('speed', speed=2)
        first = self.tick(0, key='key')
        self.assertEqual(self.tick(0, key='key', status=200), first)
        self.tick(0, status=409)
        self.assertEqual(self.tick(30)['transmitted'], 1)
        self.assertEqual(self.tick(200)['transmitted'], 2)
        self.assertEqual(len(self.s.observations), 5)

    def test_reproducible_values_and_identifiers(self):
        def script():
            self.setup_stream()
            self.tick(0)
            self.tick()
            return list(self.s.observations.values()), list(self.s.generated.values())
        a = script()
        self.open()
        self.assertEqual(a, script())

    def test_invalid_and_overlapping_streams_rejected_before_mutation(self):
        item = sensor('flow', [.01])
        for change in (dict(kind='bad'), dict(unit='SCFM'), dict(basis='wet'), dict(provenance='REAL'),
                       dict(points=[[1, 2]]), dict(interval_s=0), dict(uncertainty_si=-.1)):
            self.call('virtual', {'sensors':[dict(item, **change)]}, status=422)
        self.call('virtual', dict(sensors=[item]), OWNER, status=403)
        self.call('virtual', dict(sensors=[item, item]), status=409)
        self.assertFalse(self.s.sensors or self.s.timeline)
        self.setup_stream([item])
        self.call('streams', plan([item], 'second'))
        self.call('streams/second/start', dict(expected_version=1), status=409)
        self.call('streams/winter/pause', dict(expected_version=1), status=409)
        self.assertEqual(self.s.streams['winter']['state'], 'RUNNING')
        self.call('streams', plan([item], 'long', 257), status=422)
        self.call('virtual', dict(sensors=[item]*17), status=422)

    def test_background_player_is_bounded_and_cancellable(self):
        self.setup_stream([sensor('wall', [278, 277])])
        player = Playback(self.api, self.duty, cycles=1).start()
        player.thread.join(4)
        self.assertFalse(player.thread.is_alive())
        self.assertEqual(player.outcomes, [('winter', 201)])
        second = Playback(self.api, self.duty, cycles=4, period=30).start()
        with self.assertRaises(RuntimeError):
            Playback(self.api, self.duty).start()
        self.assertTrue(second.cancel())
        with self.assertRaises(ValueError):
            Playback(self.api, self.duty, cycles=1000)

    def test_blower_transition_is_discrete(self):
        self.setup_stream([sensor('blower_state', [1], asset='blower', points=[[0, 1], [2, 0]])])
        for delay in (0, 60, 60):
            self.tick(delay)
        history = self.call('history/blower/live/0/10')['items']
        self.assertEqual([h['value'] for h in history], [1, 1, 0])
        self.assertEqual(self.call('assessment/blower')['severity'], 'WATCH')
        self.call('virtual', dict(sensors=[sensor('blower_state', [.5], sid='bad')]), status=422)

    def test_ordinary_registered_input_remains_separate_from_lab_streams(self):
        from backend.phase4.storage import OperationsStore
        from backend.phase4.service import Phase4API
        from backend.phase4.diagnostics import Policy
        from backend.phase3.demo import channel
        store = OperationsStore(':memory:', self.s.site, self.s.graph, [channel('flow', asset=PIPE)],
                              policies={'flow':Policy('local', 'lab')}, clock=self.clock)
        self.addCleanup(store.close)
        api = Phase4API(store)
        _, a = store.sessions.issue(DUTY)
        data = dict(operation_id='rest', row=reading('flow', .02))
        self.assertEqual(api.v2(a, 'POST', api.base+'measurements', data).status_code, 201)
        self.assertEqual(next(iter(store.observations.values())).adapter, 'REST')
        self.assertFalse(store.generated)
        self.assertEqual(store.diagnostics['flow']['status'], 'HEALTHY')

    def test_finite_player_uses_utc_receipts_for_elapsed_time(self):
        from datetime import datetime, timezone
        self.open(clock=lambda: datetime.now(timezone.utc))
        self.setup_stream([sensor('wall', [278., 275.], interval_s=1)], samples=2)
        player = Playback(self.api, self.duty, cycles=24, period=.2).start()
        try:
            with self.s.changed:
                received = self.s.changed.wait_for(lambda:len(self.s.frames) == 2, timeout=5)
            self.assertTrue(received)
        finally:
            self.assertTrue(player.cancel())
        self.assertEqual(player.outcomes, [('winter', 201), ('winter', 201)])
        first, second = self.s.observations.values()
        self.assertGreater(second.time, first.time)
        self.assertEqual([first.value, second.value], [278., 275.])
        self.assertEqual(self.s.streams['winter']['state'], 'FINISHED')

    def test_impossible_fraction_quarantined_without_methane_delivery(self):
        self.setup_stream([sensor('methane', [.45]), sensor('flow', [.02])])
        self.call('streams/winter/fault', dict(expected_version=2, sensor='methane',
                  fault='implausible', value=.46), status=422)
        self.inject('implausible', 'methane', 1.01)
        self.tick(0)
        invalid = next(row for row in self.s.observations.values() if row.kind == 'methane')
        self.assertEqual(invalid.raw, 1.01)
        self.assertIn('IMPLAUSIBLE', invalid.validation.flags)
        self.assertFalse(invalid.validation.usable)
        self.assertFalse(self.call('assessment/'+PIPE)['derived'])
        self.assertEqual(self.call('measurements/'+invalid.id)['generation']['fault'], 'implausible')
        self.assertEqual(self.call('diagnostics/methane')['status'], 'SUSPECT')

    def test_ordinary_csv_mqtt_and_rest_feed_same_service_and_durable_registry(self):
        import json
        from unittest.mock import Mock
        from backend.phase3.demo import channel
        from backend.phase3.ingestion import CSVMapping, MQTTAdapter, REQUIRED
        from backend.phase4.storage import OperationsStore
        from backend.phase4.service import Phase4API
        from backend.phase4.diagnostics import Policy
        def build():
            store = OperationsStore(self.path, self.s.site, self.s.graph, [channel('flow', asset=PIPE)],
                                  policies={'flow':Policy('port', 'lab')}, clock=self.clock)
            self.addCleanup(store.close)
            return Phase4API(store)
        api = build()
        _, duty = api.store.sessions.issue(DUTY)
        broker = MQTTAdapter(api, Mock(), 'local', {'telemetry/demo':'flow'})
        self.assertTrue(broker.connect())
        row = reading('flow', .02)
        live = broker.receive(duty, 'telemetry/demo', json.dumps(row).encode())
        self.assertEqual(live.status_code, 201)
        self.assertEqual(api.store.diagnostics['flow']['status'], 'HEALTHY')
        self.assertEqual(api.store.observations[live.body['results'][0]['id']].adapter, 'MQTT')
        self.assertEqual(broker.receive(duty, 'telemetry/demo', json.dumps(row).encode()).status_code, 200)
        broker.disconnected()
        self.assertEqual(broker.live_connectivity, 'UNAVAILABLE')
        self.clock.advance(60)
        row = reading('flow', .004, self.clock())
        data = dict(operation_id='rest', row=row)
        rest = api.v2(duty, 'POST', api.base+'measurements', data)
        self.assertEqual(rest.body['results'][0]['status'], 'WATCH')
        self.assertEqual(len(api.store.cases), 1)
        mapping = CSVMapping({k:k for k in REQUIRED}, 'UTC_SECONDS')
        csv = ','.join(row)+'\n'+','.join(map(str, row.values()))+'\n'
        imported = api.import_csv(duty, 'import', 'december', mapping, csv)
        self.assertEqual(imported.status_code, 201)
        self.assertEqual(len(api.store.diagnostic_history), 2)
        api.store.close()
        api = build()
        self.assertEqual({r.adapter for r in api.store.observations.values()}, {'MQTT', 'CSV', 'REST'})
        self.assertTrue(all(r.provenance == 'SIMULATED' for r in api.store.observations.values()))
        self.assertEqual(len(api.store.history(PIPE, 'live')), 2)
        self.assertEqual(set(api.store.sensors), {'flow'})
        self.assertEqual(api.store.sensors['flow'].publisher, DUTY)
        self.assertEqual(len(api.store.cases), 1)
        self.assertEqual(len(api.store.generated), 0)
        self.assertTrue(api.store.verify_audit_chain()[0])

    def test_empty_field_configuration_is_not_a_demonstration_source(self):
        from backend.phase3.topology import Graph
        from backend.phase4.service import Phase4API
        from backend.phase4.storage import OperationsStore
        bare = replace(self.s.site, id='unconfigured', scope='FIELD')
        empty = Graph(bare.id, (), ())
        field = OperationsStore(':memory:', bare, empty, (), clock=self.clock)
        self.addCleanup(field.close)
        api = Phase4API(field)
        duty = field.sessions.issue(DUTY)[1]
        attempt = dict(operation_id='not-field', sensors=[sensor('flow', [.02])])
        denial = api.v2(duty, 'POST', api.base+'virtual', attempt)
        self.assertEqual((denial.status_code, denial.body['code']), (403, 'LAB_ONLY'))
        self.assertFalse(field.observations or field.virtual or field.timeline)
        snapshot = api.v2(duty, 'GET', api.base+'twin/network')
        self.assertEqual(snapshot.body['scope'], 'FIELD')
        self.assertEqual(snapshot.body['network_binding'], 'UNAVAILABLE')
        self.assertFalse(snapshot.body['observations'])
        with self.assertRaises(ValueError):
            OperationsStore(':memory:', replace(bare, id=self.s.site.id), self.s.graph, (), clock=self.clock)

    def test_pause_and_restart_do_not_mint_earlier_slots(self):
        self.setup_stream([sensor('flow', [.02, .03])], samples=2)
        self.tick(0)
        self.control('pause')
        self.control('resume')
        self.tick(0, status=409)
        self.tick(60)
        self.control('restart')
        self.tick(0, status=409)
        self.tick(60)
        self.assertEqual([r.value for r in self.s.observations.values()], [.02, .03, .02])
        self.assertTrue(all(r.validation.usable for r in self.s.observations.values()))
