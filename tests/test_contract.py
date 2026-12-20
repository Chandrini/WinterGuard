import json
import unittest
from check import ROOT, validate

class ContractTest(unittest.TestCase):
    def setUp(self):
        self.d = json.loads((ROOT/'contracts'/'observation.json').read_text())

    def test_reference(self):
        validate(self.d)

    def test_missing_is_unknown(self):
        validate(dict(self.d,wall_c=None,missing=['wall_c']))
        with self.assertRaises(ValueError):
            validate(dict(self.d,wall_c=None))

    def test_reject_invalid(self):
        for changes in [dict(version=2),dict(synthetic=False),dict(step=-1),
                        dict(step=True),dict(methane_dry_fraction=45),
                        dict(wall_c=float('nan')),dict(pool_depth_m=-1),
                        dict(observed_at='yesterday'),dict(sector_override=True),
                        dict(missing=['wall_c']),dict(pressure_gauge_pa='-1')]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate(dict(self.d, **changes))

    def test_zero_is_observed(self):
        validate(dict(self.d,wall_c=0,dry_flow_actual_m3h=0))
