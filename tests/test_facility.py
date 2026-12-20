import json
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from physics.network.facility import load, reachable, validate
from physics.network.geometry import absolute_pa, geometry, liquid_area_m2


class FacilityTests(unittest.TestCase):
    def setUp(self):
        self.f = load()
        self.p = self.f['pipes'][0]

    def test_reference_sensor_mapping(self):
        ref = json.loads((ROOT/'contracts/observation.json').read_text())
        for s in self.f['sensors']:
            self.assertEqual(ref['asset_id'], s['pipe'])
            self.assertIn(s['field'], ref)

    def test_isolation_control(self):
        seen = reachable(self.f, 'blower', closed={'branch-a'})
        self.assertNotIn('well-a', seen)
        self.assertIn('well-b', seen)

    def test_sag(self):
        g = geometry(self.p)
        self.assertEqual(g['low_stations_m'], [4])
        self.assertEqual(g['grades'], [-0.25, 0.25])
        self.assertAlmostEqual(g['length_m'], 2*math.sqrt(17))
        self.assertAlmostEqual(g['volume_m3'], math.pi*0.01*2*math.sqrt(17))

    def test_pressure(self):
        self.assertEqual(absolute_pa(-300, 100000), 99700)
        with self.assertRaises(ValueError):
            absolute_pa(-100000, 100000)
        self.f['pressure']['solver'] = 'gauge_pa'
        with self.assertRaises(ValueError):
            validate(self.f)

    def test_depth(self):
        for h, expected in [(0, 0), (1, math.pi/2), (2, math.pi)]:
            self.assertAlmostEqual(liquid_area_m2(2, h), expected)
        self.assertGreater(liquid_area_m2(2, 1e-18), 0)
        with self.assertRaises(ValueError):
            liquid_area_m2(2, 3)

    def test_missing(self):
        self.assertIn('wall_cp_j_kgk', validate(self.f)['missing_properties']['branch-a'])

    def test_orphan(self):
        self.p['end'] = 'absent'
        with self.assertRaises(ValueError):
            validate(self.f)

    def test_duplicate(self):
        self.p['id'] = 'well-b'
        with self.assertRaises(ValueError):
            validate(self.f)

    def test_diameter(self):
        for d in [0, -1, 0.22, None, True, math.nan, math.inf]:
            self.p['id_m'] = d
            with self.assertRaises(ValueError):
                validate(self.f)

    def test_drain(self):
        self.f['drains'][0]['station_m'] = 3
        with self.assertRaises(ValueError):
            validate(self.f)

    def test_sector(self):
        self.p['lead'] = 'B'
        with self.assertRaises(ValueError):
            validate(self.f)

    def test_synthetic_only(self):
        self.f['synthetic'] = False
        with self.assertRaises(ValueError):
            validate(self.f)
