"""Local transactional journal and finite Server-Sent Events delivery."""
import json
import re

from backend.api import _err
from backend.limits import CapacityError, within_limits, encoded_size
from backend.store import utc_text
from backend.phase3.incidents import require
from backend.phase3.model import digest, identifier

KINDS = frozenset('''MEASUREMENT_RECEIVED MEASUREMENT_REJECTED MEASUREMENT_DUPLICATE
SENSOR_STALE DIAGNOSTIC_CHANGED ASSET_RISK_CHANGED ALERT_GENERATED ALERT_ACKNOWLEDGED
INCIDENT_CREATED INCIDENT_ASSIGNED INSPECTION_SUBMITTED RECOVERY_PROPOSED INCIDENT_REVIEWED
INCIDENT_CLOSED REVIEW_INVALIDATED TASK_CHANGED SIMULATION_CREATED SIMULATION_STARTED
SIMULATION_COMPLETED SIMULATION_FAILED SIMULATION_CANCELLED STREAM_CHANGED STREAM_RECOVERED
VIRTUAL_REGISTERED WEATHER_DECLARED WEATHER_CLEARED'''.split())


def emit(store, kind, asset, source, detail):
    if not store._depth:
        raise RuntimeError('journal writes require a transaction')
    if (kind not in KINDS or not identifier(source) or not within_limits(detail)
            or not isinstance(detail, dict) or encoded_size(detail) > 4096):
        raise ValueError('invalid internal event')
    seq = len(store.timeline) + 1
    # Bounded reserve only for the 16 streams + at most 128 interrupted runs.
    # A full journal never prevents a clean restart solely for lack of a notice slot.
    restarting = source == 'recovery' and kind in ('STREAM_RECOVERED', 'SIMULATION_FAILED')
    if seq > store.max_events + (144 if restarting else 0):
        raise CapacityError('journal capacity reached')
    sector = store.graph.targets[asset].sector if asset is not None else None
    simulated = store.site.scope == 'LAB' or kind.startswith(('SIMULATION_', 'STREAM_'))
    event = dict(sequence=seq, type=kind, at=utc_text(store.now()), facility=store.site.id,
                 asset=asset, sector=sector, source=source, scope=store.site.scope,
                 provenance='SIMULATED' if simulated else 'DERIVED', detail=detail)
    key = digest(event)
    store.timeline[key] = dict(event, id=key)
    return key


def page(api, actor, after, limit):
    require(re.fullmatch('[0-9]{1,2}', limit) and 1 <= int(limit) <= 50)
    store = api.store
    duty = api._duty(actor)
    def visible(e):
        if duty or e['sector'] is not None and api._route(actor, e['sector']):
            return True
        if e['type'] != 'TASK_CHANGED':
            return False
        from .work import visible as can_read_task
        task = store.tasks[e['detail']['id']]
        revision = store.task_changes[task['id'], e['detail']['version']]
        return revision['worker'] == actor.subject and can_read_task(api, actor, task)
    if after != '0':
        require(after in store.timeline and visible(store.timeline[after]), 403, 'UNAVAILABLE_RESOURCE')
    start = store.timeline[after]['sequence'] if after != '0' else 0
    records = []
    for event in store.timeline.values():
        if event['sequence'] <= start or not visible(event):
            continue
        records.append(event if duty else {k:v for k, v in event.items() if k != 'sequence'})
        if len(records) == int(limit):
            break
    return dict(items=records, cursor=records[-1]['id'] if records else after)


def send_feed(api, handler, actor):
    """One finite watch and a page per connection. Never hold DB lock across socket I/O."""
    store = api.store
    if not store.listeners.acquire(blocking=False):
        return handler._send(_err(429, 'LISTENER_LIMIT', 'too many listeners'))
    try:
        path = handler.path.strip('/').split('/')
        ids = handler.headers.get_all('Last-Event-ID', [path[-1]])
        if len(ids) != 1 or not identifier(ids[0]):
            return handler._send(_err(422, 'INVALID_CURSOR', 'invalid cursor'))
        route = '/'.join(path[:3]+ids)
        with store.changed:
            response = api.v2(actor, 'GET', route)
            if response.status_code == 200 and not response.body['items']:
                index = len(store.timeline)
                store.changed.wait_for(lambda: len(store.timeline) != index, timeout=1.5)
                response = api.v2(actor, 'GET', route)
        if response.status_code != 200:
            return handler._send(response)
        frames = [': winterguard bounded feed\n\n']
        for event in response.body['items']:
            data = json.dumps(event, allow_nan=False, separators=(',', ':'))
            frames.append(f"id: {event['id']}\nevent: {event['type']}\ndata: {data}\n\n")
        raw = ''.join(frames).encode()
        handler.close_connection = True
        try:
            handler.send_response_only(200)
            handler.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            handler.send_header('Cache-Control', 'no-store')
            handler.send_header('X-Content-Type-Options', 'nosniff')
            handler.send_header('Content-Length', str(len(raw)))
            handler.end_headers()
            handler.wfile.write(raw)
            handler.wfile.flush()
            handler._finish_unread_body()
        except OSError:
            # There is no server-side acknowledgement or consumed cursor on disconnect.
            return
    finally:
        store.listeners.release()
