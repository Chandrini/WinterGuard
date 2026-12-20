"""WinterGuard AWS gateway: the only public entry to the backend on the EC2 host.

CloudFront -> this gateway (0.0.0.0:8080) -> unchanged backend LAB listener (127.0.0.1:8765).

* Requires CloudFront's secret origin header, so the instance port is useless if reached directly.
* Requires a Cognito access token in the X-WG-Auth header. It is checked with Cognito itself
  (GetUser) and its issuer, client and use are compared with this deployment's user pool.
* Never forwards the caller's headers or cookies. Upstream it sends only Host, Accept,
  Content-Type and the backend's own demo-duty session, obtained through the backend's private loopback control channel (backend/dev_session.py).
  The backend session never leaves this host.
* Forwards only the synthetic LAB facility and an explicit allow-list of methods and paths.
  Hansville ARCHIVE and the control port are never reachable from the internet.
* Logs method, route and status only. Never tokens, bodies or user input.

Standard library only (Python 3.12+), like the backend.
"""
from __future__ import annotations

import base64
import hmac
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LAB_FACILITY = 'synthetic-regression-v1'
UPSTREAM = ('127.0.0.1', 8765)
MAX_BODY = 64 * 1024
SESSION_TTL = 600          # backend sessions expire after 900 s; refresh early
TOKEN_CACHE_MAX = 300      # re-check a Cognito token with Cognito at least every 5 min

_ID = r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}'
_LAB = r'/v2/' + LAB_FACILITY
ALLOWED = {
    'GET': [re.compile(rf'^{_LAB}(/{_ID})+$')],
    'POST': [re.compile(p) for p in (
        rf'^{_LAB}/cases/{_ID}/(ack|inspect|propose|confirm|escalate|reassign)$',
        rf'^{_LAB}/tasks$',
        rf'^{_LAB}/tasks/{_ID}/(accept|begin|submit|review|approve|return|reassign)$',
        rf'^{_LAB}/runs$',
        rf'^{_LAB}/runs/{_ID}/start$',
        rf'^{_LAB}/streams/{_ID}/(tick|resume|pause)$',
        r'^/v1/weather$',
    )],
}


def allowed(method: str, path: str) -> bool:
    return any(rule.fullmatch(path) for rule in ALLOWED.get(method, ()))


def _claims(token: str) -> dict:
    """Payload of a JWT. Only read after Cognito has accepted the token."""
    part = token.split('.')[1]
    return json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))


class CognitoVerifier:
    """Accepts an access token only if Cognito accepts it and it belongs to our pool and client."""

    def __init__(self, region: str, pool_id: str, client_id: str):
        if not re.fullmatch(r'[a-z]{2}-[a-z]+-\d', region) or not pool_id.startswith(region + '_'):
            raise ValueError('invalid Cognito configuration')
        self.endpoint = f'https://cognito-idp.{region}.amazonaws.com/'
        self.issuer = f'https://cognito-idp.{region}.amazonaws.com/{pool_id}'
        self.client_id = client_id
        self.cache: dict[str, tuple[float, str]] = {}
        self.lock = threading.Lock()

    def ask_cognito(self, token: str) -> bool:
        request = urllib.request.Request(self.endpoint, method='POST', data=json.dumps({'AccessToken': token}).encode(),
            headers={'Content-Type': 'application/x-amz-json-1.1',
                     'X-Amz-Target': 'AWSCognitoIdentityProviderService.GetUser'})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status == 200
        except (urllib.error.URLError, TimeoutError, OSError):
            return False

    def user(self, token: str) -> str | None:
        if not re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', token or ''):
            return None
        now = time.time()
        with self.lock:
            hit = self.cache.get(token)
            if hit and hit[0] > now:
                return hit[1]
        try:
            claims = _claims(token)
        except (ValueError, IndexError):
            return None
        if (claims.get('iss') != self.issuer or claims.get('client_id') != self.client_id
                or claims.get('token_use') != 'access' or float(claims.get('exp', 0)) <= now):
            return None
        if not self.ask_cognito(token):
            return None
        name = str(claims.get('username') or claims.get('sub'))
        with self.lock:
            if len(self.cache) > 1000:
                self.cache.clear()
            self.cache[token] = (min(float(claims['exp']), now + TOKEN_CACHE_MAX), name)
        return name


class BackendSession:
    """Server-side demo-duty session for the LAB listener, refreshed before it expires."""

    def __init__(self, issue):
        self.issue = issue
        self.token: str | None = None
        self.until = 0.0
        self.lock = threading.Lock()

    def get(self, fresh: bool = False) -> str:
        with self.lock:
            if fresh or not self.token or time.time() >= self.until:
                self.token = self.issue()
                self.until = time.time() + SESSION_TTL
            return self.token


REPLAY = '/v1/header-replay'


def signed_replay(request, secret):
    # Distinct Lambda-only grant. Never forward a caller-supplied token.
    stamp = request.headers.get('X-WG-Time', '')
    signature = request.headers.get('X-WG-Signature', '')
    length = request.headers.get('Content-Length', '')
    if ('Transfer-Encoding' in request.headers or len(request.headers.get_all('Content-Length', [])) != 1
            or request.headers.get_content_type() != 'application/json'
            or not re.fullmatch('[0-9]{1,4}', length) or not 1 <= int(length) <= 2048
            or not re.fullmatch('[0-9]{10}', stamp) or abs(time.time()-int(stamp)) > 90
            or not re.fullmatch('[0-9a-f]{64}', signature)):
        return None
    request.connection.settimeout(5)
    body = request.rfile.read(int(length))
    key = hmac.digest(secret.encode(), b'winterguard/header-replay/v1', 'sha256')
    expected = hmac.digest(key, stamp.encode() + b'.' + body, 'sha256').hex()
    return body if len(body) == int(length) and hmac.compare_digest(signature, expected) else None


def make_handler(verifier, session: BackendSession, origin_secret: str, upstream=UPSTREAM):
    class Gateway(BaseHTTPRequestHandler):
        server_version = 'WinterGuardGateway'
        sys_version = ''
        protocol_version = 'HTTP/1.1'

        def log_message(self, *args):   # default log would include the raw request line
            pass

        def note(self, status: int, route: str):
            sys.stdout.write(f'{time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())} {self.command} {route} {status}\n')
            sys.stdout.flush()

        def reply(self, status: int, body: bytes, kind: str = 'application/json', route: str = '-'):
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)
            self.note(status, route)

        def refuse(self, status: int, message: str, route: str = '-'):
            self.reply(status, json.dumps({'error': message}).encode(), route=route)

        def do_GET(self):
            self.handle_api()

        def do_POST(self):
            self.handle_api()

        def handle_api(self):
            if self.path == '/healthz' and self.command == 'GET':
                return self.reply(200, b'ok', 'text/plain', '/healthz')
            if not hmac.compare_digest(self.headers.get('X-Origin-Verify', ''), origin_secret):
                return self.refuse(403, 'forbidden')
            raw = self.path.split('?', 1)[0]
            if not raw.startswith('/api/') or '..' in raw or '//' in raw or '%' in raw:
                return self.refuse(404, 'not found')
            path = raw[len('/api'):]
            route = re.sub(r'/[0-9a-f]{20,}|/case-[0-9a-f]+', '/:id', path)
            if path == REPLAY and self.path == '/api' + REPLAY:
                self.close_connection = True
                if self.command == 'POST':
                    payload = signed_replay(self, origin_secret)
                    if payload is None:
                        return self.refuse(403, 'signed replay required', route)
                else:
                    name = verifier.user(self.headers.get('X-WG-Auth', ''))
                    if not name:
                        return self.refuse(401, 'sign in required', route)
                    if name.lower() not in ('demo-duty', 'demo-gas-a', 'demo-gas-b'):
                        return self.refuse(403, 'unassigned', route)
                    payload = None
                return self.proxy(path, payload, route)
            if not allowed(self.command, path):
                return self.refuse(404 if self.command == 'GET' else 403, 'not allowed', route)
            # Custom header, not Authorization: CloudFront forwards it with every origin request policy.
            user = verifier.user(self.headers.get('X-WG-Auth', ''))
            if not user:
                return self.refuse(401, 'sign in required', route)
            length = int(self.headers.get('Content-Length') or 0)
            if length > MAX_BODY:
                return self.refuse(413, 'too large', route)
            body = self.rfile.read(length) if length else None
            if self.command == 'POST':
                if not (self.headers.get('Content-Type', '').startswith('application/json')):
                    return self.refuse(415, 'JSON required', route)
                try:
                    json.loads(body or b'{}')
                except ValueError:
                    return self.refuse(400, 'invalid JSON', route)
            return self.proxy(path, body, route)

        def proxy(self, path, body, route):
            try:
                status, kind, data = self.forward(path, body, session.get())
                if status == 401:    # backend restarted or session revoked: one retry with a new one
                    status, kind, data = self.forward(path, body, session.get(fresh=True))
            except (OSError, RuntimeError, ValueError):
                return self.refuse(502, 'backend unavailable', route)
            self.reply(status, data, kind, route)

        def forward(self, path: str, body: bytes | None, token: str):
            connection = HTTPConnection(*upstream, timeout=30)
            try:
                headers = {'Host': f'{upstream[0]}:{upstream[1]}', 'Authorization': f'Bearer {token}',
                           'Accept': 'application/json'}
                if body is not None:
                    headers['Content-Type'] = 'application/json'
                connection.request(self.command, path, body=body, headers=headers)
                response = connection.getresponse()
                return response.status, response.getheader('Content-Type', 'application/json'), response.read()
            finally:
                connection.close()

    return Gateway


def main():
    from backend.dev_session import LAB, request_session
    env = os.environ
    verifier = CognitoVerifier(env['WG_COGNITO_REGION'], env['WG_COGNITO_POOL_ID'], env['WG_COGNITO_CLIENT_ID'])
    secret = env['WG_ORIGIN_SECRET']
    if len(secret) < 32:
        raise SystemExit('WG_ORIGIN_SECRET must be at least 32 characters')
    session = BackendSession(lambda: request_session(LAB))
    port = int(env.get('WG_GATEWAY_PORT', '8080'))
    server = ThreadingHTTPServer(('0.0.0.0', port), make_handler(verifier, session, secret))
    print(f'WinterGuard gateway on :{port} -> LAB 127.0.0.1:8765 (synthetic LAB only)', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
