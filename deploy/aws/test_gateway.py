"""Run from the repository root:  python -m unittest deploy.aws.test_gateway -v"""
import base64
import json
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from deploy.aws.gateway import BackendSession, CognitoVerifier, allowed, make_handler

SECRET = 'x' * 40
REGION, POOL, CLIENT = 'ap-south-1', 'ap-south-1_TestPool', 'client123'


def jwt(**claims):
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b'=').decode()
    body = dict(iss=f'https://cognito-idp.{REGION}.amazonaws.com/{POOL}', client_id=CLIENT,
                token_use='access', exp=time.time() + 600, username='op1')
    body.update(claims)
    return f"{enc({'alg': 'RS256'})}.{enc(body)}.sig"


class FakeCognito(CognitoVerifier):
    def __init__(self):
        super().__init__(REGION, POOL, CLIENT)
        self.calls = 0
        self.accept = True

    def ask_cognito(self, token):
        self.calls += 1
        return self.accept


class Upstream(BaseHTTPRequestHandler):
    seen = []
    status = 200

    def log_message(self, *a):
        pass

    def _go(self):
        n = int(self.headers.get('Content-Length') or 0)
        Upstream.seen.append(dict(method=self.command, path=self.path, headers=dict(self.headers),
                                  body=self.rfile.read(n) if n else b''))
        body = json.dumps({'facility': 'synthetic-regression-v1'}).encode()
        self.send_response(Upstream.status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = _go


class GatewayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.up = ThreadingHTTPServer(('127.0.0.1', 0), Upstream)
        threading.Thread(target=cls.up.serve_forever, daemon=True).start()
        cls.issued = []
        cls.session = BackendSession(lambda: cls.issued.append(1) or f'backend-session-{len(cls.issued)}')
        cls.cognito = FakeCognito()
        handler = make_handler(cls.cognito, cls.session, SECRET, upstream=('127.0.0.1', cls.up.server_address[1]))
        cls.gw = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        threading.Thread(target=cls.gw.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.gw.shutdown(); cls.up.shutdown()

    def setUp(self):
        Upstream.seen.clear(); Upstream.status = 200; self.cognito.accept = True

    def call(self, method, path, token=None, origin=SECRET, body=None, ctype='application/json'):
        c = HTTPConnection('127.0.0.1', self.gw.server_address[1], timeout=5)
        h = {}
        if origin is not None: h['X-Origin-Verify'] = origin
        if token: h['X-WG-Auth'] = token
        h['Authorization'] = 'Bearer client-supplied'
        if body is not None: h['Content-Type'] = ctype
        h['Cookie'] = 'a=b'
        c.request(method, path, body=body, headers=h)
        r = c.getresponse(); data = r.read(); c.close()
        return r.status, data

    def test_health_needs_nothing(self):
        self.assertEqual(self.call('GET', '/healthz', origin=None)[0], 200)

    def test_direct_access_without_cloudfront_secret_is_refused(self):
        self.assertEqual(self.call('GET', '/api/v2/synthetic-regression-v1/registry', jwt(), origin=None)[0], 403)
        self.assertEqual(self.call('GET', '/api/v2/synthetic-regression-v1/registry', jwt(), origin='wrong')[0], 403)
        self.assertEqual(Upstream.seen, [])

    def test_sign_in_required_and_foreign_tokens_rejected(self):
        p = '/api/v2/synthetic-regression-v1/registry'
        self.assertEqual(self.call('GET', p)[0], 401)
        self.assertEqual(self.call('GET', p, jwt(iss='https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_Other'))[0], 401)
        self.assertEqual(self.call('GET', p, jwt(client_id='other'))[0], 401)
        self.assertEqual(self.call('GET', p, jwt(token_use='id'))[0], 401)
        self.assertEqual(self.call('GET', p, jwt(exp=time.time() - 1))[0], 401)
        self.cognito.accept = False
        self.assertEqual(self.call('GET', p, jwt(username='revoked'))[0], 401)
        self.assertEqual(Upstream.seen, [])

    def test_forwards_lab_get_with_backend_session_only(self):
        status, data = self.call('GET', '/api/v2/synthetic-regression-v1/cases/0/20', jwt())
        self.assertEqual(status, 200)
        sent = Upstream.seen[0]
        self.assertEqual(sent['path'], '/v2/synthetic-regression-v1/cases/0/20')
        self.assertTrue(sent['headers']['Authorization'].startswith('Bearer backend-session-'))
        self.assertNotIn('X-WG-Auth', sent['headers'])
        self.assertNotIn('Cookie', sent['headers'])
        self.assertEqual(sent['headers']['Host'], f'127.0.0.1:{self.up.server_address[1]}')

    def test_archive_control_and_traversal_never_forwarded(self):
        t = jwt()
        for p in ('/api/v2/hansville-landfill/archive', '/api/v2/synthetic-regression-v1/../hansville-landfill/archive',
                  '/api/v2/synthetic-regression-v1/%2e%2e/x', '/api/v1/sessions/revoke', '/v2/synthetic-regression-v1/registry',
                  '/api//v2/synthetic-regression-v1/registry'):
            self.assertIn(self.call('GET', p, t)[0], (403, 404), p)
        self.assertEqual(self.call('POST', '/api/v1/sessions/revoke', t, body=b'{}')[0], 403)
        self.assertEqual(Upstream.seen, [])

    def test_post_allow_list_and_json_only(self):
        t = jwt()
        ok = self.call('POST', '/api/v2/synthetic-regression-v1/cases/case-0f46/ack', t, body=b'{"expected_version":1}')
        self.assertEqual(ok[0], 200)
        self.assertEqual(self.call('POST', '/api/v2/synthetic-regression-v1/cases/case-0f46/delete', t, body=b'{}')[0], 403)
        self.assertEqual(self.call('POST', '/api/v2/synthetic-regression-v1/runs', t, body=b'not json')[0], 400)
        self.assertEqual(self.call('POST', '/api/v2/synthetic-regression-v1/runs', t, body=b'{}', ctype='text/plain')[0], 415)
        self.assertEqual(len(Upstream.seen), 1)

    def test_backend_401_triggers_one_fresh_session(self):
        self.session.get()
        before = len(self.issued)
        Upstream.status = 401
        status, _ = self.call('GET', '/api/v2/synthetic-regression-v1/registry', jwt(username='retry'))
        self.assertEqual(status, 401)
        self.assertEqual(len(Upstream.seen), 2)
        self.assertEqual(len(self.issued), before + 1)

    def test_allow_list_shape(self):
        self.assertTrue(allowed('GET', '/v2/synthetic-regression-v1/twin/branch-a'))
        self.assertFalse(allowed('GET', '/v2/synthetic-regression-v1'))
        self.assertFalse(allowed('DELETE', '/v2/synthetic-regression-v1/registry'))
        self.assertTrue(allowed('POST', '/v2/synthetic-regression-v1/cases/case-1/confirm'))
        self.assertTrue(allowed('POST', '/v2/synthetic-regression-v1/tasks/t1/submit'))
        self.assertFalse(allowed('POST', '/v2/synthetic-regression-v1/streams/winter/fault'))
        self.assertFalse(allowed('POST', '/v2/synthetic-regression-v1/virtual'))


if __name__ == '__main__':
    unittest.main()
