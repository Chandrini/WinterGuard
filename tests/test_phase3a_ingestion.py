from phase3_support import Lab, DUTY, OWNER, T0, channel, reading, timedelta
from dataclasses import replace, FrozenInstanceError
import json
from unittest.mock import Mock

from backend.phase3.model import CHANNELS
from backend.phase3.ingestion import CSVMapping, MQTTAdapter, Retention, REQUIRED


class Ingestion(Lab):
    def test_unit_bases_are_not_aliases(self):
        cases = [('temperature', 'degF', 32, 273.15), ('wind', 'km/h', 36, 10),
                 ('pressure', 'kPa', -2, -2000), ('oxygen', '%', 21, .21),
                 ('volume', 'L', 100, .1), ('level', 'mm', 20, .02), ('flow', 'm3/h', 360, .1)]
        for kind, unit, raw, expected in cases:
            self.assertAlmostEqual(CHANNELS[kind].normalize(raw, unit), expected)
        with self.assertRaises(ValueError):
            CHANNELS['flow'].normalize(1, 'SCFM')
        self.assertNotIn('leachate', CHANNELS)

    def test_all_channels_only_where_registered(self):
        self.start(sensors=[channel(k) for k in CHANNELS])
        rows = [reading(k, .1 if c.domain == 'fraction' else 1) for k, c in CHANNELS.items()]
        result = self.call('batches', dict(operation_id='all', rows=rows))
        self.assertEqual(result['accepted'], len(CHANNELS))
        self.assertEqual(self.call('assessment/control')['severity'], 'UNCERTAIN')

    def test_partial_report_suspicious_and_unusual(self):
        rows = [reading('flow', .006), reading('level', -1), reading('pressure', -1, unit='degF'),
                reading('methane', 1.1), reading('ice_mass', None, quality='OFFLINE'),
                reading('wall', 276, sensor='unknown'), {}, reading('atmosphere', 1, basis='altimeter')]
        job = self.call('batches', dict(operation_id='partial', rows=rows))
        self.assertEqual(job['accepted'], 1)
        self.assertEqual([r['flags'][0] for r in job['results']], ['UNUSUAL','IMPLAUSIBLE','INVALID_UNIT',
                         'IMPLAUSIBLE','MISSING','UNKNOWN_SENSOR','ROW_SHAPE','BASIS_MISMATCH'])
        self.assertEqual(len(self.s.observations), 6)
        self.assertTrue(self.s.observations[job['results'][0]['id']].validation.usable)
        self.assertIn('DEVICE_OFFLINE', job['results'][4]['flags'])
        self.assertEqual(len(self.call('imports/' + job['job'])['results']), 8)

    def test_normalization_bound_to_immutable_input(self):
        row = reading('wall', 0, unit='degC')
        ref = self.write('c', row)['results'][0]['id']
        row['value'] = 100
        item = self.s.observations[ref]
        self.assertEqual((item.raw, item.value, item.unit, item.provenance), (0, 273.15, 'K', 'SIMULATED'))
        with self.assertRaises(FrozenInstanceError):
            item.value = 66
        record = self.call('history/station/live/0/10')['items'][0]
        record['validation']['flags'].append('changed')
        self.assertNotIn('changed', item.validation.flags)

    def test_duplicate_conflict_and_explicit_version(self):
        row = reading('wall', 279)
        first = self.write('a', row)['results'][0]['id']
        self.assertEqual(self.write('b', row)['results'][0]['status'], 'DUPLICATE')
        self.assertEqual(self.write('c', dict(row, value=272))['results'][0]['flags'], ['EVENT_CONFLICT'])
        other = self.write('d', dict(row, event='other', value=273))['results'][0]
        self.assertIn('CONFLICT', other['flags'])
        self.assertEqual(self.call('assessment/station')['health']['wall'], 'QUARANTINED')
        fix = dict(row, event='revised', replaces=other['id'])
        updated = self.write('e', fix)['results'][0]
        self.assertEqual(self.s.observations[updated['id']].version, 3)
        self.assertEqual(self.s.observations[first].value, 279)
        self.assertEqual(self.write('f', dict(fix, event='again'))['results'][0]['flags'], ['REVISION_DENIED'])

    def test_late_future_missing_and_stale_do_not_rewind(self):
        self.write('now', reading('pressure', -600))
        for n, key in [(-30, 'OUT_OF_ORDER'), (-100, 'STALE'), (1, 'FUTURE'), (11, 'CLOCK_DRIFT')]:
            result = self.write(str(n), reading('pressure', -40, T0 + timedelta(seconds=n)))
            self.assertIn(key, result['results'][0]['flags'])
            if n < 0:
                self.assertEqual(self.call('assessment/station')['observed']['pressure']['value'], -600)
        self.assertEqual(self.call('assessment/station')['health']['pressure'], 'QUARANTINED')
        self.assertEqual(self.call('assessment/station')['health']['flow'], 'MISSING')

    def test_calibration_expiry_no_auto_substitution(self):
        wall = channel('wall')
        cal = replace(wall.calibration, expires='2026-12-18T12:00:01Z')
        self.start(sensors=[replace(wall, calibration=cal), replace(channel('level'), calibration=None)])
        self.write('t', reading('wall', 274))
        self.clock.advance(1)
        self.assertEqual(self.call('assessment/station')['health']['wall'], 'CALIBRATION_INVALID')
        self.assertIn('NO_CALIBRATION', self.write('l', reading('level', .08))['results'][0]['flags'])
        self.assertIn('CALIBRATION_INVALID', self.write('t1', reading('wall', 274, self.clock()))['results'][0]['flags'])

    def test_csv_mapping_partial_errors_utc_and_isolation(self):
        columns = {k: k.upper() for k in REQUIRED}
        mapping = CSVMapping(columns, 'ISO_OFFSET')
        header = 'SENSOR,EVENT,OBSERVED_AT,VALUE,UNIT,BASIS,QUALITY\n'
        data = header + ('flow,row1,2026-12-18T13:00:00+01:00,36,m3/h,dry_actual,GOOD\n'
                         'flow,row2,2026-12-18T13:01:00,bad,m3/h,dry_actual,GOOD\n'
                         'bad,row3,2026-12-18T13:00:00+01:00,1,Pa,absolute,GOOD\n')
        result = self.api.import_csv(self.duty, 'csv', 'season', mapping, data)
        self.assertEqual(result.status_code, 201)
        self.assertEqual([r['status'] for r in result.body['results']], ['VALID', 'REJECTED', 'REJECTED'])
        item = self.s.history('station', 'season')[0]
        self.assertEqual((item.time, item.adapter, item.value), (T0, 'CSV', .01))
        self.assertFalse(self.s.cases)
        self.assertFalse(self.s.history('station', 'live'))
        self.assertEqual(self.api.import_csv(self.duty, 'z', 's', mapping, 'wrong').status_code, 422)

    def test_mqtt_mock_identity_disconnect_and_replay(self):
        self.start(sensors=[channel('flow', publisher=OWNER)])
        broker = Mock()
        broker.connect.side_effect = [OSError(), None]
        topic = 'telemetry/bench/flow'
        adapter = MQTTAdapter(self.api, broker, 'offline', {topic: 'flow'})
        body = json.dumps(reading('flow', .02)).encode()
        self.assertFalse(adapter.connect())
        self.assertEqual(adapter.receive(self.owner, topic, body).status_code, 503)
        self.assertTrue(adapter.connect())
        self.assertEqual(adapter.receive(self.duty, topic, body).status_code, 403)
        self.assertEqual(adapter.receive(self.owner, topic, b'{').status_code, 422)
        self.assertEqual(adapter.receive(self.owner, topic + '2', body).status_code, 403)
        self.assertEqual(adapter.receive(self.owner, topic, body).status_code, 201)
        self.assertEqual(adapter.receive(self.owner, topic, body).status_code, 200)
        self.assertEqual(len(self.s.observations), 1)
        self.assertEqual(next(iter(self.s.observations.values())).adapter, 'MQTT')
        self.assertEqual(adapter.live_connectivity, 'UNAVAILABLE')
        adapter.disconnected()
        self.assertEqual(adapter.receive(self.owner, topic, body).status_code, 503)
        with self.assertRaises(ValueError):
            MQTTAdapter(self.api, broker, 'offline', {'telemetry/#': 'flow'})

    def test_explicit_mapping_rejects_claimed_source(self):
        row = dict(reading('level', 1), provenance='REAL')
        self.assertEqual(self.write('x', row)['results'][0]['status'], 'REJECTED')
        self.assertFalse(self.s.observations)
        with self.assertRaises(ValueError):
            self.start(sensors=[replace(channel('wall'), provenance='REAL')])

    def test_capacity_rolls_back_whole_batch(self):
        self.start(retention=Retention(measurements=1))
        rows = [reading('level', 1), reading('pressure', -10)]
        self.call('batches', dict(operation_id='o', rows=rows), status=507)
        self.assertFalse(self.s.observations or self.s.slots or self.s.events or self.s.imports or self.s.cases)

    def test_sensor_envelope_and_generated_lineage(self):
        lab = replace(channel('flow'),provenance='GENERATED',source='formula-v2',envelope=(-1,1))
        self.start(sensors=[lab])
        result = self.write('generated',reading('flow',72.,unit='m3/h'))['results'][0]
        item = self.s.observations[result['id']]
        self.assertEqual((item.value_provenance,item.source,item.value),('GENERATED','formula-v2',.02))
        self.assertEqual(item.normalized_from,item.id)
        self.clock.advance(1)
        rejected = self.write('large',reading('flow',2.,self.clock()))['results'][0]
        self.assertIn('OUTSIDE_INSTRUMENT_RANGE',rejected['flags'])
        self.assertEqual(rejected['status'],'QUARANTINED')

    def test_future_sample_is_retained_but_not_permanent_state(self):
        self.start(sensors=[channel('flow')])
        self.write('badtime',reading('flow',.02,T0+timedelta(days=365)))
        self.assertEqual(self.call('assessment/station')['health']['flow'],'QUARANTINED')
        self.clock.advance(1)
        result = self.write('new',reading('flow',.03,self.clock()))
        self.assertNotIn('OUT_OF_ORDER',result['results'][0]['flags'])
        self.assertEqual(self.call('assessment/station')['observed']['flow']['value'],.03)
        self.assertEqual(len(self.s.observations),2)
