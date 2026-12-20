"""Bounded foreground client for the isolated, SIMULATED LAB. No incident writes."""
import argparse
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException
import json
import time
from urllib.parse import urlsplit
from uuid import uuid4

from backend.dev_session import HOST, LAB, REHEARSAL, request_session
from backend.phase3.demo import DUTY
from backend.phase3.model import moment


BASE = '/v2/synthetic-regression-v1/'
STREAM = 'streams/winter'
ASSETS = ('branch-a', 'blower', 'branch-b')


def request(token, endpoint, payload=None):
    connection = HTTPConnection(HOST, urlsplit(LAB).port, timeout=8)
    try:
        headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}
        body = None if payload is None else json.dumps(payload)
        connection.request('GET' if body is None else 'POST', endpoint, body, headers)
        response = connection.getresponse()
        data = json.loads(response.read())
        if response.status not in (200, 201):
            raise RuntimeError(f"HTTP {response.status}: {data.get('code', 'refused')}")
        return data
    finally:
        connection.close()


def state(token):
    stream = request(token, BASE + STREAM)
    if stream['scenario'] != 'SIMULATED-three-cases' or stream['provenance'] != 'SIMULATED':
        raise RuntimeError('not a rehearsal stream')
    return stream


def show(token):
    stream = state(token)
    readings = {}
    for asset in ASSETS:
        report = request(token, BASE + 'assessment/' + asset)
        readings[asset] = dict(at=report['at'], severity=report['severity'],
                               health=report['health'], observed={
                                   key: {k: row[k] for k in ('observed_at', 'value', 'unit', 'quality')}
                                   for key, row in report['observed'].items()})
    cases = request(token, BASE + 'cases/0/20')['items']
    print(json.dumps(dict(provenance='SIMULATED', state=stream['state'], version=stream['version'],
                          count=min(stream['counts'].values()), due=max(stream['due'].values()),
                          cases=cases, readings=readings), indent=2), flush=True)


def change(token, action, stream):
    data = dict(operation_id=uuid4().hex)
    if action != 'tick':
        data['expected_version'] = stream['version']
    result = request(token, BASE + STREAM + '/' + action, data)
    print(json.dumps(dict(action=action, state=result['state'], version=result['version'],
                          at=result.get('at'), provenance=result['provenance'])), flush=True)
    return result


def advance(token, frames):
    stream = state(token)
    if stream['state'] == 'PAUSED':
        change(token, 'resume', stream)
    elif stream['state'] != 'RUNNING':
        raise RuntimeError('stream is not resumable; start a fresh rehearsal')
    try:
        for _ in range(frames):
            current = state(token)
            if current['state'] != 'RUNNING':
                break
            due = max(moment(value) for value in current['due'].values())
            delay = (due - datetime.now(timezone.utc)).total_seconds()
            time.sleep(max(0, delay) + 0.15)
            receipt = change(token, 'tick', current)
            if receipt['state'] == 'FINISHED':
                break
    finally:
        current = state(token)
        if current['state'] == 'RUNNING':
            change(token, 'pause', current)


def main(argv=None, *, directory=REHEARSAL):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status', 'resume', 'tick', 'pause', 'play'))
    parser.add_argument('--frames', type=int, default=1, help='play only: 1 to 20 due frames')
    args = parser.parse_args(argv)
    if not 1 <= args.frames <= 20 or (args.frames != 1 and args.action != 'play'):
        parser.error('use --frames 1..20 with play')
    try:
        token = request_session(LAB, directory, rehearsal_user=DUTY)
        try:
            if args.action == 'play':
                advance(token, args.frames)
            elif args.action != 'status':
                change(token, args.action, state(token))
            show(token)
        finally:
            request(token, '/v1/sessions/revoke', {})
    except (OSError, HTTPException, ValueError, RuntimeError) as error:
        message = str(error) if isinstance(error, RuntimeError) else 'check local host and session'
        parser.exit(1, f'Rehearsal stopped: {message}. Recheck status before retrying.\n')


if __name__ == '__main__':
    main()
