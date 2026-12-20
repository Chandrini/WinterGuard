from phase3_support import Lab, T0, reading, timedelta, parameters
from dataclasses import replace
from math import sqrt
from unittest.mock import patch

from backend.phase3.calibration import (GROUPS, aligned, compare, fit, metrics, predict, validate)
from backend.phase3.forecast import _pool
from backend.phase3.service import Phase3API
from physics.thermal.model import FUSION_LATENT_J_KG


def historical(offset, flows, pressures, delta=0):
    result = []
    for i, (q, dp) in enumerate(zip(flows, pressures)):
        when = T0 + timedelta(seconds=offset + 60*i)
        result.extend([reading('flow', q, when), reading('pressure_drop', dp, when + timedelta(seconds=delta))])
    return result


class Calibration(Lab):
    def training(self):
        self.history('fitset', historical(-600, [.01,.02,.03], [1.,4.,9.], 2))
        return self.s.history('station','fitset')

    def test_parameter_types_and_non_mutating_version(self):
        p = parameters()
        ua = p.parameters[0]
        for group in GROUPS:
            self.assertEqual(replace(ua, group=group).group, group)
        for changes in (dict(value=101.), dict(provenance='REAL'), dict(uncertainty=-1), dict(source='')):
            with self.assertRaises(ValueError):
                replace(ua, **changes)
        with self.assertRaises(ValueError):
            p.require('pool_ua', 'thermal', 'W/K', 'FIELD')
        with self.assertRaises(ValueError):
            Phase3API(self.s, (p,p))
        self.assertEqual(self.call('parameters')['sets'][0]['parameters'][0]['status'], 'ASSUMED')

    def test_independent_signed_residual_example(self):
        errors = metrics([(4.,2.), (1.,2.), (2.,2.)])
        self.assertEqual(errors['mae'], 1)
        self.assertAlmostEqual(errors['bias'], 1/3)
        self.assertAlmostEqual(errors['rmse'], sqrt(5/3))
        self.assertEqual(errors['distribution'], [-1,0,2])
        self.assertEqual(errors['maximum_absolute'], 2)
        self.assertEqual(metrics([])['status'], 'UNAVAILABLE')

    def test_synthetic_holdout_no_field_claim_or_reuse(self):
        train = self.training()
        policy = self.s.site.policy
        record = fit(train, policy, 'LAB', 'k1', 'fixture')
        self.assertEqual(record['provenance'],'SIMULATED')
        self.assertAlmostEqual(record['coefficient'],10000.)
        self.assertLess(record['uncertainty'],1e-9)
        with self.assertRaises(ValueError):
            fit(train, policy, 'FIELD', 'k1', 'fixture')
        with self.assertRaises(ValueError):
            validate(record, train, policy, 'LAB', 'fixture')
        with self.assertRaises(ValueError):
            validate(record, [replace(r, stream='alias') for r in train], policy, 'LAB', 'fixture')
        self.history('holdout', historical(-200, [.02,.01], [5.,1.]))
        test = self.s.history('station','holdout')
        scores = validate(record, test, policy, 'LAB', 'fixture')
        self.assertEqual(scores['independent_field_validation'], 'NOT_VERIFIED')
        self.assertAlmostEqual(scores['metrics']['mae'], .5)
        self.assertAlmostEqual(scores['metrics']['bias'], -.5)
        self.assertAlmostEqual(scores['metrics']['rmse'], sqrt(.5))
        self.assertEqual(compare(scores,scores)['bias'],0)
        with self.assertRaises(ValueError):
            predict(record, replace(test[0], value=.04), 'fixture', 'LAB')
        with self.assertRaises(ValueError):
            validate(record,test,policy,'LAB','other')

    def test_misalignment_and_units_excluded_explicitly(self):
        rows = self.training()
        self.assertEqual(len(aligned(rows,'flow','pressure_drop',1,'LAB')[1]),6)
        altered = [replace(r,unit='SCFM') if r.kind=='flow' else r for r in rows]
        self.assertEqual(len(aligned(altered,'flow','pressure_drop',5,'LAB')[0]),0)
        with self.assertRaises(ValueError):
            fit(altered, self.s.site.policy, 'LAB', 'k1', 'fixture')
        with self.assertRaises(ValueError):
            fit(rows[:4], self.s.site.policy, 'LAB', 'k1', 'fixture')

    def test_versioned_http_service_fit_and_holdout(self):
        self.training()
        data = dict(operation_id='est',asset='station',version='fit1',dataset='fitset',regime_ref='lab')
        fit_ref = self.call('fit',data)['study']
        self.call('fit',dict(data,operation_id='again'),status=409)
        self.history('holdout', historical(-200,[.02,.03],[5,9]))
        args = dict(operation_id='score',asset='station',dataset='holdout',fit_id=fit_ref,regime_ref='lab')
        checked = self.study('validate', args)
        self.assertEqual(len(checked['timed']),2)
        self.assertEqual(checked['version'],'fit1')
        self.assertEqual(len(self.s.studies),2)
        self.assertEqual(self.api.parameters['station','p1'],parameters())

    def test_energy_reference_refinement_and_negative_control(self):
        # Isothermal melt plateau: exactly 100 W extracted for 120 s from initially liquid water at Tm.
        for dt in (30,60,120):
            trial = _pool(1.,0.,273.15,269.15,25.,dt,120//dt)
            self.assertAlmostEqual(trial['ice_kg'], 12000/FUSION_LATENT_J_KG, places=12)
            self.assertLess(trial['max_energy_residual_j'],1e-6)
            self.assertLess(trial['max_mass_residual_kg'],1e-11)
        with patch('backend.phase3.forecast.solve_pool_enthalpy_implicit', return_value=(273., 1., 1., 0., 0.)):
            with self.assertRaisesRegex(ValueError,'conservation'):
                _pool(1.,0.,273.15,269.,25.,60,1)
