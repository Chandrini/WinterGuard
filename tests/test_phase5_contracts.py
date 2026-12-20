import unittest
from unittest.mock import patch

from backend.phase5 import experiments
from backend.phase3.demo import Clock, OWNER
from backend.phase4.service import route
from backend.phase5.demo import session, request_for, declare, start
from test_phase3_contracts import load, matches

CONTRACT = load('hansville.v2.schema.json')
OPS = load('operations.v2.schema.json')['$defs']


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.api, self.call = self.enterContext(session(':memory:', self.clock))
        self.info = self.call('archive')
        self.prefix = 'archive/' + self.info['revision'] + '/'

    def test_routes_and_pages(self):
        self.assertEqual(len(CONTRACT['x-routes']), 3)
        defs = CONTRACT['$defs']
        self.assertTrue(matches(self.info, defs['archive'], defs))
        for name, total in self.info['counts_by_family'].items():
            path = self.prefix + name + '/all/0/50'
            page = self.call(path)
            self.assertTrue(matches(page, defs['archive_page'], defs))
            self.assertEqual(len(page['items']), min(total, 50))
            for row in page['items']:
                for field in row['fields'].values():
                    self.assertTrue(matches(field, defs['quantity'], defs))
            self.assertIsNone(route((self.api.base + path).split('/')))
        self.assertFalse(self.info['topology']['solver_edges'])
        self.assertEqual(self.info['unavailable_parameters']['true_bore']['provenance'], 'UNAVAILABLE')
        self.call(self.prefix + 'wells/all/0/51', expected=(422,))
        self.call('archive/old/wells/all/0/1', expected=(409,))
        self.call('archive-experiments', expected=(405,))

    def test_permission_and_episode(self):
        data = request_for(self.call, self.info, 'cooling')
        self.call('archive', actor=None, expected=(401,))
        self.call('archive', actor=OWNER, expected=(403,))
        self.call('/v2/other/archive', expected=(403,))
        self.call('archive-experiments', data, expected=(403,))
        self.assertFalse(self.api.store.snapshots or self.api.store.runs)
        declare(self.call, self.clock)
        receipt = self.call('archive-experiments', data)
        self.call('archive-experiments', data, actor=OWNER, expected=(403,))
        self.call('runs/' + receipt['id'], actor=OWNER, expected=(403,))
        self.call('snapshots/' + receipt['snapshot'], actor=OWNER, expected=(403,))

    def test_existing_contracts_and_receipts(self):
        declare(self.call, self.clock)
        example = load('hansville.v2.examples.json')
        data = request_for(self.call, self.info, 'tank_inventory')
        defs = CONTRACT['$defs']
        self.assertTrue(matches(data, defs['post_experiment'], defs))
        self.assertTrue(matches(example['request'], defs['post_experiment'], defs))
        self.assertTrue(matches(example['refusal'], OPS['error'], OPS))
        self.call('archive-experiments', dict(data, temperature=42), expected=(422,))
        receipt = self.call('archive-experiments', data, expected=(201,))
        self.assertTrue(matches(receipt, OPS['run_summary'], OPS))
        self.assertEqual(receipt, self.call('archive-experiments', data, expected=(200,)))
        self.call('archive-experiments', dict(data, target='network'), expected=(409,))
        result = start(self.call, receipt)
        self.assertTrue(matches(result, OPS['run_record'], OPS))
        self.assertTrue(matches(result['result'], defs['experiment_result'], defs))
        self.assertEqual(result['result']['comparisons'], example['comparisons'])
        route = 'runs/' + receipt['id']
        self.call(route + '/interventions', expected=(409,))
        self.call(route + '/compare/' + receipt['id'], expected=(409,))
        self.assertFalse(self.api.store.cases or self.api.store.tasks or self.api.store.observations)

    def run_and_check(self, request, example_name):
        declare(self.call, self.clock)
        receipt = self.call('archive-experiments', request)
        path = 'runs/' + receipt['id']
        self.call(path + '/start', dict(operation_id='begin', expected_version=1))
        job = self.call(path)
        self.assertTrue(matches(job, OPS['run_record'], OPS))
        defs = CONTRACT['$defs']
        result = job['result']
        self.assertTrue(matches(result, defs['experiment_result'], defs))
        without_summary = {k: v for k, v in result.items() if k != 'aggregate_status'}
        self.assertFalse(matches(without_summary, defs['experiment_result'], defs))
        example = load('hansville.v2.examples.json')['run_status_excerpts'][example_name]
        self.assertEqual(job['state'], example['state'])
        for key, value in example['result'].items():
            if key == 'variants':
                for label, expected in value.items():
                    actual = result['variants'][label]
                    self.assertEqual({k: actual[k] for k in expected}, expected)
            else:
                self.assertEqual(result[key], value)
        return job

    def test_complete_experiment(self):
        data = request_for(self.call, self.info, 'tank_inventory')
        job = self.run_and_check(data, 'tank_day_7')
        self.assertEqual(job['state'], 'COMPLETED')
        self.assertEqual(job['result']['aggregate_status'], 'COMPLETE')
        self.assertTrue(all(v['status'] == 'SIMULATED' for v in job['result']['variants'].values()))

    def test_partial_experiment(self):
        data = request_for(self.call, self.info, 'tank_inventory')
        data['schedule']['elapsed_days'] = [30]
        job = self.run_and_check(data, 'tank_over_capacity')
        result = job['result']
        self.assertEqual(job['state'], 'COMPLETED')
        self.assertEqual(result['status'], 'SIMULATED')
        self.assertEqual(result['aggregate_status'], 'PARTIAL')
        self.assertEqual(result['variants']['control']['status'], 'SIMULATED')
        self.assertEqual(result['variants']['trial']['status'], 'UNAVAILABLE')
        self.assertFalse(result['variants']['trial']['outputs'])
        self.assertFalse(result['comparisons'])

    def test_unavailable_experiment(self):
        data = request_for(self.call, self.info, 'tank_inventory')
        first = self.call(self.prefix + 'condensate/COND-TANK-1/0/1')['items'][0]
        data['anchors'] = [first['fields'][k]['field_id'] for k in ('observed_volume_gal', 'capacity_gal')]
        job = self.run_and_check(data, 'tank_missing_inventory')
        self.assertEqual(job['state'], 'UNAVAILABLE')
        result = job['result']
        self.assertEqual(result['aggregate_status'], 'UNAVAILABLE')
        self.assertFalse(result['comparisons'] or result['tested_ranges'])
        for outcome in result['variants'].values():
            self.assertEqual(outcome['status'], 'UNAVAILABLE')
            self.assertFalse(outcome['outputs'])

    def test_failed_experiment_on_energy_imbalance(self):
        data = request_for(self.call, self.info, 'freeze_hold')
        original = experiments.solve_pool_enthalpy_implicit

        def inconsistent_flux(*args):
            t, h, liquid, ice, flux = original(*args)
            return t, h, liquid, ice, flux + 1

        # Perturb a returned flux, never the conservation tolerance or acceptance logic.
        with patch.object(experiments, 'solve_pool_enthalpy_implicit', side_effect=inconsistent_flux) as solver:
            job = self.run_and_check(data, 'injected_energy_imbalance')
            self.assertTrue(solver.called)
        self.assertEqual(job['state'], 'FAILED')
        self.assertEqual(job['result']['status'], 'UNAVAILABLE')
        self.assertEqual(job['result']['aggregate_status'], 'FAILED')
        self.assertNotIn('variants', job['result'])
        self.assertNotIn('scientific_digest', job['result'])
