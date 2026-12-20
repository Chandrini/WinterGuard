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
from backend.dev_session import ARCHIVE, HOST, LAB, STATE, check_private
from backend.limits import AuditError, CapacityError
from backend.phase3.demo import DUTY
from backend.phase4.demo import laboratory, plan, profiles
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


def seed_lab(api):
    """Commit one initial frame through the existing authorized virtual stream path."""
    store = api.store
    if store.site.scope != 'LAB':
        raise ValueError('LAB required')
    specs = profiles()
    stream = plan(specs)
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
            post(f'streams/{name}/start', 'start', expected_version=created['version'])
            frame = post(f'streams/{name}/tick', 'tick')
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
            api = self.server.facilities.get(target.decode('ascii'))
            if api is not None:
                token, _ = issue_duty(api)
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
def development_host(directory=STATE):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    check_private(directory)
    with ExitStack() as stack:
        # Bind before seeding; a second host must not recover a running stream.
        control = stack.enter_context(ControlServer((HOST, 8767), Issuer))
        lab, _ = laboratory(directory / 'lab.sqlite', clock=utc_now)
        stack.callback(lab.store.close)
        lab_http = stack.enter_context(create_http_server(lab, HOST, urlsplit(LAB).port))
        archive = instance(directory / 'archive.sqlite', utc_now)
        stack.callback(archive.store.close)
        archive_http = stack.enter_context(create_http_server(archive, HOST, urlsplit(ARCHIVE).port))
        seed_lab(lab)
        control.facilities = {LAB: lab, ARCHIVE: archive}
        control.key = secrets.token_hex(32).encode('ascii')
        for listener in (lab_http, archive_http, control):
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
    argparse.ArgumentParser(description=__doc__).parse_args()
    stopped = Event()

    def stop(*unused):
        stopped.set()

    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, stop)
    if hasattr(signal, 'SIGBREAK'):
        signal.signal(signal.SIGBREAK, stop)
    with development_host() as (lab, archive):
        print(f'LAB     {LAB}  facility={lab.store.site.id}')
        print(f'ARCHIVE {ARCHIVE}  facility={archive.store.site.id}')
        print('Development only. Press Ctrl+C to stop.', flush=True)
        while not stopped.wait(0.25):
            pass
    print('Development servers stopped. Stores closed.', flush=True)


if __name__ == '__main__':
    main()
