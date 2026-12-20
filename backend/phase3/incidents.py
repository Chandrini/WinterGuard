"""Incident policy for v2 records. Uses the Phase 2 session, owner, version and audit model.

v1 synthetic fixtures cannot write a v2 record or supply inspection predicates.
"""
from dataclasses import replace
from datetime import timedelta
import secrets

from backend.limits import CapacityError
from backend.store import IncidentRecord, utc_text, to_json_safe
from .model import identifier, moment, digest
from .monitoring import assess, recovery


class Refusal(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status, self.code = status, code


def require(condition, status=422, code='INVALID_PAYLOAD'):
    if not condition:
        raise Refusal(status, code)


def _change(store, actor, incident, event, detail):
    store.reserve('actions')
    store.cases[incident.incident_id] = incident
    action = dict(incident=incident.incident_id, version=incident.version, subject=actor.subject,
                  event=event, at=utc_text(store.now()), detail=detail)
    store.actions[incident.incident_id, incident.version] = action
    store.audit('V2_' + event, actor.subject, dict(incident=incident.incident_id,
                version=incident.version, state=incident.state, action_hash=digest(action)))
    return incident


def _notify(store, incident, reason):
    recipients = {incident.owner}
    if reason == 'UNSAFE_ACCESS':
        recipients.add(store.current_duty_subject)
    store.outbox.append(dict(incident_id=incident.incident_id, owner=incident.owner,
                             facility=store.site.id, recipients=sorted(recipients),
                             reason=reason, twin_triggered=False, scope=store.site.scope))


def monitor(store, actor, asset, now, *, new_data=False, excursions=()):
    report = assess(store, asset, now)
    active = next((i for i in store.cases.values() if i.asset_id == asset and i.state != 'CLOSED'), None)
    # Do not lose a brief abnormal reading behind a newer sample in the same batch.
    triggers = sorted(set(report['triggers']) | {v.sensor for v in excursions})
    if excursions and report['severity'] != 'WATCH':
        report['severity'] = 'WATCH' if any(r.validation.quality == 'WATCH' for r in excursions) else 'UNCERTAIN'
    if active:
        if active.state in ('INSPECTED', 'READY_FOR_REVIEW') and (
                triggers or new_data or recovery(store, active, now) is None):
            active = replace(active, state='ACKNOWLEDGED', inspection_ref=None,
                             review_snapshot=None, version=active.version + 1)
            _change(store, actor, active, 'EVIDENCE_CHANGED', dict(triggers=triggers))
        return active.incident_id
    if not triggers or not report['health']:
        return None
    if len(store.cases) >= store.retention.cases:
        raise CapacityError('case capacity')
    sector = report['sector']
    department = store.sectors[sector].department
    owner = store.roster.get((department, sector))
    if owner not in store.site.members:
        owner = store.current_duty_subject
    require(owner in store.site.members, 503, 'ROUTING_UNAVAILABLE')
    affected = [key for key, value in report['health'].items() if value != 'VALID']
    inc = IncidentRecord('case-' + secrets.token_hex(12), asset, affected[0] if affected else triggers[0],
                         department, sector, (sector,), owner, 'OPEN', 1, utc_text(now), store.site.id,
                         'live', report['severity'], store.site.scope == 'LAB')
    _change(store, actor, inc, 'ALERT_OPENED', dict(triggers=triggers, owner=owner,
            inputs=sorted({item['id'] for item in report['observed'].values()} | {v.id for v in excursions})))
    _notify(store, inc, report['severity'])
    return inc.incident_id


ACTIONS = {
    'ack': ('OPEN', 'ACKNOWLEDGED', set()),
    'escalate': (None, 'OPEN', {'reason_ref'}),
    'inspect': ('ACKNOWLEDGED', 'INSPECTED', {'reference', 'evidence', 'safe'}),
    'propose': ('INSPECTED', 'READY_FOR_REVIEW', {'resolution'}),
    'confirm': ('READY_FOR_REVIEW', 'CLOSED', {'decision', 'safe'}),
    'reassign': (None, 'OPEN', {'owner', 'reason_ref'}),
}


def act(api, actor, case, action, data, now):
    store = api.store
    before, after, extra = ACTIONS[action]
    require(set(data) == {'operation_id', 'expected_version'} | extra)
    require(type(data['expected_version']) is int and data['expected_version'] > 0)
    if action == 'reassign':
        require(api._duty(actor), 403, 'DUTY_REQUIRED')
    else:
        require(api._can_act(actor, case), 403, 'NOT_ASSIGNED')
    require(data['expected_version'] == case.version, 409, 'STALE_VERSION')
    require(case.state != 'CLOSED' and (before is None or case.state == before), 409, 'INVALID_STATE')
    new = replace(case, version=case.version + 1, state=after)
    detail = {name: data[name] for name in sorted(extra)}
    event = action.upper()
    if action == 'escalate':
        require(identifier(data['reason_ref']))
        new = replace(new, inspection_ref=None, review_snapshot=None)
        _notify(store, new, 'UNSAFE_ACCESS')
    elif action == 'reassign':
        name = data['owner']
        require(identifier(name) and name != case.owner and identifier(data['reason_ref'])
                and name in store.site.members and api._owner_still_authorized(name, case))
        new = replace(new, owner=name, inspection_ref=None, review_snapshot=None)
        detail['previous'] = case.owner
        _notify(store, new, 'REASSIGNED')
    elif action == 'inspect':
        refs = data['evidence']
        require(identifier(data['reference']) and type(data['safe']) is bool and type(refs) is list
                and (1 if data['safe'] else 0) <= len(refs) <= 16 and all(map(identifier, refs)) and len(set(refs)) == len(refs))
        current = {r['id'] for r in assess(store, case.asset_id, now)['observed'].values()}
        require(set(refs) <= current and all(store.observations[key].validation.usable for key in refs),
                422, 'INVALID_EVIDENCE')
        if not data['safe']:
            event = 'UNSAFE_ACCESS'
            new = replace(new, state='ACKNOWLEDGED')
            _notify(store, new, event)
        else:
            require(recovery(store, case, now) is not None, 409, 'RECOVERY_UNPROVEN')
            new = replace(new, inspection_ref=data['reference'])
    elif action in ('propose', 'confirm'):
        snapshot = recovery(store, case, now)
        require(snapshot is not None and case.inspection_ref, 409, 'RECOVERY_UNPROVEN')
        inspected = store.actions[case.incident_id, case.version - int(action == 'confirm')]
        require(inspected['event'] == 'INSPECT' and inspected['subject'] == actor.subject
                and moment(inspected['at']) <= now <= moment(inspected['at']) + timedelta(seconds=store.site.policy.max_gap_s),
                409, 'INSPECTION_EXPIRED')
        if action == 'propose':
            require(identifier(data['resolution']))
            new = replace(new, review_snapshot=snapshot)
        else:
            require(data['decision'] == 'HUMAN_CONFIRM_CLOSURE' and data['safe'] is True, 403, 'DECISION_REQUIRED')
            require(case.review_snapshot and case.review_snapshot['inputs'] == snapshot['inputs'], 409, 'REVIEW_CHANGED')
        detail['evidence'] = snapshot
    return to_json_safe(_change(store, actor, new, event, detail))
