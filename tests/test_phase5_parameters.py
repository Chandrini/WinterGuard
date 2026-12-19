import unittest
from backend.phase5.parameters import Catalog, demonstration_catalog, FAMILIES, validate


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = demonstration_catalog()
        self.variants = [dict(id='control', selection='reference'), dict(id='trial', selection='challenge')]

    def test_registry(self):
        self.assertEqual(self.catalog.version, demonstration_catalog().version)
        self.assertEqual(set(self.catalog.templates()), set(FAMILIES))
        for family, template in self.catalog.templates().items():
            for spec in template['specs'].values():
                self.assertEqual(spec['provenance'], 'ASSUMED')
                self.assertTrue(spec['source'] and spec['uncertainty'] and spec['unit'])

    def test_range_basis_and_types(self):
        for value in (True, float('nan'), -1, 1.1):
            with self.assertRaises(ValueError):
                validate('blower_loss', dict(suction=value))
        parcel = self.catalog.templates()['moisture']['selections']['reference']
        for invalid in (dict(parcel, mix={'CH4': 0.4}), dict(parcel, pressure=-500), dict(parcel, extra=1)):
            with self.assertRaises(ValueError):
                validate('moisture', invalid)

    def test_version_and_time(self):
        for version, days in (('old', [1]), (self.catalog.version, [2, 1]), (self.catalog.version, [False])):
            with self.assertRaises(ValueError):
                self.catalog.select('tank_inventory', version, self.variants, dict(kind='inventory', elapsed_days=days))
        with self.assertRaises(ValueError):
            self.catalog.select('recovery', self.catalog.version, self.variants, dict(kind='thermal', dt_s=60, steps=5))

    def test_multi_change_rejected(self):
        choices = self.catalog.templates()['moisture']['selections']
        choices['challenge']['dry_mass'] = 20
        c = Catalog({'moisture': choices}, 'exercise', 'negative control')
        with self.assertRaises(ValueError):
            c.select('moisture', c.version, self.variants, {'kind': 'point'})
