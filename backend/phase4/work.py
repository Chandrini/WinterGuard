"""Independent field task ownership. Evidence is metadata, never unbounded file content."""
from hashlib import sha256
from uuid import uuid4
import re

from backend.store import utc_text
from backend.phase3.incidents import act, require
from backend.phase3.monitoring import assess
from backend.phase3.model import CHANNELS, digest, identifier, moment, number
from .events import emit


def eligible(store, case, subject):
    return (subject in store.site.members and subject != case.owner
            and any(name == subject and sec == case.lead_sector and dept != 'supervision'
                    for (dept, sec), name in store.roster.items()))


def visible(api, actor, task):
    s = api.store
    case = s.cases[task['case']]
    return (api._duty(actor) or api._can_act(actor, case) or
            task['state'] != 'SUPERSEDED' and actor.is_human and actor.subject == task['worker']
            and eligible(s, case, actor.subject)
            and api._rostered(actor, actor.department, case.lead_sector))


def save(store, actor, task, action, detail=None):
    require(len(store.task_changes) < 5000, 507, 'TASK_CAPACITY')
    key, version = task['id'], task['version']
    record = dict(id=key, version=version, state=task['state'], worker=task['worker'],
                  at=utc_text(store.now()), subject=actor.subject, action=action, detail=detail)
    store.tasks[key] = task
    store.task_changes[key, version] = record
    body = dict(id=key, case=task['case'], version=version, state=task['state'])
    emit(store, 'TASK_CHANGED', task['asset'], 'inspection', body)
    store.audit('WORKER_'+action.upper(), actor.subject, dict(task=key, hash=digest(record)))
    return body


def assign(api, actor, data, now):
    store = api.store
    require(api._duty(actor), 403, 'DUTY_REQUIRED')
    require(set(data) == {'case', 'worker', 'operation_id', 'due', 'expected_version'} and identifier(data['case']))
    case = api._case(actor, data['case'])
    require(type(data['expected_version']) is int and data['expected_version'] == case.version, 409, 'STALE_VERSION')
    require(case.state == 'ACKNOWLEDGED', 409, 'INVALID_STATE')
    form = store.forms.get(case.asset_id)
    require(form and 1 <= len(form) <= 16 and len(set(form)) == len(form) and all(map(identifier, form)), 422, 'FORM_UNAVAILABLE')
    require(identifier(data['worker']) and eligible(store, case, data['worker']), 422, 'INELIGIBLE_WORKER')
    require(len(store.tasks) < 512, 507, 'TASK_CAPACITY')
    require(not any(task['case'] == case.incident_id and task['state'] not in ('COMPLETED', 'SUPERSEDED')
                    for task in store.tasks.values()), 409, 'ACTIVE_TASK')
    if data['due'] is not None:
        require(moment(data['due']) > now)
    task = dict(id=uuid4().hex, case=case.incident_id, asset=case.asset_id, facility=store.site.id,
                worker=data['worker'], due=data['due'], form=list(form), state='ASSIGNED', version=1,
                created=utc_text(now), case_version=case.version, submission=None,
                provenance='SIMULATED' if store.site.scope == 'LAB' else 'REAL')
    store.outbox.append(dict(task=task['id'], incident_id=case.incident_id, recipients=[task['worker']],
                             reason='WORKER_ASSIGNED', scope=store.site.scope))
    return save(store, actor, task, 'assign')


def available(store, task, now):
    # Limit task-only readers to this asset and the current live IDs. They cannot
    # change the validation result, modify measurements or mark these IDs reviewed.
    if task['state'] in ('SUPERSEDED', 'COMPLETED'):
        return []
    report = assess(store, task['asset'], now)
    return [dict(sensor=k, kind=store.sensors[k].kind, id=row['id'], quality=row['quality'],
                 provenance=row['source_provenance'], at=row['observed_at'])
            for k, row in report['observed'].items()]


def submission(store, task, actor, data, now):
    require(isinstance(data['answers'], dict) and set(data['answers']) == set(task['form'])
            and all(v in ('OK', 'ISSUE', 'NOT_OBSERVED') for v in data['answers'].values()))
    require(type(data['safe']) is bool and type(data['observation']) is str and 0 < len(data['observation'].strip()) <= 400)
    require(moment(task['began']) <= moment(data['at']) <= now)
    refs = data['measurements']
    require(isinstance(refs, list) and len(refs) <= 16 and all(map(identifier, refs)) and len(set(refs)) == len(refs))
    for key in refs:
        r = store.observations.get(key)
        require(r and r.stream == 'live' and r.asset == task['asset'] and r.observed_at <= data['at'], 422, 'EVIDENCE_MISMATCH')
    evidence = data['evidence']
    require(type(evidence) is dict and set(evidence) == {'ref', 'sha256', 'type', 'bytes'} and identifier(evidence['ref'])
            and evidence['type'] in ('PHOTO', 'DOCUMENT', 'FIELD_NOTE') and type(evidence['bytes']) is int
            and 0 < evidence['bytes'] <= 20000000 and isinstance(evidence['sha256'], str)
            and re.fullmatch('[0-9a-f]{64}', evidence['sha256']))
    integrity = 'External bytes not inspected. Custodian hash asserted; local metadata hashed.'
    if evidence['type'] == 'FIELD_NOTE':
        content = data['observation'].encode('utf-8')
        require(evidence['bytes'] == len(content) and evidence['sha256'] == sha256(content).hexdigest(),
                422, 'NOTE_INTEGRITY')
        integrity = 'UTF-8 note length and digest verified; local metadata hashed.'
    field = data['readings']
    require(type(field) is list and len(field) <= 8)
    annotations = []
    for row in field:
        require(isinstance(row, dict) and set(row) == {'kind', 'value', 'unit', 'basis'} and identifier(row['kind'])
                and row['kind'] in CHANNELS and type(row['unit']) is str and number(row['value']))
        channel = CHANNELS[row['kind']]
        require(row['basis'] == channel.basis)
        normalized = channel.normalize(row['value'], row['unit'])
        annotations.append(dict(row, normalized=normalized, canonical_unit=channel.unit,
                                usable_for_physics=False, quality='UNVERIFIED_MANUAL',
                                provenance=task['provenance']))
    body = dict(case=task['case'], task=task['id'], asset=task['asset'], facility=store.site.id,
                worker=actor.subject, submitted_at=utc_text(now), inspection_at=data['at'],
                provenance=task['provenance'], safe=data['safe'], checks=data['answers'],
                observation=data['observation'], evidence=evidence, measurements=refs, readings=annotations,
                integrity=integrity)
    key = digest(body)
    require(key not in store.submissions, 409, 'DUPLICATE_SUBMISSION')
    store.submissions[key] = body
    emit(store, 'INSPECTION_SUBMITTED', task['asset'], 'inspection', dict(task=task['id'], hash=key))
    return key


def change(api, actor, task, action, data, now):
    s = api.store
    case = s.cases[task['case']]
    require(type(data.get('expected_version')) is int and data['expected_version'] == task['version'], 409, 'STALE_VERSION')
    require(case.state == 'ACKNOWLEDGED' and task['case_version'] == case.version, 409, 'CASE_CHANGED')
    extras = {'reassign':{'worker', 'reason_ref'}, 'return':{'reason_ref'}, 'approve':{'case_version'},
              'submit':{'at', 'safe', 'observation', 'evidence', 'answers', 'measurements', 'readings'}}
    require(set(data) == {'operation_id', 'expected_version'}|extras.get(action, set()))
    new = dict(task, version=task['version']+1)
    if action in ('accept', 'begin', 'submit'):
        require(actor.is_human and actor.subject == task['worker'] and eligible(s, case, actor.subject), 403, 'NOT_ASSIGNED')
    elif action == 'reassign':
        require(api._duty(actor), 403, 'DUTY_REQUIRED')
    else:
        require(api._can_act(actor, case) and actor.subject != task['worker'], 403, 'NOT_ASSIGNED')
    previous = {'accept':('ASSIGNED',), 'begin':('ACCEPTED', 'RETURNED'), 'submit':('IN_PROGRESS',),
                'review':('SUBMITTED',), 'return':('UNDER_REVIEW',), 'approve':('UNDER_REVIEW',),
                'reassign':('ASSIGNED', 'ACCEPTED', 'IN_PROGRESS', 'SUBMITTED', 'UNDER_REVIEW', 'RETURNED')}
    require(task['state'] in previous[action], 409, 'INVALID_STATE')
    new['state'] = {'accept':'ACCEPTED', 'begin':'IN_PROGRESS', 'submit':'SUBMITTED',
                    'review':'UNDER_REVIEW', 'return':'RETURNED', 'approve':'COMPLETED', 'reassign':'ASSIGNED'}[action]
    detail = None
    if action in ('return', 'reassign'):
        require(identifier(data['reason_ref']))
        detail = data['reason_ref']
        new['reason_ref'] = detail
    if action == 'begin':
        new['began'] = utc_text(now)
    elif action == 'reassign':
        require(identifier(data['worker']) and data['worker'] != task['worker'] and eligible(s, case, data['worker']))
        new.update(worker=data['worker'], submission=None, began=None)
        s.outbox.append(dict(task=task['id'], incident_id=case.incident_id, recipients=[data['worker']],
                             reason='WORKER_REASSIGNED', scope=s.site.scope))
    elif action == 'submit':
        detail = submission(s, task, actor, data, now)
        new['submission'] = detail
        if not data['safe']:
            emit(s, 'ALERT_GENERATED', task['asset'], 'inspection',
                 dict(case=case.incident_id, task=task['id'], reason='UNSAFE_ACCESS'))
            s.outbox.append(dict(task=task['id'], incident_id=case.incident_id,
                                 recipients=sorted({case.owner, s.current_duty_subject}), reason='UNSAFE_ACCESS', scope=s.site.scope))
    elif action == 'approve':
        require(type(data['case_version']) is int and data['case_version'] == case.version, 409, 'STALE_VERSION')
        record = s.submissions[task['submission']]
        require(digest(record) == task['submission'] and record['safe'] and record['worker'] == task['worker']
                and all(x == 'OK' for x in record['checks'].values()), 409, 'EVIDENCE_INCOMPLETE')
        require(record['measurements'] and s.site.policy.max_gap_s
                and 0 <= (now-moment(record['inspection_at'])).total_seconds() <= s.site.policy.max_gap_s,
                409, 'INSPECTION_EXPIRED')
        kinds = {s.observations[key].kind for key in record['measurements']}
        require(set(s.site.policy.recovery) <= kinds, 409, 'RECOVERY_SIGNALS_REQUIRED')
        # Existing server revalidates ownership, measured hold and current evidence again.
        inspection = dict(operation_id=data['operation_id'], expected_version=case.version,
                          reference=task['submission'], safe=True, evidence=record['measurements'])
        act(api, actor, case, 'inspect', inspection, now)
        new['reviewer'] = actor.subject
        detail = task['submission']
    return save(s, actor, new, action, detail)


def check_case_action(api, actor, case, action):
    if case.asset_id not in api.store.forms:
        return
    if action == 'inspect':
        require(False, 409, 'TASK_REVIEW_REQUIRED')
    if action in ('propose', 'confirm'):
        require(any(t['case'] == case.incident_id and t['state'] == 'COMPLETED' and t['reviewer'] == actor.subject
                    and t['submission'] == case.inspection_ref and t['worker'] != actor.subject
                    for t in api.store.tasks.values()), 409, 'TASK_REVIEW_REQUIRED')
