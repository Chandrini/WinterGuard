"""Subset checks for v2 fixtures, not a general standards implementation."""
from phase3_support import Lab, forecast_config, batch, reading
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1] / 'contracts' / 'api' / 'v2'


def load(name):
    return json.loads((ROOT/name).read_text(encoding='utf-8'))


REQUEST = load('requests.v2.schema.json')['$defs']
RESPONSE = load('responses.v2.schema.json')['$defs']


def matches(item, spec, defs):
    def valid(part):
        return matches(item,part,defs)
    if '$ref' in spec:
        return valid(defs[spec['$ref'].split('/')[-1]])
    if 'not' in spec and valid(spec['not']):
        return False
    if 'const' in spec and (item != spec['const'] or type(item) is not type(spec['const'])):
        return False
    if 'enum' in spec and item not in spec['enum']:
        return False
    if 'anyOf' in spec and not any(map(valid,spec['anyOf'])):
        return False
    if not all(map(valid,spec.get('allOf',[]))):
        return False
    if 'if' in spec and not valid(spec.get('then' if valid(spec['if']) else 'else',{})):
        return False
    types = {'string':(str,), 'integer':(int,), 'boolean':(bool,), 'null':(type(None),),
             'array':(list,), 'object':(dict,), 'number':(int,float)}
    if 'type' in spec and type(item) not in types[spec['type']]:
        return False
    if type(item) is str and 'pattern' in spec and not re.fullmatch(spec['pattern'],item):
        return False
    if type(item) is dict:
        if set(spec.get('required',[])) - item.keys():
            return False
        fields = spec.get('properties',{})
        if not spec.get('additionalProperties',True) and item.keys()-fields.keys():
            return False
        return all(matches(item[k],fields[k],defs) for k in item.keys() & fields.keys())
    if type(item) in (float,int):
        return spec.get('minimum',item) <= item <= spec.get('maximum',item)
    if type(item) is list:
        if spec.get('uniqueItems') and len({json.dumps(x,sort_keys=True) for x in item}) != len(item):
            return False
        return (spec.get('minItems',0) <= len(item) <= spec.get('maxItems',len(item))
                and all(matches(x,spec.get('items',{}),defs) for x in item))
    return True


class Contracts(Lab):
    def test_examples_and_schema_negative_controls(self):
        cases = load('examples.json')['examples']
        self.assertGreater(len(cases),8)
        for case in cases:
            if case['request_schema']:
                self.assertTrue(matches(case['request'],REQUEST[case['request_schema']],REQUEST))
            self.assertTrue(matches(case['body'],RESPONSE[case['response_schema']],RESPONSE),case['route'])
        self.assertFalse(matches({'operation_id':'invalid'},REQUEST['measurements'],REQUEST))
        self.assertFalse(matches(dict(forecast_config(),steps=41),REQUEST['forecast'],REQUEST))
        self.assertFalse(matches({'error':'bad'},RESPONSE['error'],RESPONSE))
        self.assertFalse(matches({'job':'j','results':[]},RESPONSE['receipt'],RESPONSE))

    def test_live_wrappers_and_issued_receipts(self):
        result = self.load('a',flow=.001)
        key = result['incidents'][0]
        self.assertTrue(matches(result,RESPONSE['receipt'],RESPONSE))
        for route, name in [('registry','registry'),('assessment/station','assessment'),('sector/A','sector'),
                            ('cases/0/1','cases'),('cases/'+key,'case_detail'),('readiness','readiness'),
                            ('parameters','parameters'),('imports/'+result['job'],'import_detail'),
                            ('history/station/live/0/20','history'),('topology','topology')]:
            self.assertTrue(matches(self.call(route),RESPONSE[name],RESPONSE),route)
        self.weather()
        receipt = self.call('forecast',forecast_config())
        self.assertTrue(matches(receipt,RESPONSE['study_receipt'],RESPONSE))
        self.assertTrue(matches(self.call('studies/'+receipt['study']),RESPONSE['study'],RESPONSE))
        status = self.call('sweep',dict(operation_id='scan'))
        self.assertTrue(matches(status,RESPONSE['sweep'],RESPONSE))
        response = self.call('cases/'+key+'/ack',dict(operation_id='ack',expected_version=1),actor=self.owner)
        self.assertTrue(matches(response,RESPONSE['case_action'],RESPONSE))
