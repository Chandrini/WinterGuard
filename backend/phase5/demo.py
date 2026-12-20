"""Disposable local HTTP exercise. Synthetic identities, no operational actions."""
import json
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from backend import create_http_server
from backend.phase3.demo import Clock, DUTY, OWNER
from backend.phase3.model import Policy
from backend.store import utc_text
from . import hansville
from .parameters import demonstration_catalog


def instance(path, clock):
    return hansville(path, members=(DUTY, OWNER), policy=Policy('exercise', 0, 0),
                     catalog=demonstration_catalog(), clock=clock)


@contextmanager
def session(path, clock):
    api = instance(path, clock)
    server = create_http_server(api)
    thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
    thread.start()
    tokens = {member: api.store.sessions.issue(member)[0] for member in (DUTY, OWNER)}

    def call(endpoint, data=None, actor=DUTY, expected=(200, 201)):
        connection = HTTPConnection(*server.server_address, timeout=10)
        try:
            route = endpoint if endpoint.startswith('/') else '/' + api.base + endpoint
            headers = {'Content-Type': 'application/json'}
            if actor:
                headers['Authorization'] = 'Bearer ' + tokens[actor]
            connection.request('GET' if data is None else 'POST', route,
                               None if data is None else json.dumps(data), headers)
            response = connection.getresponse()
            raw = response.read()
            if response.status not in expected:
                raise RuntimeError((endpoint, response.status, raw[:100]))
            return json.loads(raw)
        finally:
            connection.close()
    try:
        yield api, call
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
        api.store.close()


def declare(call, clock):
    return call('/v1/weather', dict(event_id='exercise', action='declare', at=utc_text(clock())))


def request_for(call, info, family):
    source, asset, stamp, names = 'wells', 'R-1', '2024-12-26 13:31', ['wellhead_temp_F']
    if family == 'blower_loss':
        source, asset = 'blower', 'BLOWER-COMP'
        stamp, names = '2024-03-28 08:30', ['system_pressure_inH2O']
    if family == 'tank_inventory':
        source, asset = 'condensate', 'COND-TANK-1'
        stamp, names = '2024-12-26', ['observed_volume_gal', 'capacity_gal']
    revision = info['revision']
    rows = call(f'archive/{revision}/{source}/{asset}/0/50')['items']
    row, = [r for r in rows if r['time']['source_text'] == stamp]
    kind = info['experiment_templates'][family]['schedule']
    schedule = {'point': dict(kind='point'), 'thermal': dict(kind='thermal', dt_s=60, steps=20),
                'inventory': dict(kind='inventory', elapsed_days=[1, 3, 7])}[kind]
    return dict(operation_id='prepare_' + family, revision=revision, target=asset,
                anchors=[row['fields'][k]['field_id'] for k in names], scenario=family,
                parameter_version=info['experiment_catalog_version'], weather_id='exercise', schedule=schedule,
                variants=[dict(id='control', selection='reference'), dict(id='trial', selection='challenge')])


def start(call, receipt):
    route = 'runs/' + receipt['id']
    call(route + '/start', dict(operation_id='start_' + receipt['id'], expected_version=receipt['version']))
    job = call(route)
    if job['state'] != 'COMPLETED' or job['case_links']:
        raise RuntimeError(('unexpected state', job['state']))
    return job


def demonstrate():
    clock = Clock()
    with TemporaryDirectory(dir=Path(__file__).resolve().parents[2]) as folder:
        path = Path(folder) / 'archive.sqlite'
        with session(path, clock) as (api, call):
            info = call('archive')
            report = dict(revision=info['revision'], counts=info['counts_by_family'],
                          quality=info['quality'], experiments={}, scope='SIMULATED COMPONENTS ONLY')
            declare(call, clock)
            for i, family in enumerate(info['experiment_templates']):
                if i and not i % 4:
                    clock.advance(61)
                request = request_for(call, info, family)
                receipt = call('archive-experiments', request)
                job = start(call, receipt)
                result = job['result']
                outcomes = result['variants']
                if (outcomes['trial']['status'] == 'UNAVAILABLE') != (family == 'masked_input'):
                    raise RuntimeError('unexpected eligibility: ' + family)
                report['experiments'][family] = dict(
                    asset=job['configuration']['target'], scientific_digest=result['scientific_digest'],
                    control=outcomes['control']['outputs'], trial=outcomes['trial']['outputs'],
                    checks=outcomes['trial']['checks'], refusal=outcomes['trial'].get('reason'))
                if family == 'tank_inventory':
                    original = job
                    refused = call('archive-experiments', dict(request, target='network', operation_id='refuse'),
                                   expected=(422,))
                    report['example'] = dict(request=request, receipt=receipt, refusal=refused,
                                             comparisons=result['comparisons'])
            report['events'] = len(call('events/0/50')['items'])
        with session(path, clock) as (api, call):
            route = 'runs/' + original['id']
            restored = call(route)
            receipt = call(route + '/replay', dict(operation_id='replay', expected_version=restored['version']))
            replay = start(call, receipt)
            report['replay_equal'] = (restored == original and replay['result']['scientific_digest'] ==
                                      original['result']['scientific_digest'])
            report['audit_intact'] = api.store.verify_audit_chain()[0]
            if not report['replay_equal'] or not report['audit_intact']:
                raise RuntimeError('replay or audit mismatch')
        return report


if __name__ == '__main__':
    print(json.dumps(demonstrate(), indent=2, allow_nan=False))
