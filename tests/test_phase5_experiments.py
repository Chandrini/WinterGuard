import unittest
from backend.phase5 import experiments as engine
from backend.phase5.parameters import demonstration_catalog


class KernelTests(unittest.TestCase):
    def setUp(self):
        self.p = demonstration_catalog().templates()['restriction_from_phase']['selections']['challenge']

    def test_parcel_mass(self):
        self.assertAlmostEqual(engine.saturation_vapour_pressure_pa(0), 611.21)
        sample, checks = engine.parcel(285, self.p)
        self.assertTrue(all(c['passed'] for c in checks.values()))
        self.assertGreater(sample['captured_kg'], 0)
        self.assertEqual(engine.parcel(285, dict(self.p, rh=0))[0]['condensate_kg'], 0)
        self.assertEqual(engine.parcel(engine.TF, self.p)[0]['condensate_kg'], 0)
        self.assertAlmostEqual(engine.parcel(285, dict(self.p, dry_mass=20))[0]['captured_kg'],
                               2 * sample['captured_kg'])
        with self.assertRaises(engine.Unsupported):
            engine.parcel(260, self.p)

    def test_latent_plateau_and_convergence(self):
        end, checks, samples, comparison = engine.phase(1, self.p, 60, [263.15] * 20)
        self.assertAlmostEqual(end['ice_kg'], 12000 / 334000)
        self.assertEqual(end['temperature_k'], 273.15)
        self.assertAlmostEqual(end['wall_heat_j'], -12000)
        self.assertLess(comparison['ice_span_kg'], 1e-10)
        self.assertTrue(all(c['passed'] for c in checks.values()))
        self.assertEqual(len(samples), 20)

    def test_complete_freeze_and_warming(self):
        end, checks, series, _ = engine.phase(0.01, self.p, 60, [263.15] * 10 + [293.15] * 10)
        self.assertAlmostEqual(series[9]['ice_kg'], 0.01)
        self.assertAlmostEqual(end['ice_kg'], 0)
        self.assertAlmostEqual(end['liquid_kg'], 0.01)
        self.assertGreater(end['temperature_k'], 273.15)

    def test_hydraulics(self):
        clear = engine.loss(285, self.p)
        self.assertGreater(engine.loss(285, self.p, 0.0001)['drop_pa'], clear['drop_pa'])
        self.assertEqual(engine.loss(285, dict(self.p, flow=0))['drop_pa'], 0)
        for volume, flow in ((1, 0.005), (0, 2)):
            with self.assertRaises(engine.Unsupported):
                engine.loss(285, dict(self.p, flow=flow), volume)


from backend.phase5.archive import Archive
from backend.phase5.parameters import FAMILIES


def intent(adapter, family):
    source, asset, index, names = 'wells', 'R-1', 3, ['wellhead_temp_F']
    if family == 'blower_loss':
        source, asset, index, names = 'blower', 'BLOWER-COMP', 0, ['system_pressure_inH2O']
    if family == 'tank_inventory':
        source, asset, index, names = 'condensate', 'COND-TANK-1', -1, ['observed_volume_gal', 'capacity_gal']
    row = adapter.archive.page(source, asset)['items'][index]
    schedule = {'point': dict(kind='point'), 'thermal': dict(kind='thermal', dt_s=60, steps=20),
                'inventory': dict(kind='inventory', elapsed_days=[1, 3, 7])}[FAMILIES[family][0]]
    return dict(operation_id='prepare', revision=adapter.archive.revision, target=asset,
                anchors=[row['fields'][k]['field_id'] for k in names], scenario=family,
                parameter_version=adapter.catalog.version, weather_id='exercise', schedule=schedule,
                variants=[dict(id='control', selection='reference'), dict(id='trial', selection='challenge')])


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = engine.Adapter(Archive(), demonstration_catalog())

    def run_family(self, family):
        config = self.adapter.prepare(intent(self.adapter, family))
        return self.adapter.execute(dict(id='test', configuration=config))

    def test_all_pairs_and_reproducibility(self):
        for family in FAMILIES:
            with self.subTest(family=family):
                result = self.run_family(family)
                self.assertEqual(result, self.run_family(family))
                self.assertEqual(result['status'], 'SIMULATED')
                self.assertEqual(bool(result['comparisons']), family != 'masked_input')
                self.assertEqual(len(result['variants']['trial']['changed']), 1)
                self.assertEqual(result['approval'], 'NOT_GRANTED')

    def test_inventory_and_pressure(self):
        r = self.run_family('tank_inventory')['variants']
        self.assertAlmostEqual(r['control']['outputs']['fill_fraction'], 0.45)
        self.assertAlmostEqual(r['trial']['outputs']['headroom_gal'], 750)
        p = self.run_family('blower_loss')['variants']['trial']['outputs']
        self.assertAlmostEqual(p['gauge_pa'], -7.38 * 249.08891 / 2)

    def test_effects_and_controls(self):
        imposed = self.run_family('imposed_restriction')['variants']['trial']
        self.assertEqual(imposed['restriction_origin'], 'IMPOSED')
        self.assertNotIn('ice_kg', imposed['outputs'])
        phase = self.run_family('restriction_from_phase')['variants']['trial']['outputs']
        self.assertGreater(phase['drop_pa'], phase['liquid_only_drop_pa'])
        self.assertGreater(phase['liquid_only_drop_pa'], phase['dry_drop_pa'])
        recovery = self.run_family('recovery')['variants']
        self.assertEqual(recovery['control']['series'][:10], recovery['trial']['series'][:10])
        self.assertLess(recovery['trial']['outputs']['ice_kg'], 1e-10)
        self.assertEqual(self.run_family('masked_input')['variants']['trial']['status'], 'UNAVAILABLE')

    def test_bad_anchors_and_tampering(self):
        for family in FAMILIES:
            data = intent(self.adapter, family)
            for target in ('network', 'S-1', 'R-2'):
                with self.assertRaises(ValueError):
                    self.adapter.prepare(dict(data, target=target))
            config = self.adapter.prepare(data)
            config['archive_packet']['evidence'][0]['field']['value'] = 0
            with self.assertRaises(ValueError):
                self.adapter.verify(config)

    def test_missing_or_over_capacity_unavailable(self):
        request = intent(self.adapter, 'tank_inventory')
        request['schedule']['elapsed_days'] = [30]
        result = self.adapter.execute(dict(id='overflow', configuration=self.adapter.prepare(request)))
        self.assertEqual(result['variants']['trial']['status'], 'UNAVAILABLE')
        first = self.adapter.archive.page('condensate', 'COND-TANK-1')['items'][0]
        request['anchors'] = [first['fields'][k]['field_id'] for k in ('observed_volume_gal', 'capacity_gal')]
        result = self.adapter.execute(dict(id='missing', configuration=self.adapter.prepare(request)))
        self.assertEqual(result['status'], 'UNAVAILABLE')

    def test_temperature_dependency(self):
        request = intent(self.adapter, 'moisture')
        earlier = self.adapter.archive.page('wells', 'R-1')['items'][0]
        request['anchors'] = [earlier['fields']['wellhead_temp_F']['field_id']]
        other = self.adapter.execute(dict(id='earlier', configuration=self.adapter.prepare(request)))
        diagnostic = self.run_family('moisture')
        self.assertNotEqual(other['variants']['trial']['outputs']['condensate_kg'],
                            diagnostic['variants']['trial']['outputs']['condensate_kg'])
        self.assertEqual(other['output_units']['condensate_kg'], 'kg')
