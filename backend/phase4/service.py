"""Additional v2 routes. All HTTP/adapter writes share the Phase 3 unit of work."""
from copy import deepcopy
from http.server import ThreadingHTTPServer
from threading import BoundedSemaphore

from backend.api import ApiResponse, _err
from backend.limits import AuditError, CapacityError, encoded_size
from backend.store import to_json_safe
from backend.phase3.service import Phase3API, method as prior_method, _page
from backend.phase3.incidents import Refusal, require
from backend.phase3.model import digest, identifier, moment
from . import streams, diagnostics, events, twin, work

ADDITIONS = {'virtual', 'streams', 'runs', 'tasks', 'snapshots'}
ACTIONS = {'streams':{'start', 'pause', 'resume', 'stop', 'cancel', 'restart', 'speed', 'fault', 'tick'},
           'runs':{'start', 'cancel', 'replay'},
           'tasks':{'accept', 'begin', 'submit', 'review', 'return', 'approve', 'reassign'}}


def route(parts):
    prior = prior_method(parts)
    if prior:
        return prior
    if len(parts) < 3 or parts[0] != 'v2' or not all(map(identifier, parts)):
        return None
    name, tail = parts[2], parts[3:]
    if (name in ADDITIONS and not tail) or (len(tail) == 2 and tail[-1] in ACTIONS.get(name, ())):
        return 'POST'
    if len(tail) == 1 and name in ('streams', 'runs', 'tasks', 'snapshots', 'diagnostics', 'twin', 'feed', 'measurements'):
        return 'GET'
    if len(tail) == 2 and name in ('events', 'audit', 'virtual', 'tasks', 'streams', 'runs'):
        return 'GET'
    if len(tail) == 3 and (name in ('streams', 'diagnostics', 'tasks') or name == 'runs' and tail[1] == 'compare'):
        return 'GET'
    if name == 'cases' and len(tail) == 4 and tail[1] == 'analyses':
        return 'GET'
    return None


class OperationsHTTP(ThreadingHTTPServer):
    """Bound handler creation at the acceptor. No unbounded executor queue."""
    daemon_threads = False
    max_handlers = 16
    request_queue_size = 16

    def __init__(self, *args, **kwargs):
        self.handler_slots = BoundedSemaphore(self.max_handlers)
        super().__init__(*args, **kwargs)

    def process_request(self, request, address):
        # At capacity the one acceptor waits for a slot, not a new handler.
        self.handler_slots.acquire()
        try:
            super().process_request(request, address)
        except BaseException:
            self.handler_slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.handler_slots.release()


class Phase4API(Phase3API):
    http_server_class = OperationsHTTP
    v2_method = staticmethod(route)
    serve_feed = events.send_feed

    def __init__(self, store, *, archive_adapter=None):
        super().__init__(store, store.parameters, store.choices)
        self.archive_adapter = archive_adapter
        if archive_adapter is not None:
            if (store.site.scope != 'ARCHIVE' or store.site.id != store.hansville.facility_id
                    or store.hansville != archive_adapter.archive.site or store.sensors):
                raise ValueError('wrong archive binding')
            self.v2_method = self._archive_method

    @staticmethod
    def _archive_method(parts):
        if len(parts) >= 3 and parts[0] == 'v2' and all(map(identifier, parts)):
            if parts[2] == 'archive' and len(parts) in (3, 8):
                return 'GET'
            if parts[2] == 'archive-experiments' and len(parts) == 3:
                return 'POST'
        return route(parts)

    def _access(self, actor, name):
        if name in ('archive', 'archive-experiments'):
            return self.archive_adapter is not None and self._duty(actor)
        if super()._access(actor, name):
            return True
        if name == 'tasks' and actor.is_human:
            return any(self._rostered(actor, actor.department, k) for k in self.store.sectors)
        if name in ('events', 'feed') and actor.is_human:
            return any(work.visible(self, actor, t) for t in self.store.tasks.values())
        return False

    def v2(self, actor, verb, path, data=None):
        parts = path.strip('/').split('/') if isinstance(path, str) else []
        if not (verb == 'POST' and len(parts) == 5 and parts[2] == 'runs' and parts[4] == 'start'):
            return super().v2(actor, verb, path, data)
        # A committed claim is externally visible before the bounded solve. Never
        # wait behind another solve or run a historical receipt twice.
        with self.store.lock:
            receipt = super().v2(actor, verb, path, data)
            if receipt.status_code != 201:
                return receipt
            # The authorized begin transition checked availability inside this same lock.
            if not self.store.runner.acquire(blocking=False):
                return _err(503, 'PUBLICATION_UNAVAILABLE', 'inspect run state')
        try:
            twin.execute(self, actor, receipt.body['id'])
            return receipt
        except (AuditError, CapacityError):
            return _err(503, 'PUBLICATION_UNAVAILABLE', 'inspect run state')
        except Exception:
            return _err(500, 'INTERNAL_ERROR', 'request failed')
        finally:
            self.store.runner.release()

    def _read(self, actor, name, tail, now):
        s = self.store
        if name == 'archive':
            if not tail:
                return self.archive_adapter.describe()
            revision, family, selector, offset, limit = tail
            archive = self.archive_adapter.archive
            require(revision == archive.revision, 409, 'ARCHIVE_REVISION')
            _page([], offset, limit)
            require(family in archive.summary()['counts_by_family'] and
                    (selector == 'all' or selector in archive.ids), 404, 'NOT_FOUND')
            return archive.page(family, selector, int(offset), int(limit))
        if name == 'cases' and len(tail) == 4:
            case = self._case(actor, tail[0])
            links = [dict(run=r['id'], scope=r['scope'], state=r['state'], scenario=r['configuration']['scenario'],
                          result_digest=r['result_digest'], provenance='SIMULATED', shared_inputs=refs,
                          use='conditional component context only; not closure evidence')
                     for r in s.runs.values() for key, refs in r.get('case_links', {}).items()
                     if key == case.incident_id]
            return _page(links, *tail[2:])
        if name in ('events', 'feed'):
            return events.page(self, actor, tail[0], tail[1] if len(tail) > 1 else '25')
        if name == 'tasks':
            if len(tail) == 2:
                return _page([t for t in s.tasks.values() if work.visible(self, actor, t)], *tail)
            task = s.tasks.get(tail[0])
            require(task and work.visible(self, actor, task), 403, 'UNAVAILABLE_RESOURCE')
            history = [row for (k, _), row in s.task_changes.items() if k == task['id']]
            if len(tail) == 3:
                if tail[1] != 'evidence':
                    return _page(history, *tail[1:])
                record = s.submissions.get(tail[2])
                require(record and record['task'] == task['id'], 403, 'UNAVAILABLE_RESOURCE')
                return dict(submission=record, hash=tail[2])
            return dict(task=task, changes=history[-32:], submission=s.submissions.get(task['submission']),
                        current_evidence=work.available(s, task, now))
        if name == 'diagnostics':
            sensor = s.sensors.get(tail[0])
            require(sensor, 403, 'UNAVAILABLE_RESOURCE')
            self._asset(actor, sensor.asset)
            if len(tail) == 3:
                return _page([r for r in s.diagnostic_history.values() if r['sensor'] == sensor.id], *tail[1:])
            return diagnostics.current(s, sensor.id, now)
        if name == 'measurements':
            row = s.observations.get(tail[0])
            require(row, 403, 'UNAVAILABLE_RESOURCE')
            self._asset(actor, row.asset)
            return dict(measurement=to_json_safe(row), generation=s.generated.get(row.id))
        if name == 'twin':
            if tail[0] == 'network':
                require(self._duty(actor), 403, 'DUTY_REQUIRED')
            else:
                self._asset(actor, tail[0])
            state = twin.capture(s, tail[0], now)
            if not self._duty(actor):
                # A sector view is not a facility topology or registry export.
                return to_json_safe({k:v for k, v in state.items() if k in
                                     ('asset', 'target', 'facility', 'at', 'scope', 'observations', 'operating', 'diagnostics', 'holds')})
            return to_json_safe(state)
        if name not in ADDITIONS | {'audit'}:
            return super()._read(actor, name, tail, now)
        require(self._duty(actor), 403, 'DUTY_REQUIRED')
        if name == 'audit':
            return dict(_page(s.audit_log, *tail), intact=s.verify_audit_chain()[0])
        if name == 'virtual':
            return _page(list(s.virtual.values()), *tail)
        if name == 'streams' and len(tail) == 3:
            require(tail[0] in s.streams, 404, 'NOT_FOUND')
            return _page([v for v in s.frames.values() if v['id'] == tail[0]], *tail[1:])
        if name == 'runs' and len(tail) == 2 and tail[1] == 'interventions':
            require(tail[0] in s.runs, 404, 'NOT_FOUND')
            return twin.interventions(s.runs[tail[0]], s, now)
        if len(tail) == 2:
            records = [twin.summary(x) for x in s.runs.values()] if name == 'runs' else list(s.streams.values())
            return _page(records, *tail)
        if name == 'runs' and len(tail) == 3:
            require(tail[0] in s.runs and tail[2] in s.runs, 404, 'NOT_FOUND')
            return twin.compare(s.runs[tail[0]], s.runs[tail[2]])
        row = getattr(s, name).get(tail[0])
        require(row, 404, 'NOT_FOUND')
        return to_json_safe(row)

    def before_sweep(self, asset, now):
        diagnostics.evaluate(self.store, asset, now)

    def before_case_action(self, actor, case, action):
        work.check_case_action(self, actor, case, action)

    def on_ingested(self, rows, results, stream, adapter, touched, now):
        s = self.store
        arrivals = {}
        for result, row in zip(results, rows):
            sid = row.get('sensor') if isinstance(row, dict) else None
            sensor = s.sensors.get(sid) if identifier(sid) else None
            status = result['status']
            kind = ('MEASUREMENT_DUPLICATE' if status == 'DUPLICATE' else 'MEASUREMENT_REJECTED'
                    if status in ('REJECTED', 'QUARANTINED') else 'MEASUREMENT_RECEIVED')
            recorded = s.observations.get(result['id'])
            events.emit(s, kind, sensor.asset if sensor else None, adapter,
                        dict(sensor=sensor.id if sensor else None, id=result['id'], status=status,
                             observation_provenance=recorded.provenance if recorded else 'UNAVAILABLE',
                             value_provenance=recorded.value_provenance if recorded else 'UNAVAILABLE',
                             flags=result['flags'], stream=stream))
            if sensor and stream == 'live':
                arrivals.setdefault(sid, []).append(result)
                if status != 'DUPLICATE':
                    touched.setdefault(sensor.asset, [])
        for asset in sorted({s.sensors[k].asset for k in arrivals}):
            diagnostics.evaluate(s, asset, now, arrivals)

    def ingest_virtual(self, actor, packet, now):
        # Called solely inside the outer, authenticated and rate-limited tick.
        require(self.store._depth and self.store.site.scope == 'LAB' and self._duty(actor), 403, 'LAB_ONLY')
        result = super()._write(actor, 'batches', [], packet, 'VIRTUAL', now, None)
        require(result.status_code == 201, 409, 'FRAME_CONFLICT')
        return result.body

    def _publish_actions(self, before, actor):
        s = self.store
        kinds = {'ALERT_OPENED':('ALERT_GENERATED', 'INCIDENT_CREATED', 'INCIDENT_ASSIGNED'),
                 'ACK':('ALERT_ACKNOWLEDGED',), 'REASSIGN':('INCIDENT_ASSIGNED',),
                 'INSPECT':('INCIDENT_REVIEWED',), 'PROPOSE':('RECOVERY_PROPOSED',),
                 'CONFIRM':('INCIDENT_CLOSED',), 'UNSAFE_ACCESS':('ALERT_GENERATED',),
                 'ESCALATE':('ALERT_GENERATED',), 'EVIDENCE_CHANGED':('REVIEW_INVALIDATED',)}
        for action in list(s.actions.values())[before:]:
            case = s.cases[action['incident']]
            for kind in kinds.get(action['event'], ()):
                events.emit(s, kind, case.asset_id, 'cases', dict(case=case.incident_id, version=action['version']))
            if action['event'] in ('REASSIGN', 'ESCALATE'):
                for task in list(s.tasks.values()):
                    if task['case'] == case.incident_id and task['state'] not in ('COMPLETED', 'SUPERSEDED'):
                        work.save(s, actor, dict(task, state='SUPERSEDED', version=task['version']+1), 'supersede')

    def _write(self, actor, name, tail, data, adapter, now, source_digest):
        s = self.store
        before = len(s.actions)
        if name not in ADDITIONS and name != 'archive-experiments':
            reply = super()._write(actor, name, tail, data, adapter, now, source_digest)
        else:
            reply = self._extension(actor, name, tail, data, now)
        self._publish_actions(before, actor)
        return reply

    def _extension(self, actor, name, tail, data, now):
        s = self.store
        op = data.get('operation_id')
        require(identifier(op))
        if name == 'tasks' and tail:
            task = s.tasks.get(tail[0])
            require(task and work.visible(self, actor, task), 403, 'UNAVAILABLE_RESOURCE')
        else:
            require(self._duty(actor), 403, 'DUTY_REQUIRED')
        if name in ('streams', 'virtual'):
            require(s.site.scope == 'LAB', 403, 'LAB_ONLY')
        fingerprint = digest(['v2-operations', name, tail, data])
        key = actor.subject, op
        prior = s.operation_ids.get(key)
        if prior:
            require(name != 'tasks' and prior.get('v4') == fingerprint, 409, 'OPERATION_CONFLICT')
            return ApiResponse(200, deepcopy(prior['receipt']))
        if name == 'archive-experiments':
            require(len(s.operation_ids) < s.max_operations, 507, 'STORE_FULL')
        try:
            result = self._change(actor, name, tail, data, now)
        except (ValueError, OverflowError):
            raise Refusal(422, 'INVALID_PAYLOAD') from None
        require(encoded_size(result) <= 65536, 507, 'STORE_FULL')
        s.operation_ids[key] = dict(v4=fingerprint, receipt=deepcopy(result))
        s.audit('P4_'+name.upper(), actor.subject, dict(site=s.site.id, action=tail[-1] if tail else 'create',
                                                     scope=s.site.scope, request=fingerprint, result=digest(result)))
        return ApiResponse(201, deepcopy(result))

    def _change(self, actor, name, tail, data, now):
        s = self.store
        if name == 'archive-experiments':
            require(data.get('revision') == self.archive_adapter.archive.revision, 409, 'ARCHIVE_REVISION')
            return twin.create(self, actor, data, now, archive=True)
        if name == 'virtual':
            return streams.register(self, actor, data, now)
        if name == 'streams':
            if not tail:
                return streams.create(s, actor, data)
            if tail[1] == 'tick':
                require(set(data) == {'operation_id'})
                return streams.tick(self, actor, tail[0], now)
            return streams.control(s, actor, *tail, data, now)
        if name == 'snapshots':
            require(set(data) == {'operation_id', 'target', 'as_of'} and identifier(data['target']))
            at = now if data['as_of'] is None else moment(data['as_of'])
            require(at <= now)
            return dict(snapshot=twin.checkpoint(s, data['target'], at))
        if name == 'runs':
            if not tail:
                return twin.create(self, actor, data, now)
            require(tail[0] in s.runs, 404, 'NOT_FOUND')
            return twin.change(self, actor, s.runs[tail[0]], tail[1], data, now)
        if not tail:
            return work.assign(self, actor, data, now)
        return work.change(self, actor, s.tasks[tail[0]], tail[1], data, now)
