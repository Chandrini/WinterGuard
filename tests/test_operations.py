import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from physics.network.operations import Demo, config

T0, T1, T2 = [f'2026-01-01T00:0{i}:00Z' for i in range(3)]
GAS = 'header-pressure_gauge_pa'
OWNER = 'demo-gas-A'
FLAGS = dict(safe=True, stable=True, fresh=True, consistent=True)


class Operations(unittest.TestCase):
    def setUp(self):
        self.d = Demo()

    def alarm(self):
        return self.d.ingest(GAS, T0, -100, simulated_alarm=True)

    def prepare(self):
        key = self.alarm()
        self.d.acknowledge(key, OWNER)
        for name, value in [('pressure_gauge_pa', -200), ('wall_c', 0),
                            ('pool_depth_m', 0), ('dry_flow_actual_m3h', 1)]:
            self.d.ingest('header-'+name, T1, value)
        return key

    def test_delta(self):
        self.d.ingest(GAS, T0, -200)
        self.d.ingest(GAS, T1, -80)
        self.assertEqual(self.d.history[-1]['rate_per_s'], 2)
        self.assertEqual(self.d.outbox, [])
        self.assertIsNone(self.d.active)

    def test_shared(self):
        key = self.alarm()
        self.assertEqual(self.d.outbox[0]['recipients'], [OWNER, 'demo-gas-B'])
        self.assertEqual(self.d.incidents[key]['owner'], OWNER)

    def test_missing_route(self):
        self.d.ingest('branch-b-wall_c', T0, None)
        self.assertEqual(self.d.outbox[0]['recipients'], ['demo-thermal-B'])
        self.assertEqual(self.d.outbox[0]['reason'], 'MISSING')

    def test_zero_is_observed(self):
        self.d.ingest('sensor-pool_depth_m', T0, 0)
        self.assertFalse(self.d.outbox)

    def test_fallback(self):
        c = config()
        staff = c['operator_roles']['assignments']
        staff.remove(next(x for x in staff if x['subject'] == OWNER))
        self.d = Demo(c)
        self.assertEqual(self.d.incidents[self.alarm()]['owner'], 'demo-duty')

    def test_replay(self):
        self.alarm()
        self.assertIsNone(self.alarm())
        self.assertEqual(len(self.d.outbox), 1)
        with self.assertRaises(ValueError):
            self.d.ingest(GAS, T0, -110)

    def test_unknown_and_invalid(self):
        for sensor, value in [('absent', 1), (GAS, True), (GAS, float('nan')),
                              ('trap-a-pump_running', 0), ('sensor-methane_dry_fraction', 1.1)]:
            with self.assertRaises(ValueError):
                self.d.ingest(sensor, T1, value)
        self.assertFalse(self.d.history)

    def test_late(self):
        self.d.ingest(GAS, T1, 0)
        with self.assertRaises(ValueError):
            self.alarm()

    def test_roles(self):
        key = self.alarm()
        for actor in (None, 'demo-gas-B', 'demo-thermal-A', 'demo-duty'):
            with self.assertRaises(PermissionError):
                self.d.acknowledge(key, actor)

    def test_no_weather_by_reading(self):
        self.d.ingest('header-air_c', T0, -40, simulated_alarm=True)
        self.assertEqual(self.d.outbox[0]['owner'], 'demo-environment-A')
        with self.assertRaises(PermissionError):
            self.d.scenario('winter_pump_loss')

    def test_declaration(self):
        with self.assertRaises(PermissionError):
            self.d.weather(OWNER, 'w', 'declare', T0)
        self.assertTrue(self.d.weather('demo-duty', 'w', 'declare', T0))
        self.assertFalse(self.d.weather('demo-duty', 'w', 'declare', T0))
        self.assertFalse(self.d.scenario('winter_pump_loss')['forecast_available'])
        self.assertEqual(len(self.d.episodes), 1)

    def test_clear(self):
        self.d.weather('demo-duty', 'w', 'declare', T0)
        key = self.d.ingest('trap-a-pump_running', T1, False, simulated_alarm=True)
        self.d.weather('demo-duty', 'w', 'clear', T2)
        self.assertEqual(self.d.incidents[key]['state'], 'OPEN')
        self.assertEqual(self.d.incidents[key]['owner'], 'demo-mechanical-A')
        with self.assertRaises(PermissionError):
            self.d.scenario('winter_pump_loss')

    def test_false_recovery(self):
        key = self.alarm()
        self.d.acknowledge(key, OWNER)
        self.d.ingest(GAS, T1, -200)
        with self.assertRaises(ValueError):
            self.d.review(key, OWNER, 'test', T1, **FLAGS)

    def test_review_requirements(self):
        key = self.prepare()
        for field in FLAGS:
            with self.assertRaises(ValueError):
                self.d.review(key, OWNER, 'test', T1, **{**FLAGS, field:False})
        with self.assertRaises(ValueError):
            self.d.review(key, OWNER, '', T1, **FLAGS)
        with self.assertRaises(PermissionError):
            self.d.review(key, 'demo-gas-B', 'test', T1, **FLAGS)
        with self.assertRaises(ValueError):
            self.d.review(key, OWNER, 'test', T2, **FLAGS)

    def test_review_pending_and_invalidated(self):
        key = self.prepare()
        self.d.review(key, OWNER, 'test', T1, **FLAGS)
        self.assertEqual(self.d.incidents[key]['state'], 'READY_FOR_REVIEW')
        self.d.ingest('header-wall_c', T2, None)
        self.assertEqual(self.d.incidents[key]['state'], 'ACKNOWLEDGED')

    def test_wrong_owner_config(self):
        c = config()
        c['asset_registry']['header']['lead'] = 'B'
        with self.assertRaises(ValueError):
            Demo(c)

    def test_no_autoclose_config(self):
        c = config()
        c['recovery_rules']['automatic_closure'] = True
        with self.assertRaises(ValueError):
            Demo(c)

    def test_conflicting_support_signal(self):
        key = self.prepare()
        self.d.ingest('header-methane_dry_fraction', T1, None)
        with self.assertRaises(ValueError):
            self.d.review(key, OWNER, 'test', T1, **FLAGS)

    def test_no_overlap(self):
        self.d.weather('demo-duty', 'storm', 'declare', T0)
        with self.assertRaises(ValueError):
            self.d.weather('demo-duty', 'another', 'declare', T1)
        self.d.weather('demo-duty', 'storm', 'clear', T2)
        self.assertFalse(self.d.weather('demo-duty', 'storm', 'declare', T0))
        self.assertIsNone(self.d.active)
