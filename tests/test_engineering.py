import sys
import unittest
from pathlib import Path
from math import pi, log

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from physics.network.engineering import (
    load, wall_benchmark, storage_kg, submerged_m, review, ground_flux_w_m2,
    exposed_loss_w_m2,
)


class Engineering(unittest.TestCase):
    def setUp(self):
        self.f = load()
        self.row = dict(asset='branch-b', field='soil_c', depth_m=1, unit='degC',
                        utc='2026-01-01T00:00:00Z', source='unit test', locator='case 1',
                        datum='local ground', quality='valid', value=0, uncertainty=None)
        self.row['class'] = 'synthetic'

    def test_wall_reference(self):
        result = wall_benchmark({'id_m': 1, 'od_m': 2})
        self.assertAlmostEqual(result['radial_resistance_K_m_W'], log(2)/(2*pi*0.54))
        self.assertAlmostEqual(result['heat_capacity_J_mK'], 0.75*pi*958*1760)
        self.assertAlmostEqual(result['diffusivity_m2_s']/1e-7, 3.20, delta=0.01)

    def test_reference_does_not_overwrite_material(self):
        r = review(self.f)
        self.assertIsNone(self.f['pipes'][0]['wall_k_w_mk'])
        self.assertIn('wall_k_w_mk', r['missing_static']['branch-a'])
        self.assertFalse(r['forecast_available'])

    def test_ground_sign(self):
        self.assertEqual(ground_flux_w_m2(-2, 2, 0, 2, 1), -2)
        self.assertEqual(ground_flux_w_m2(2, 2, 0, 2, 1), 0)
        self.assertIsNone(ground_flux_w_m2(None, 2, 0, 2, 1))
        with self.assertRaises(ValueError):
            ground_flux_w_m2(1, 2, 1, 1, 1)

    def test_convection(self):
        self.assertEqual(exposed_loss_w_m2(1, -2, 5), 15)
        self.assertIsNone(exposed_loss_w_m2(1, -2, None))

    def test_screen_limits(self):
        self.assertEqual([submerged_m(2, 6, x) for x in (1, 4, 8, None)], [0, 2, 4, None])
        with self.assertRaises(ValueError):
            submerged_m(2, 1, 0)

    def test_storage_conservation(self):
        self.assertEqual(storage_kg(3, 2, 1, 1, 20), 3)
        self.assertEqual(storage_kg(3, 2, 1, 0, 20), 23)
        self.assertIsNone(storage_kg(3, 2, 1, None, 20))

    def test_impossible_storage(self):
        with self.assertRaises(ValueError):
            storage_kg(0, 0, 1, 0, 1)

    def test_zero_and_missing(self):
        for value, quality in [(0, 'valid'), (None, 'missing'), (0, 'suspect')]:
            row = dict(self.row, value=value, quality=quality)
            result = review(self.f, [row])
            self.assertEqual('soil_c' in result['no_valid_record']['branch-b'], quality != 'valid')
            self.assertFalse(result['forecast_available'])

    def test_bad_provenance(self):
        for field, value in [('unit','K'), ('source',''), ('locator',' '), ('class','normal'),
                             ('utc','yesterday'), ('value',None), ('depth_m',-1),
                             ('uncertainty',-1), ('value',float('nan')), ('asset','well-a')]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                review(self.f, [dict(self.row, **{field:value})])

    def test_duplicate_time(self):
        with self.assertRaises(ValueError):
            review(self.f, [self.row, self.row])

    def test_unrouted_sag(self):
        self.f['drains'] = []
        self.assertEqual(review(self.f)['unrouted_interior_lows'], [('branch-a', 4)])

    def test_outlet_collision(self):
        self.f['liquid_outlets'].append('well-b')
        with self.assertRaises(ValueError):
            review(self.f)

    def test_ambiguous_drain(self):
        self.f['drains'].append(dict(self.f['drains'][0], id='trap-b'))
        with self.assertRaises(ValueError):
            review(self.f)
