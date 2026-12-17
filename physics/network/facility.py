"""Proposed facility v1. Offline synthetic geometry and connectivity only."""
import json
import re
from pathlib import Path

from .geometry import geometry, number

SAMPLE = Path(__file__).with_name('facility.synthetic.json')
FIELDS = {'wall_c', 'pressure_gauge_pa', 'dry_flow_actual_m3h',
          'methane_dry_fraction', 'pool_depth_m'}


def reachable(facility, start, closed=()):
    """Potential hydraulic connectivity, never a flow or fault prediction."""
    seen = {start}
    pending = [start]
    while pending:
        node = pending.pop()
        for p in facility['pipes']:
            ends = {p['start'], p['end']}
            if node in ends and p['id'] not in closed:
                pending.extend(ends - seen)
                seen.update(ends)
    return seen


def validate(f):
    if (type(f['version']) is not int or f['version'] != 1 or
            f['synthetic'] is not True or f['source'] != 'synthetic-test-only'):
        raise ValueError("synthetic v1 only")
    if f['pressure'] != {'sensor': 'gauge_pa', 'solver': 'absolute_pa'}:
        raise ValueError("pressure reference mismatch")
    ids = set()
    for group in ('nodes', 'pipes', 'drains', 'sensors'):
        for obj in f[group]:
            key = obj['id']
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', key) or key in ids:
                raise ValueError("invalid or duplicate asset ID")
            ids.add(key)
    nodes = {n['id']: n['kind'] for n in f['nodes']}
    if not set(nodes.values()) <= {'well', 'junction', 'blower'}:
        raise ValueError("unknown node kind")
    blowers = {k for k, v in nodes.items() if v == 'blower'}
    if not blowers or 'well' not in nodes.values():
        raise ValueError("well and blower required")
    pipes = {p['id']: p for p in f['pipes']}
    if f['control'] not in pipes:
        raise ValueError("missing comparison pipe")
    missing, shapes, elevations = {}, {}, {}
    for key, p in pipes.items():
        if p['start'] == p['end'] or not {p['start'], p['end']} <= nodes.keys():
            raise ValueError("orphan or self link")
        sectors = p['sectors']
        if (not isinstance(sectors, list) or p['lead'] not in sectors or
                not all(isinstance(s, str) and s.strip() for s in sectors)):
            raise ValueError("invalid lead sector")
        shapes[key] = geometry(p)
        # Fixture uses flush invert connections in one local vertical datum.
        for node, point in [(p['start'], p['profile_m'][0]), (p['end'], p['profile_m'][-1])]:
            if elevations.setdefault(node, point[1]) != point[1]:
                raise ValueError("inconsistent junction invert")
        if p['exposure'] not in ('buried', 'exposed'):
            raise ValueError("unknown exposure")
        required = ['wall_k_w_mk', 'wall_rho_kg_m3', 'wall_cp_j_kgk']
        if p['exposure'] == 'buried':
            required.append('cover_m')
        missing[key] = []
        for field in required:
            if p.get(field) is None:
                missing[key].append(field)
            elif number(p[field]) <= 0:
                raise ValueError("invalid property")
    if any(not reachable(f, node) & blowers for node in nodes):
        raise ValueError("node isolated from blower")
    for drain in f['drains']:
        key = drain['pipe']
        if key not in pipes or number(drain['station_m']) not in shapes[key]['low_stations_m']:
            raise ValueError("trap must link to a known interior low point")
        if drain['destination'] not in f['liquid_outlets']:
            raise ValueError("unknown liquid outlet")
    for sensor in f['sensors']:
        if sensor['pipe'] not in pipes or sensor['field'] not in FIELDS:
            raise ValueError("invalid sensor mapping")
    return {'geometry': shapes, 'missing_properties': missing}


def load(path=SAMPLE):
    facility = json.loads(Path(path).read_text(encoding='utf-8'))
    validate(facility)
    return facility


if __name__ == '__main__':
    f = load()
    print('SYNTHETIC geometry only. Forecast unavailable.')
    print(json.dumps(validate(f), indent=2))
