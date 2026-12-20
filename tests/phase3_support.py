"""Explicitly synthetic registrations and disposable local workers only."""
from pathlib import Path
import sys
import unittest
from datetime import timedelta

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.phase3.demo import (laboratory, batch, reading, channel, forecast_config, DUTY, OWNER, OTHER,
                                 T0, VALUES, parameters)
from backend.store import utc_text


class Lab(unittest.TestCase):
    def setUp(self):
        self.start()

    def start(self, **kw):
        self.api, self.clock = laboratory(**kw)
        self.s = self.api.store
        self.token, self.duty = self.s.sessions.issue(DUTY)
        _, self.owner = self.s.sessions.issue(OWNER)
        _, self.other = self.s.sessions.issue(OTHER)

    def call(self, endpoint, data=None, *, actor=None, status=None):
        verb = 'GET' if data is None else 'POST'
        result = self.api.v2(actor or self.duty, verb, self.api.base + endpoint, data)
        self.assertEqual(result.status_code, status or (200 if data is None else 201), result.body)
        return result.body

    def write(self, label, row, **kwargs):
        return self.call('measurements', {'operation_id': label, 'row': row}, **kwargs)

    def load(self, label, **kw):
        return self.call('batches', batch(label, self.clock(), **kw))

    def weather(self):
        r = self.api.post_weather(self.duty, dict(event_id='exercise', action='declare', at=utc_text(self.clock())))
        self.assertEqual(r.status_code, 201)

    def study(self, name, data):
        result = self.call(name, data)
        return self.call('studies/' + result['study'])['report']

    def history(self, dataset, rows):
        return self.call('imports', dict(operation_id='import-' + dataset, dataset=dataset, rows=rows))

    def alarm(self):
        return self.load('anomaly', flow=.004)['incidents'][0]

    def acknowledge(self):
        case = self.alarm()
        self.call(f'cases/{case}/ack', dict(expected_version=1, operation_id='ack'), actor=self.owner)
        return case

    def stabilize(self):
        for i in range(3):
            self.clock.advance(60)
            ok = self.load('recovery' + str(i))
        return dict(operation_id='inspect', reference='exercise-ref', safe=True, expected_version=2,
                    evidence=[r['id'] for r in ok['results']])

    def review(self):
        case = self.acknowledge()
        self.call(f'cases/{case}/inspect', self.stabilize(), actor=self.owner)
        proposed = dict(operation_id='propose', expected_version=3, resolution='lab-only')
        self.call(f'cases/{case}/propose', proposed, actor=self.owner)
        return case
