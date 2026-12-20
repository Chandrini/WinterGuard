"""Persistent loopback-only development host. Not imported by the normal HTTP service."""
import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import json
import os
import secrets
import signal
from socketserver import StreamRequestHandler, TCPServer
from threading import Event, Thread
from urllib.parse import urlsplit

from backend import create_http_server
from backend.dev_session import ARCHIVE, HOST, LAB, REHEARSAL, STATE, check_private
from backend.limits import AuditError, CapacityError
from backend.phase3.demo import DUTY
from backend.phase4.demo import ACTORS, laboratory, plan, profiles, sensor
from backend.phase5.demo import instance


def utc_now():
    # Unlike the scripted demo Clock, real time must advance for session expiry.
    return datetime.now(timezone.utc).replace(microsecond=0)


def issue_duty(api):
    store = api.store
    with store.lock:
        if store.current_duty_subject != DUTY or DUTY not in store.site.members:
            raise PermissionError('demo duty member unavailable')
        token, actor = store.sessions.issue(DUTY)
        if not api._duty(actor):
            store.sessions.revoke(actor.session_id, by=DUTY)
            raise PermissionError('demo duty role unavailable')
        return token, actor


def issue_rehearsal(api, subject):
    """Existing synthetic principals only, never caller-defined claims or roles."""
    store = api.store
    with store.lock:
        if (store.site.scope != 'LAB' or store.site.id != 'synthetic-regression-v1'
                or subject not in ACTORS or subject not in store.site.members):
            raise PermissionError('not a rehearsal user')
        if subject == DUTY:
            return issue_duty(api)
        token, actor = store.sessions.issue(subject)
        if not actor.is_human or not any(api._rostered(actor, actor.department, sector)
                                         for sector in store.sectors):
            store.sessions.revoke(actor.session_id, by=subject)
            raise PermissionError('demo roster unavailable')
        return token, actor


def rehearsal_profiles():
    """SIMULATED excursions followed by recovery samples, not field observations."""
    return [sensor('flow', [.005, .021]), sensor('pressure', [-230, -400]),
            sensor('wall', [270, 276]), sensor('level', [.09, .05]),
            sensor('blower_state', [0, 1], asset='blower'),
            sensor('pressure', [0, -400], sid='blower-gauge', asset='blower'),
            sensor('wall', [276], sid='wall-b', asset='branch-b')]


def seed_lab(api, *, rehearsal=False):
    """Commit one initial frame through the existing authorized virtual stream path."""
    store = api.store
    if store.site.scope != 'LAB':
        raise ValueError('LAB required')
    if rehearsal and store.site.id != 'synthetic-regression-v1':
        raise ValueError('wrong rehearsal facility')
    specs = rehearsal_profiles() if rehearsal else profiles()
    stream = plan(specs)
    if rehearsal:
        stream.update(scenario='SIMULATED-three-cases', speed=4, samples=80)
    name = stream['id']
    if name in store.streams:
        return
    _, actor = issue_duty(api)

    def post(endpoint, operation, **fields):
        data = dict(fields, operation_id='dev-seed-' + operation)
        response = api.v2(actor, 'POST', '/' + api.base + endpoint, data)
        if response.status_code != 201:
            raise RuntimeError(f'LAB seed failed at {operation}: {response.status_code}')
        return response.body

    try:
        with store.transaction(*store.maps):
            post('virtual', 'register', sensors=specs)
            created = post('streams', 'create', **stream)
            started = post(f'streams/{name}/start', 'start', expected_version=created['version'])
            if rehearsal:
                post(f'streams/{name}/fault', 'missing', expected_version=started['version'],
                     sensor='wall-b', fault='missing', value=None)
            frame = post(f'streams/{name}/tick', 'tick')
            if rehearsal:
                frame = post(f'streams/{name}/fault', 'clear', expected_version=frame['version'],
                             sensor='wall-b', fault='clear', value=None)
                if sorted(c.asset_id for c in store.cases.values()) != ['blower', 'branch-a', 'branch-b']:
                    raise RuntimeError('unexpected rehearsal cases')
            post(f'streams/{name}/pause', 'pause', expected_version=frame['version'])
    finally:
        store.sessions.revoke(actor.session_id, by=DUTY)


class ControlServer(TCPServer):
    # Permit immediate restart after a closed control connection on Unix, not
    # simultaneous binding to a live port on Windows.
    allow_reuse_address = os.name == 'posix'


class Issuer(StreamRequestHandler):
    """One bounded local control message, not an HTTP route or a user login."""
    timeout = 2

    def handle(self):
        try:
            line = self.rfile.readline(128)
            if not line.endswith(b'\n'):
                return
            key, _, target = line[:-1].partition(b' ')
            if not secrets.compare_digest(key, self.server.key):
                return
            address, separator, subject = target.decode('ascii').partition(' ')
            api = self.server.facilities.get(address)
            if api is None:
                return
            if self.server.rehearsal:
                token, _ = issue_rehearsal(api, subject)
            elif not separator:
                token, _ = issue_duty(api)
            else:
                return
            self.wfile.write(token.encode('ascii') + b'\n')
        except (OSError, ValueError, CapacityError, AuditError):
            # Never log credentials, malformed requests or session material.
            return


def start_listener(stack, listener):
    thread = Thread(target=listener.serve_forever, kwargs={'poll_interval': 0.05})
    thread.start()
    stack.callback(thread.join)
    stack.callback(listener.shutdown)


@contextmanager
def development_host(directory=None, *, rehearsal=False):
    if directory is None:
        directory = REHEARSAL if rehearsal else STATE
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    check_private(directory)
    with ExitStack() as stack:
        # Bind before seeding; a second host must not recover a running stream.
        control = stack.enter_context(ControlServer((HOST, 8767), Issuer))
        lab, _ = laboratory(':memory:' if rehearsal else directory / 'lab.sqlite', clock=utc_now)
        stack.callback(lab.store.close)
        feed = None
        if not rehearsal and (os.environ.get('WG_HEADER_REPLAY') == '1' or
                              str(directory) == '/opt/wg/app/instance/winterguard-dev'):
            from backend.header_replay import HeaderReplay
            feed = HeaderReplay(directory / 'header-replay.sqlite')
        lab_http = stack.enter_context(create_http_server(lab, HOST, urlsplit(LAB).port, header_feed=feed))
        archive = None
        listeners = [lab_http, control]
        control.rehearsal = rehearsal
        control.facilities = {LAB: lab}
        if not rehearsal:
            archive = instance(directory / 'archive.sqlite', utc_now)
            stack.callback(archive.store.close)
            listeners.append(stack.enter_context(create_http_server(archive, HOST, urlsplit(ARCHIVE).port)))
            control.facilities[ARCHIVE] = archive
        seed_lab(lab, rehearsal=rehearsal)
        control.key = secrets.token_hex(32).encode('ascii')
        for listener in listeners:
            start_listener(stack, listener)

        # Private, per-launch IPC capability only. Never write an HTTP bearer.
        descriptor = directory / 'control.json'
        pending = directory / ('control-' + secrets.token_hex(8))
        stack.callback(pending.unlink, missing_ok=True)
        with pending.open('x', encoding='ascii') as output:
            json.dump(dict(port=control.server_address[1], key=control.key.decode('ascii')), output)
        os.replace(pending, descriptor)
        stack.callback(descriptor.unlink, missing_ok=True)
        yield lab, archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rehearsal', action='store_true',
                        help='disposable SIMULATED LAB only, isolated from both persistent stores')
    args = parser.parse_args()
    stopped = Event()

    def stop(*unused):
        stopped.set()

    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, stop)
    if hasattr(signal, 'SIGBREAK'):
        signal.signal(signal.SIGBREAK, stop)
    with development_host(rehearsal=args.rehearsal) as (lab, archive):
        print(f'LAB     {LAB}  facility={lab.store.site.id}')
        if archive is None:
            print('SIMULATED rehearsal: 3 cases. No archive. Stopping discards this exercise.')
        else:
            print(f'ARCHIVE {ARCHIVE}  facility={archive.store.site.id}')
        print('Development only. Press Ctrl+C to stop.', flush=True)
        while not stopped.wait(0.25):
            pass
    print('Development servers stopped. Stores closed.', flush=True)


if __name__ == '__main__':
    main()
