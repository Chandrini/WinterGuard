"""Synthetic Phase 1C acceptance harness. No network, login, actuation or closure."""
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path

from ..facility import load
from ..geometry import number

ROOT = Path(__file__).parent
FILES = ('sectors departments asset_registry sensor_registry operator_roles '
         'monitoring_rules alert_routing recovery_rules weather_events scenario_registry').split()
CORE = {'wall_c', 'pressure_gauge_pa', 'dry_flow_actual_m3h', 'pool_depth_m'}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs), 'duplicate JSON key')
    return data


def config():
    return {name: json.loads((ROOT / (name+'.json')).read_text(encoding='utf-8'),
                             object_pairs_hook=unique) for name in FILES}


def check(c):
    f = load()
    assets, sensors = c['asset_registry'], c['sensor_registry']
    sectors, departments = c['sectors'], c['departments']
    expected = {n['id']: n['kind'] for n in f['nodes']}
    expected.update({p['id']: 'pipe' for p in f['pipes']})
    expected.update({d['id']: 'trap' for d in f['drains']})
    expected.update({a: 'outlet' for a in f['liquid_outlets']})
    require({a: v['kind'] for a,v in assets.items()} == expected, 'facility mismatch')
    for a in assets.values():
        group = a['sectors']
        require(a['lead'] in group and set(group) <= sectors.keys()
                and len(group) == len(set(group)), 'sector ownership')
    for pipe in f['pipes']:
        require(all(pipe[k] == assets[pipe['id']][k] for k in ('lead','sectors')), 'pipe ownership')
    for s in f['sensors']:
        require(sensors.get(s['id']) == dict(asset=s['pipe'], field=s['field']), 'v1 mapping')
    rules = c['monitoring_rules']
    for rule in rules.values():
        require(rule['department'] in departments and rule['unit'] and
                rule['site_limits'] is None, 'no site thresholds in this demo')
    pairs = set()
    for s in sensors.values():
        pair = s['asset'], s['field']
        require(pair[0] in assets and pair[1] in rules and pair not in pairs, 'sensor mapping')
        pairs.add(pair)
    for pipe in f['pipes']:
        require(all((pipe['id'], key) in pairs for key in CORE), 'missing recovery channel')
    roles = c['operator_roles']
    require(roles['synthetic'] is True, 'synthetic roster only')
    assigned, ids = set(), set()
    for role in roles['assignments']:
        pair = role['department'], role['sector']
        valid = pair == ('supervision','*') or (pair[0] != 'supervision' and pair[1] in sectors)
        require(pair[0] in departments and valid and pair not in assigned and
                role['subject'].startswith('demo-') and role['subject'] not in ids, 'ambiguous roster')
        assigned.add(pair)
        ids.add(role['subject'])
    route = c['alert_routing']
    require(any(r['subject'] == route['fallback'] and r['department'] == 'supervision'
                for r in roles['assignments']), 'missing duty lead')
    require(route['delivery'] == 'offline_outbox' and route['shared'] == 'notify_other_sectors'
            and route['missing'] == 'quality_incident', 'routing mode')
    recovery = c['recovery_rules']
    require(set(recovery['required']) == CORE and recovery['automatic_closure'] is False
            and recovery['terminal'] == 'READY_FOR_REVIEW', 'review boundary')
    w = c['weather_events']
    require(w['trigger'] == 'explicit_declaration_only' and w['authority'] == 'supervision'
            and w['auto_threshold'] is None and w['forecast_enabled'] is False, 'weather gate')
    scenarios = c['scenario_registry']
    require(scenarios['ordinary']['requires_extreme'] is False and
            scenarios['winter_pump_loss']['requires_extreme'] is True and
            all(v['synthetic'] is True for v in scenarios.values()), 'scenario scope')


def utc(text):
    return datetime.strptime(text, '%Y-%m-%dT%H:%M:%SZ')


class Demo:
    """One local replay with a fixed roster. Subject strings simulate verified sessions."""
    def __init__(self, settings=None):
        self.c = config() if settings is None else deepcopy(settings)
        check(self.c)
        self.roster = {(r['department'],r['sector']):r['subject']
                       for r in self.c['operator_roles']['assignments']}
        self.duty = self.c['alert_routing']['fallback']
        self.history, self.outbox, self.incidents = [], [], {}
        self.latest, self.seen, self.episodes = {}, {}, {}
        self.active = None

    def weather(self, subject, event_id, action, at):
        if subject != self.duty:
            raise PermissionError('duty declaration required')
        require(isinstance(event_id,str) and event_id.strip(), 'event ID')
        utc(at)
        if action == 'declare':
            if event_id in self.episodes:
                require(self.episodes[event_id]['start'] == at, 'conflicting declaration')
                return False
            require(self.active is None, 'another episode active')
            require(all(utc(e['end']) <= utc(at) for e in self.episodes.values()), 'old episode')
            self.episodes[event_id] = dict(start=at, end=None, declared_by=subject)
            self.active = event_id
        else:
            require(action == 'clear' and self.active == event_id and
                    utc(at) >= utc(self.episodes[event_id]['start']), 'invalid clear')
            self.episodes[event_id]['end'] = at
            self.active = None
        return True

    def scenario(self, name):
        rule = self.c['scenario_registry'][name]
        if rule['requires_extreme'] and self.active is None:
            raise PermissionError('no declared extreme event')
        return dict(scenario=name, event=self.active if rule['requires_extreme'] else None,
                    forecast_available=False)

    def ingest(self, sensor, at, value, *, simulated_alarm=False):
        """simulated_alarm belongs to the test driver, never an untrusted sensor payload."""
        require(sensor in self.c['sensor_registry'], 'unregistered sensor')
        require(type(simulated_alarm) is bool, 'bad fixture flag')
        s = self.c['sensor_registry'][sensor]
        asset, field = s['asset'], s['field']
        rule = self.c['monitoring_rules'][field]
        t = utc(at)
        if value is not None:
            if field == 'pump_running':
                require(type(value) is bool, 'pump state')
            else:
                number(value)
                if field.endswith('_c'):
                    require(value > -273.15, 'temperature')
                if field == 'methane_dry_fraction':
                    require(0 <= value <= 1, 'fraction')
                if field == 'pool_depth_m':
                    require(value >= 0, 'negative depth')
        key = sensor, t
        if key in self.seen:
            require(self.seen[key] == (value, simulated_alarm), 'conflicting replay')
            return None
        previous = self.latest.get(sensor)
        require(not previous or utc(previous['at']) < t, 'out of order')
        delta = rate = None
        if previous and value is not None and previous['value'] is not None and field != 'pump_running':
            delta = number(value - previous['value'])
            rate = delta/(t-utc(previous['at'])).total_seconds()
        sample = dict(sensor=sensor, asset=asset, at=at, field=field, value=value, unit=rule['unit'],
                      delta=delta, rate_per_s=rate, synthetic=True, simulated_alarm=simulated_alarm)
        self.seen[key] = (value, simulated_alarm)
        self.latest[sensor] = sample
        self.history.append(sample)
        # Any later evidence invalidates an earlier review snapshot for the asset.
        for case in self.incidents.values():
            if case['asset'] == asset and case['state'] == 'READY_FOR_REVIEW':
                case.update(state='ACKNOWLEDGED', review=None)
        if value is not None and not simulated_alarm:
            return None
        target = self.c['asset_registry'][asset]
        dept = rule['department']
        owner = self.roster.get((dept, target['lead']), self.duty)
        recipients = {self.roster.get((dept, a), self.duty) for a in target['sectors']}
        case_id = 'case-'+str(len(self.incidents)+1)
        case = dict(asset=asset, sensor=sensor, owner=owner, department=dept,
                    sectors=target['sectors'][:], at=at, state='OPEN',
                    reason='MISSING' if value is None else 'DEMO_ALARM')
        self.incidents[case_id] = case
        self.outbox.append(dict(id=case_id, recipients=sorted(recipients), **case))
        return case_id

    def assigned(self, case_id, subject):
        case = self.incidents[case_id]
        if not subject or subject != case['owner']:
            raise PermissionError('assigned operator required')
        return case

    def acknowledge(self, case_id, subject):
        case = self.assigned(case_id, subject)
        require(case['state'] == 'OPEN', 'already acknowledged')
        case['state'] = 'ACKNOWLEDGED'

    def review(self, case_id, subject, inspection, at, *, safe, stable, fresh, consistent):
        """External review predicates are synthetic test inputs, not computed safety assertions."""
        case = self.assigned(case_id, subject)
        require(case['state'] == 'ACKNOWLEDGED', 'acknowledge first')
        require(isinstance(inspection,str) and inspection.strip(), 'inspection reference')
        require(all(v is True for v in (safe, stable, fresh, consistent)), 'incomplete evidence')
        asset = case['asset']
        require(self.c['asset_registry'][asset]['kind'] == 'pipe', 'non-pipe procedure pending')
        required = set(self.c['recovery_rules']['required'])
        required.add(self.c['sensor_registry'][case['sensor']]['field'])
        related = [s for s in self.latest.values() if s['asset'] == asset]
        require(all(utc(s['at']) <= utc(at) and s['value'] is not None
                    and not s['simulated_alarm'] for s in related), 'conflicting asset evidence')
        readings = [s for s in related if s['field'] in required]
        require({s['field'] for s in readings} == required, 'missing recovery channel')
        require(all(s['value'] is not None and not s['simulated_alarm'] and
                    utc(s['at']) == utc(at) > utc(case['at']) for s in readings), 'ineligible snapshot')
        case.update(state='READY_FOR_REVIEW', review=dict(subject=subject, inspection=inspection,
                    at=at, synthetic=True))
