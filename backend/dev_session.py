"""Local development only: ask the running host for one demo-duty session."""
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


def check_private(directory):
    # On Windows keep the checkout in a private user directory (see runbook).
    if directory.is_symlink() or getattr(directory, 'is_junction', lambda: False)():
        raise PermissionError('development directory must not be a link')
    if os.name == 'posix':
        metadata = directory.stat()
        if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
            raise PermissionError('private development directory required')


def request_session(server, directory=STATE):
    # Exact match before any I/O. Never resolve caller-supplied hosts or follow redirects.
    if server not in TARGETS:
        raise ValueError('only the fixed WinterGuard loopback addresses are supported')
    check_private(directory)
    control = json.loads((directory / 'control.json').read_text(encoding='ascii'))
    port = control['port']
    key = control['key']
    if type(port) is not int or not 1 <= port <= 65535 or not re.fullmatch('[a-f0-9]{64}', key):
        raise ValueError('invalid development control channel')
    with socket.create_connection((HOST, port), timeout=5) as client:
        client.sendall(f'{key} {server}\n'.encode('ascii'))
        with client.makefile('rb') as reply:
            line = reply.readline(258)
    if not re.fullmatch(rb'[A-Za-z0-9_-]{1,256}\n', line):
        raise RuntimeError('session issuance refused')
    return line[:-1].decode('ascii')


def main(argv=None, *, directory=STATE):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--server', choices=TARGETS, default=LAB,
                        help='exact loopback base URL (default: LAB)')
    args = parser.parse_args(argv)
    try:
        token = request_session(args.server, directory)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        parser.exit(1, 'No session issued. Check the local development server and private directory.\n')
    print(token, flush=True)


if __name__ == '__main__':
    main()
