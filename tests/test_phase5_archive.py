import unittest
from dataclasses import replace

from backend.phase5.archive import SITE, registry, build_hansville_partial_facility


class RegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = build_hansville_partial_facility()
        cls.assets = registry(cls.site)

    def test_complete(self):
        self.assertEqual(set(self.assets), {row.asset_id for row in self.site.dataset.inventory})
        self.assertEqual(len(self.assets), 33)
        self.assertTrue(all(item['facility'] == SITE for item in self.assets.values()))
        self.assertEqual(set(self.site.decommissioned_asset_ids), {'S-1', 'N1-N5-SERIES'})
        self.assertEqual(len(self.site.monitoring_points), 21)
        self.assertEqual(sum(item['group_kind'] == 'horizontal' for item in self.assets.values()), 8)

    def test_alias_and_unknown_connectivity(self):
        self.assertFalse(self.site.edges or self.site.connectivity_known)
        self.assertEqual(self.assets['TR-4']['map_aliases'], ['T-4'])
        self.assertEqual(self.assets['PIPE-2IN']['granularity'], 'category')
        self.assertTrue(all(item['coordinates'] is None for item in self.assets.values()))

    def test_alias_collision(self):
        data = self.site.dataset
        conflicting = replace(data.inventory[0], alt_id_on_map='R-2')
        with self.assertRaises(ValueError):
            registry(build_hansville_partial_facility(replace(data, inventory=(conflicting, *data.inventory[1:]))))


from backend.phase5.archive import Archive, COUNTS, read_table, project, FILES


class ArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = Archive()
        cls.wells = cls.a.page('wells')['items'] + cls.a.page('wells', offset=50)['items']

    def test_revision_and_lineage(self):
        again = Archive()
        self.assertEqual(again.summary(), self.a.summary())
        self.assertEqual(sum(COUNTS.values()), 150)
        for key, n in COUNTS.items():
            rows = self.wells if key == 'wells' else self.a.page(key)['items']
            self.assertEqual(len(rows), n)
            for i, row in enumerate(rows, 1):
                ref = row['source_refs'][0]
                self.assertEqual(ref['logical_record'], i)
                self.assertEqual(ref['page'], row['raw']['source_pdf_page'])
                for name, field in row['fields'].items():
                    self.assertEqual(field['raw_value'], row['raw'][name])
                    self.assertEqual(again.evidence(field['field_id'])['row_id'], row['row_id'])

    def test_missing_not_zero(self):
        for kind in ('flow_rate_scfm', 'static_pressure_inH2O'):
            self.assertEqual(sum(r['fields'][kind]['value'] is None for r in self.wells), 28)
        self.assertEqual([r['asset_id'] for r in self.wells if r['fields']['flow_rate_scfm']['value'] == 0], ['TD-1'])
        self.assertFalse(self.a.page('wells', 'TR-7')['items'][2]['fields']['wellhead_temp_F']['eligible'])
        self.assertFalse(self.a.page('wells', 'R-9')['items'][1]['fields']['wellhead_temp_F']['eligible'])

    def test_normalization_and_dates(self):
        self.assertEqual(self.a.summary()['rounds']['Q3_2024'], ['2024-09-25', '2024-09-30'])
        self.assertIsNone(self.wells[0]['time']['utc'])
        self.assertAlmostEqual(self.wells[0]['fields']['wellhead_temp_F']['value'], 286.09444444)
        sump = self.a.page('condensate', 'S-2')['items']
        self.assertEqual(sump[2]['fields']['observed_fill_fraction']['interval'], [0.5, 0.67])
        self.assertNotIn('2024-12-26', [r['time']['local_date'] for r in sump])
        self.assertEqual(self.a.summary()['quality']['LOCATOR_REVIEW'], 1)
        self.assertEqual(len(self.a.page('blower')['items'][-1]['fields']['derived_temp_rise_F']['input_ids']), 2)

    def test_duplicate_held_bad_width_rejected(self):
        with self.assertRaises(ValueError):
            read_table('a,b\n1,2,3', 'history')
        row = self.wells[0]['raw']
        sample = self.a.site.dataset.wells[0]
        items = list(project('wells', [row, row], [sample, sample], self.a.revision,
                             self.a.summary()['source_manifest'], registry(self.a.site)))
        self.assertNotEqual(items[0]['row_id'], items[1]['row_id'])
        self.assertTrue(all(not r['fields']['wellhead_temp_F']['eligible'] for r in items))

    def test_derived_diagnostics(self):
        tank = self.a.page('condensate', 'COND-TANK-1')['items'][-1]
        headroom = tank['diagnostics']['headroom']
        self.assertEqual(len(headroom['input_ids']), 2)
        self.assertAlmostEqual(headroom['value'], 1100 * 0.003785411784)
        well = self.a.page('wells', 'R-1')['items'][-1]
        self.assertAlmostEqual(well['diagnostics']['gas_freeze_margin']['value'], (57.3 - 32) * 5 / 9)
        self.assertNotIn('diagnostics', self.a.page('wells', 'TR-7')['items'][2])

    def test_tank_fill_fraction_parent_lineage(self):
        expected = {'2024-09-30': '0.80', '2024-10-08': '0.825', '2024-12-26': '0.45'}
        rows = self.a.page('condensate', 'COND-TANK-1')['items']
        available = [r for r in rows if r['fields']['observed_fill_fraction']['value'] is not None]
        self.assertCountEqual([r['time']['source_text'] for r in available], expected.keys())
        for row in available:
            date = row['time']['source_text']
            with self.subTest(date=date):
                fields = row['fields']
                fraction = fields['observed_fill_fraction']
                self.assertEqual(row['raw_data_type'], 'REAL;DERIVED_FILL_FRACTION')
                self.assertEqual(row['raw']['observed_fill_fraction'], expected[date])
                self.assertEqual(fraction['raw_value'], expected[date])
                self.assertEqual(fraction['source_class'], 'DERIVED')
                self.assertEqual(fraction['value_class'], 'DERIVED')
                self.assertEqual(fraction['value'], float(expected[date]))
                volume, capacity = fields['observed_volume_gal'], fields['capacity_gal']
                self.assertAlmostEqual(fraction['value'], volume['value'] / capacity['value'])
                self.assertEqual(fraction['input_ids'], [volume['field_id'], capacity['field_id']])
                for parent in fraction['input_ids']:
                    evidence = self.a.evidence(parent)
                    self.assertEqual(evidence['row_id'], row['row_id'])
                    self.assertEqual(evidence['field']['source_class'], 'REAL')
        sump = self.a.page('condensate', 'S-2')['items'][2]['fields']['observed_fill_fraction']
        self.assertEqual(sump['source_class'], 'REAL')
        self.assertEqual(sump['input_ids'], [])
