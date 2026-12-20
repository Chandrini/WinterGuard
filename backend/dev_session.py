"""Local development only: ask the running host for a single demo session."""
import argparse
import json
import os
from pathlib import Path
import re
import socket

HOST = '127.0.0.1'
LAB = f'http://{HOST}:8765'
ARCHIVE = f'http://{HOST}:8766'
TARGETS = (LAB, ARCHIVE)
STATE = Path(__file__).resolve().parents[1] / 'instance' / 'winterguard-dev'
REHEARSAL = STATE.with_name('winterguard-rehearsal')


def rehearsal_users():
    from backend.phase4.demo import ACTORS
    return ACTORS


def check_private(directory):
    # On Windows keep the checkout in a private user directory (see runbook).
    if directory.is_symlink() or getattr(directory, 'is_junction', lambda: False)():
        raise PermissionError('development directory must not be a link')
    if os.name == 'posix':
        metadata = directory.stat()
        if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
            raise PermissionError('private development directory required')


def request_session(server, directory=STATE, *, rehearsal_user=None):
    # Exact match before any I/O. Never resolve caller-supplied hosts or follow redirects.
    if server not in TARGETS:
        raise ValueError('only the fixed WinterGuard loopback addresses are supported')
    target = server
    if rehearsal_user is not None:
        if server != LAB or rehearsal_user not in rehearsal_users():
            raise ValueError('LAB rehearsal identity required')
        target = f'{server} {rehearsal_user}'
    check_private(directory)
    control = json.loads((directory / 'control.json').read_text(encoding='ascii'))
    port = control['port']
    key = control['key']
    if type(port) is not int or not 1 <= port <= 65535 or not re.fullmatch('[a-f0-9]{64}', key):
        raise ValueError('invalid development control channel')
    with socket.create_connection((HOST, port), timeout=5) as client:
        client.sendall(f'{key} {target}\n'.encode('ascii'))
        with client.makefile('rb') as reply:
            line = reply.readline(258)
    if not re.fullmatch(rb'[A-Za-z0-9_-]{1,256}\n', line):
        raise RuntimeError('session issuance refused')
    return line[:-1].decode('ascii')


def main(argv=None, *, directory=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--server', choices=TARGETS, default=LAB,
                        help='exact loopback base URL (default: LAB)')
    parser.add_argument('--rehearsal-user', metavar='LAB_MEMBER',
                        help='explicit synthetic identity on the isolated LAB rehearsal host only')
    args = parser.parse_args(argv)
    if args.rehearsal_user is not None:
        if args.server != LAB or args.rehearsal_user not in rehearsal_users():
            parser.error('expected a registered LAB rehearsal member')
    if directory is None:
        directory = REHEARSAL if args.rehearsal_user else STATE
    try:
        token = request_session(args.server, directory, rehearsal_user=args.rehearsal_user)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        parser.exit(1, 'No session issued. Check the local development server and private directory.\n')
    print(token, flush=True)


if __name__ == '__main__':
    main()
