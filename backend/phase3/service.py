"""Opt-in v2 API on the existing local session, transaction and AV-01 transport."""
from copy import deepcopy
import csv
import re
from types import MappingProxyType

from backend.api import ApiResponse, BackendAPI, _err
from backend.limits import (AuditError, CapacityError, MAX_BODY_BYTES, encoded_size, within_limits)
from backend.store import to_json_safe, utc_text
from . import calibration, pilot
from .forecast import component
from .topology import NetworkBridge, fixture_graph, reference_screen
from .incidents import ACTIONS, Refusal, act, monitor, require
from .ingestion import CSVMapping, MAX_BATCH, ingest
from .model import digest, identifier, moment
from .monitoring import assess

POST = {'measurements', 'batches', 'imports', 'sweep', 'forecast', 'fit', 'validate', 'backtest'}
GET = {'registry', 'topology', 'readiness', 'parameters', 'reference'}


def method(parts):
    if len(parts) < 3 or parts[0] != 'v2' or not all(map(identifier, parts)):
        return None
    name, tail = parts[2], parts[3:]
    if not tail and name in GET:
        return 'GET'
    if not tail and name in POST:
        return 'POST'
    if name == 'cases' and len(tail) == 2:
        if tail[1] in ACTIONS:
            return 'POST'
        return 'GET' if all(v.isdigit() for v in tail) else None
    if (len(tail) == 1 and name in ('assessment', 'sector', 'cases', 'studies', 'imports')
            or len(tail) == 4 and name == 'history'):
        return 'GET'
    return None


def _page(records, offset, limit):
    require(re.fullmatch('[0-9]{1,6}', offset) and re.fullmatch('[0-9]{1,2}', limit) and 1 <= int(limit) <= 50)
    start, end = int(offset), int(offset) + int(limit)
    return dict(items=to_json_safe(records[start:end]), next_offset=end if len(records) > end else None)


class Phase3API(BackendAPI):
    v2_method = staticmethod(method)

    def __init__(self, store, parameters=(), options=None):
        super().__init__(store)
        self.base = 'v2/' + store.site.id + '/'
        self.parameters = MappingProxyType({(p.asset, p.version): p for p in parameters})
        if (len(self.parameters) != len(parameters) or len(parameters) > 64
                or any(p.facility != store.site.id or p.asset not in store.graph.targets for p in parameters)):
            raise ValueError('parameter scope/version mismatch')
        self.options = MappingProxyType({k: tuple(v) for k, v in (options or {}).items()})
        if any(k not in store.graph.targets or len(v) > 16 for k, v in self.options.items()):
            raise ValueError('option scope or size')

    def _route(self, actor, sector):
        definition = self.store.sectors.get(sector)
        return self._duty(actor) or (definition and self._rostered(actor, definition.department, sector))

    def _asset(self, actor, key):
        item = self.store.graph.targets.get(key)
        require(item and self._route(actor, item.sector), 403, 'UNAVAILABLE_RESOURCE')
        return item

    def _case(self, actor, key):
        case = self.store.cases.get(key)
        require(case and self._route(actor, case.lead_sector), 403, 'UNAVAILABLE_RESOURCE')
        return case

    def _rate(self, actor, group, now, limit):
        key = actor.subject, group
        recent = [t for t in self.store.attempts.get(key, ()) if (now - t).total_seconds() < 60]
        require(len(recent) < limit, 429, 'RATE_LIMITED')
        self.store.attempts[key] = recent + [now]

    def receive_mqtt(self, actor, row):
        sensor, event = row.get('sensor'), row.get('event')
        packet = {'operation_id': digest(['mqtt', sensor, event]), 'row': row}
        return self._call(actor, 'POST', self.base + 'measurements', packet, 'MQTT')

    def import_csv(self, actor, operation_id, dataset, mapping: CSVMapping, data):
        # Trusted local file adapter, not an HTTP upload. Authenticate before CSV parsing.
        try:
            denied = self._authenticate(actor)
            if denied:
                return denied
            if not self._duty(actor) or actor.subject not in self.store.site.members:
                return _err(403, 'DUTY_REQUIRED', 'request not accepted')
        except AuditError:
            return _err(503, 'AUDIT_UNAVAILABLE', 'audit unavailable')
        if not isinstance(mapping, CSVMapping):
            return _err(422, 'INVALID_IMPORT', 'invalid mapping')
        if not isinstance(data, str) or len(data) > MAX_BODY_BYTES:
            return _err(413, 'BODY_TOO_LARGE', 'import limit')
        try:
            rows = mapping.parse(data)
        except (ValueError, csv.Error):
            return _err(422, 'INVALID_IMPORT', 'invalid import; no rows written')
        return self._call(actor, 'POST', self.base + 'imports',
                          dict(operation_id=operation_id, dataset=dataset, rows=rows), 'CSV',
                          source_digest=digest([data, mapping.columns, mapping.timestamp_format]))

    def v2(self, actor, verb, path, data=None):
        return self._call(actor, verb, path, data, 'REST')

    def _call(self, actor, verb, path, data, adapter, source_digest=None):
        s = self.store
        try:
            require(isinstance(path, str) and len(path) <= 512)
            parts = path.strip('/').split('/')
            allowed = self.v2_method(parts)
            require(allowed, 404, 'NOT_FOUND')
            require(verb == allowed, 405, 'METHOD_NOT_ALLOWED')
            require(data is None if verb == 'GET' else isinstance(data, dict) and within_limits(data))
            payload = deepcopy(data)
            with s.lock:
                denied = self._authenticate(actor)
                if denied:
                    return denied
                require(parts[1] == s.site.id and actor.subject in s.site.members, 403, 'UNAVAILABLE_RESOURCE')
                require(self._access(actor, parts[2]), 403, 'NOT_AUTHORIZED')
                now = s.now()
                self._rate(actor, 'all', now, s.retention.requests_per_minute)
                name, tail = parts[2], parts[3:]
                if verb == 'GET':
                    return ApiResponse(200, deepcopy(self._read(actor, name, tail, now)))
                with s.transaction(*s.maps):
                    result = self._write(actor, name, tail, payload, adapter, now, source_digest)
                    require(s.sessions.check(actor) == 'ok', 403, 'SESSION_EXPIRED')
                    return result
        except Refusal as error:
            return _err(error.status, error.code, 'request not accepted')
        except CapacityError:
            return _err(507, 'STORE_FULL', 'local storage limit reached')
        except AuditError:
            return _err(503, 'AUDIT_UNAVAILABLE', 'audit unavailable')
        except Exception:
            return _err(500, 'INTERNAL_ERROR', 'request failed')

    def _access(self, actor, name):
        return self._duty(actor) or any(self._route(actor, key) for key in self.store.sectors)

    def _read(self, actor, name, tail, now):
        s = self.store
        if name == 'registry':
            assets = [a for a in s.graph.targets.values() if self._route(actor, a.sector)]
            keys = {a.id for a in assets}
            return dict(facility=s.site.id, scope=s.site.scope, assets=to_json_safe(assets),
                        sensors=[dict(sensor=r.id, asset=r.asset, kind=r.kind, provenance=r.provenance,
                                      freshness_s=r.freshness_s, policy_ref=r.policy_ref)
                                 for r in s.sensors.values() if r.asset in keys])
        if name == 'assessment':
            asset = self._asset(actor, tail[0])
            state = assess(s, asset.id, now)
            if self._duty(actor):
                links = s.graph.potentially_connected(asset.id)
                state['connectivity_review'] = dict(
                    assets=links, sectors=sorted({s.graph.targets[k].sector for k in links if s.graph.targets[k].sector}),
                    interpretation='possible shared exposure only; no cascade forecast')
            return state
        if name == 'sector':
            key = tail[0]
            require(key in s.sectors and self._route(actor, key), 403, 'UNAVAILABLE_RESOURCE')
            assets = [a.id for a in s.graph.targets.values() if a.sector == key and a.status == 'ACTIVE']
            states = {a: assess(s, a, now)['severity'] for a in assets}
            return dict(sector=key, assets=states, at=utc_text(now), scope=s.site.scope)
        if name == 'history':
            key, stream, offset, limit = tail
            self._asset(actor, key)
            records = [r for r in s.observations.values() if r.asset == key and r.stream == stream]
            return _page(records, offset, limit)
        if name == 'cases':
            if len(tail) == 2:
                return _page([i for i in s.cases.values() if self._route(actor, i.lead_sector)], *tail)
            case = self._case(actor, tail[0])
            actions = [r for (key, _), r in s.actions.items() if key == case.incident_id]
            return dict(incident=to_json_safe(case), actions=actions[-20:], action_count=len(actions))
        require(self._duty(actor), 403, 'DUTY_REQUIRED')
        if name == 'topology':
            return dict(graph=to_json_safe(s.graph), completeness=s.graph.inspect())
        if name == 'reference':
            require(s.site.scope == 'ARCHIVE' and s.site.id == s.hansville.facility_id, 403, 'UNAVAILABLE_RESOURCE')
            return reference_screen(s.hansville)
        if name == 'readiness':
            return pilot.readiness()
        if name == 'parameters':
            return dict(sets=to_json_safe(tuple(self.parameters.values())))
        collection = s.studies if name == 'studies' else s.imports
        require(tail[0] in collection, 404, 'NOT_FOUND')
        return collection[tail[0]]

    def _authorize_rows(self, actor, rows, adapter):
        require(type(rows) is list and 1 <= len(rows) <= MAX_BATCH)
        for row in rows:
            if not isinstance(row, dict) or not identifier(row.get('sensor')):
                continue
            sensor = self.store.sensors.get(row['sensor'])
            if not sensor and self._duty(actor):
                continue  # explicit UNKNOWN_SENSOR row, never stored as evidence
            require(sensor and actor.subject == sensor.publisher, 403, 'UNAVAILABLE_RESOURCE')
            self._asset(actor, sensor.asset)
            if 'replaces' in row:
                require(self._duty(actor) and adapter != 'MQTT', 403, 'DUTY_REQUIRED')

    def _write(self, actor, name, tail, data, adapter, now, source_digest):
        s = self.store
        op = data.get('operation_id')
        require(identifier(op))
        stream = 'live'
        if name == 'measurements':
            require(set(data) == {'operation_id', 'row'})
            rows = [data['row']]
            self._authorize_rows(actor, rows, adapter)
        elif name in ('batches', 'imports'):
            if name == 'imports':
                require(self._duty(actor), 403, 'DUTY_REQUIRED')
                stream = data.get('dataset')
                require(identifier(stream) and stream != 'live')
                require(set(data) == {'operation_id', 'dataset', 'rows'})
            else:
                require(set(data) == {'operation_id', 'rows'})
            rows = data['rows']
            self._authorize_rows(actor, rows, adapter)
        elif name == 'cases':
            case = self._case(actor, tail[0])
            require(self._duty(actor) if tail[1] == 'reassign' else self._can_act(actor, case), 403, 'NOT_ASSIGNED')
        else:
            require(self._duty(actor), 403, 'DUTY_REQUIRED')
        key = actor.subject, op
        fingerprint = digest([name, tail, data, adapter, source_digest])
        old = s.operation_ids.get(key)
        if old:
            require(name != 'cases' and old.get('v2') == fingerprint, 409, 'OPERATION_CONFLICT')
            # Identical, currently authorized retry returns the original immutable receipt only.
            return ApiResponse(200, deepcopy(old['receipt']))
        require(len(s.operation_ids) < s.max_operations, 507, 'STORE_FULL')
        if name in ('measurements', 'batches', 'imports'):
            receipt = self._batch(actor, rows, stream, adapter, now, fingerprint, source_digest)
        elif name == 'cases':
            if hasattr(self, 'before_case_action'):
                self.before_case_action(actor, case, tail[1])
            decision = act(self, actor, case, tail[1], data, now)
            receipt = dict(incident=decision)
        elif name == 'sweep':
            require(set(data) == {'operation_id'})
            keys = sorted({v.asset for v in s.sensors.values()})
            if hasattr(self, 'before_sweep'):
                for key in keys:
                    self.before_sweep(key, now)
            cases = [monitor(s, actor, k, now) for k in keys]
            receipt = dict(evaluated=len(keys), active=sum(key is not None for key in cases))
        else:
            self._rate(actor, 'studies', now, self.max_simulations_per_window)
            receipt = self._study(actor, name, data, now, fingerprint)
        require(encoded_size(receipt) <= 65536, 507, 'STORE_FULL')
        s.operation_ids[key] = dict(v2=fingerprint, receipt=deepcopy(receipt))
        s.audit('V2_' + name.upper(), actor.subject, dict(facility=s.site.id, scope=s.site.scope,
                request_hash=fingerprint, receipt_hash=digest(receipt)))
        return ApiResponse(201, deepcopy(receipt))

    def _batch(self, actor, rows, stream, adapter, now, fingerprint, source_digest):
        s = self.store
        s.reserve('imports')
        results, touched = [], {}
        for i, row in enumerate(rows, 1):
            result = ingest(s, row, stream, adapter, now, correction=self._duty(actor))
            results.append(dict(row=i, **result))
            if result['status'] not in ('REJECTED', 'DUPLICATE') and stream == 'live':
                item = s.observations[result['id']]
                pending = touched.setdefault(item.asset, [])
                if item.validation.quality != 'VALID':
                    pending.append(item)
        if hasattr(self, 'on_ingested'):
            self.on_ingested(rows, results, stream, adapter, touched, now)
        alerted = [monitor(s, actor, k, now, new_data=True, excursions=touched[k]) for k in sorted(touched)]
        job = digest([actor.subject, fingerprint])
        response = dict(job=job, stream=stream, results=results, incidents=[v for v in alerted if v],
                        accepted=sum(x['status'] in ('VALID', 'WATCH') for x in results))
        s.imports[job] = dict(response, at=utc_text(now), adapter=adapter, principal=actor.subject,
                             request_hash=fingerprint, source_digest=source_digest)
        return response

    def _study(self, actor, name, data, now, fingerprint):
        s = self.store
        s.reserve('reports')
        fields = {
            'forecast': {'asset', 'parameter_version', 'scenario', 'dt_s', 'steps', 'weather_id'},
            'fit': {'asset', 'dataset', 'version', 'regime_ref'},
            'validate': {'asset', 'dataset', 'fit_id', 'regime_ref'},
            'backtest': {'asset', 'dataset', 'parameter_version', 'dt_s', 'labels'},
        }[name]
        require(set(data) == fields | {'operation_id'})
        require(all(identifier(data[k]) for k in fields - {'dt_s', 'steps', 'labels'}))
        asset = data['asset']
        version = data.get('parameter_version')
        pars = self.parameters.get((asset, version))
        if name == 'forecast':
            event = s.weather_episodes.get(data['weather_id'])
            require(event and s.active_weather_id == data['weather_id'] and not event['end']
                    and event['declared_by'] in s.site.members and moment(event['start']) <= now,
                    403, 'NO_EXTREME_WEATHER')
        else:
            stream = data['dataset']
            require(stream != 'live')
            rows = s.history(asset, stream)
            require(1 <= len(rows) <= 512, 422, 'DATASET_REQUIRED')
        try:
            if name == 'forecast' and asset == 'regression-network':
                require(s.site.scope == 'LAB' and version == 'phase2-ENG01-05', 403, 'LAB_ONLY')
                bridge = NetworkBridge(fixture_graph(s))
                report = bridge.fixture(s, data['scenario'], data['dt_s'], data['steps'])
            else:
                self._asset(actor, asset)
                if name == 'forecast':
                    report = component(s, asset, now, pars, self.options.get(asset, ()), data['scenario'],
                                       data['dt_s'], data['steps'])
                elif name == 'fit':
                    require(not any(st['kind'] == 'fit' and st['report']['asset'] == asset
                                    and st['report']['version'] == data['version'] for st in s.studies.values()),
                            409, 'VERSION_EXISTS')
                    report = calibration.fit(rows, s.site.policy, s.site.scope, data['version'], data['regime_ref'])
                elif name == 'validate':
                    record = s.studies.get(data['fit_id'])
                    require(record and record['kind'] == 'fit', 422, 'FIT_REQUIRED')
                    fitted = record['report']
                    training = s.history(asset, fitted['dataset'])
                    require(sorted(r.id for r in training) == fitted['input_ids'], 409, 'TRAINING_CHANGED')
                    report = calibration.validate(fitted, rows, s.site.policy, s.site.scope, data['regime_ref'])
                else:
                    report = pilot.backtest(s, asset, stream, pars, data['dt_s'], data['labels'])
        except (ArithmeticError, ValueError):
            raise Refusal(422, 'UNSUPPORTED_STUDY') from None
        study = digest([actor.subject, fingerprint])
        result = dict(study=study, kind=name, at=utc_text(now), request_hash=fingerprint,
                      configuration={k: data[k] for k in sorted(fields)}, report=to_json_safe(report))
        require(encoded_size(result) <= 524288, 507, 'STORE_FULL')
        s.studies[study] = result
        return dict(study=study, status=report.get('status', 'COMPUTED'), report_hash=digest(result))
