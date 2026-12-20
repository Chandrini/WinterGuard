import json
import os
import sys
import unittest
from unittest.mock import Mock, patch
from pathlib import Path

import alerts
from backend.header_replay import HeaderReplay
from deploy.aws.gateway import BackendSession, make_handler
from http.server import ThreadingHTTPServer
from http.client import HTTPConnection
import tempfile
import sqlite3
import threading
import hmac


class AlertTests(unittest.TestCase):
    def setUp(self):
        self.rows = alerts.readings()
        self.resources = json.loads((alerts.HERE / "stack.json").read_text())["Resources"]
        code = self.resources["Processor"]["Properties"]["Code"]["ZipFile"]["Fn::Join"]
        self.sdk = Mock()
        self.publish = self.sdk.client.return_value.publish
        self.publish.return_value = {"MessageId": "test-message"}
        scope = {}
        with patch.dict(sys.modules, boto3=self.sdk):
            exec(code[0].join(code[1]), scope)
        self.handler = scope["handler"]
        self.deliver = scope["deliver"]
        scope["deliver"] = lambda run, row: "alarm" if row["simulated_alarm"] else "normal"
        env = patch.dict(os.environ, SITE="https://example.cloudfront.net",
                         REPLAY_KEY=hmac.digest(b"demo", b"winterguard/header-replay/v1", "sha256").hex(),
                         DESTINATION="test-topic")
        env.start()
        self.addCleanup(env.stop)
        self.event = {"sourceTopic": alerts.TOPIC, "reading": self.rows[1], "run": "a"*24}

    def test_disconnected(self):
        self.handler.__globals__["deliver"] = Mock(side_effect=TimeoutError())
        with self.assertRaisesRegex(RuntimeError, "EC2 unconfirmed"):
            self.handler(self.event, None)
        self.assertIn("unavailable", self.publish.call_args.kwargs["Message"])

    def test_replay_connections_close_before_cleanup(self):
        # Keep references so GC cannot hide open handles on POSIX.
        connect = sqlite3.connect
        handles = []

        def track(path):
            db = connect(path)
            handles.append(db)
            return db

        with tempfile.TemporaryDirectory() as tmp:
            try:
                with patch("backend.header_replay.sqlite3.connect", side_effect=track):
                    feed = HeaderReplay(Path(tmp) / "test.sqlite")
                    for row in [self.rows[1], *self.rows, self.rows[1]]:
                        feed.receive({"run": self.event["run"], "reading": row})
                    self.assertEqual(feed.latest()["event"]["deltaPa"], 120)
                self.assertTrue(handles)
                for db in handles:
                    with self.assertRaises(sqlite3.ProgrammingError):
                        db.execute("SELECT 1")
            finally:
                for db in handles:
                    db.close()

    def test_pairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = HeaderReplay(Path(tmp)/"test.sqlite")
            event = dict(run=self.event["run"], reading=self.rows[1])
            self.assertEqual(db.receive(event)[0], 409)
            self.assertEqual(db.receive(dict(event, reading=self.rows[0]))[0], 201)
            self.assertEqual(db.receive(dict(event, run="b"*24))[0], 409)
            self.assertIsNone(db.latest()["event"])
            self.assertEqual(db.receive(event)[0], 201)
            self.assertEqual(db.receive(event)[1]["status"], "duplicate")
            self.assertEqual(db.latest()["event"]["ratePaPerS"], 2)
            with patch("time.time", return_value=3000000000):
                self.assertIsNone(db.latest()["event"])

    def test_connected(self):
        from backend import create_http_server
        from backend.phase4.demo import laboratory, DUTY
        lab, _ = laboratory()
        self.addCleanup(lab.store.close)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        feed = HeaderReplay(Path(tmp.name)/"test.sqlite")
        def serve(server):
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            return server.server_address
        upstream = serve(create_http_server(lab, header_feed=feed))
        verifier = Mock()
        verifier.user.side_effect = lambda token: {"valid":"demo-duty","other":"demo-thermal-B"}.get(token)
        session = BackendSession(lambda: lab.store.sessions.issue(DUTY)[0])
        addr = serve(ThreadingHTTPServer(("127.0.0.1", 0), make_handler(verifier, session, "demo", upstream)))

        class Edge(HTTPConnection):
            def __init__(self, host, timeout):
                super().__init__(*addr, timeout=timeout)
            def request(self, method, path, body, headers):
                super().request(method, path, body, {**headers,"X-Origin-Verify":"demo"})

        def call(token, method="GET"):
            conn = Edge("edge", 5)
            try:
                conn.request(method, "/api/v1/header-replay", None, {"X-WG-Auth":token})
                response = conn.getresponse()
                return response.status, json.loads(response.read())
            finally:
                conn.close()
        self.assertEqual(call("")[0], 401)
        self.assertEqual(call("other")[0], 403)
        self.assertEqual(call("valid", "POST")[0], 403)
        self.handler.__globals__["deliver"] = self.deliver
        with patch("http.client.HTTPSConnection", Edge):
            self.handler(dict(self.event, reading=self.rows[0]), None)
            self.assertEqual(call("valid"), (200, {"event":None}))
            self.handler(self.event, None)
            self.assertEqual(self.handler(self.event, None), "duplicate")
            with patch.dict(os.environ, REPLAY_KEY="f"*64), self.assertRaisesRegex(RuntimeError,"403"):
                self.deliver(self.event["run"], self.rows[0])
        self.publish.assert_called_once()
        status, data = call("valid")
        self.assertEqual(status, 200)
        self.assertEqual(data["event"]["deltaPa"], 120)
        self.assertIn(data["event"]["run"], self.publish.call_args.kwargs["Message"])

    def test_quiet_control(self):
        self.assertEqual(self.handler(dict(self.event, reading=self.rows[0]), None), "normal")
        self.publish.assert_not_called()

    @patch.dict(os.environ, DESTINATION="test-topic")
    def test_alarm(self):
        self.assertEqual(self.handler(self.event, None), "published")
        self.publish.assert_called_once()
        params = self.publish.call_args.kwargs
        self.assertEqual(params["TopicArn"], "test-topic")
        for text in ["SYNTHETIC", "OPEN", "case-1", "demo-gas-A", "+120 Pa", self.event["run"]]:
            self.assertIn(text, params["Message"])

    def test_reject(self):
        for change in [{"synthetic": False}, {"simulated_alarm": 1}, {"unit": "bar"},
                       {"value": None}, {"sensor": "other"}, {"delta": 999}, {"at": "other"}]:
            row = dict(self.rows[1], **change)
            self.assertEqual(self.handler(dict(self.event, reading=row), None), "rejected")
        for event in [None, {}, dict(self.event, run="bad"), dict(self.event, sourceTopic="elsewhere"),
                      dict(self.event, destination="override")]:
            self.assertEqual(self.handler(event, None), "rejected")
        self.publish.assert_not_called()

    @patch.dict(os.environ, DESTINATION="test-topic")
    def test_sns_failure_surfaces(self):
        self.publish.side_effect = RuntimeError("denied")
        with self.assertRaises(RuntimeError):
            self.handler(self.event, None)

    def test_scope(self):
        r = self.resources
        p = r["Invoke"]["Properties"]
        self.assertEqual(p["SourceAccount"], {"Ref": "AWS::AccountId"})
        rule = r["Header"]["Properties"]
        self.assertTrue(p["SourceArn"]["Fn::Sub"].endswith(":rule/" + rule["RuleName"]))
        self.assertIn("'" + alerts.TOPIC + "'", rule["TopicRulePayload"]["Sql"])
        statements = r["Role"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
        self.assertEqual(statements[0]["Resource"], {"Ref": "Inbox"})
        self.assertNotIn("*", json.dumps(statements))

    @patch("alerts.aws")
    def test_pending(self, aws):
        aws.side_effect = [{"Stacks": [{"StackStatus": "CREATE_COMPLETE", "Outputs": [
            {"OutputKey": "ConnectedSite","OutputValue":"test"}, {"OutputKey": "Topic", "OutputValue": "arn:test"}]}]},
            {"Subscriptions": [{"SubscriptionArn": "PendingConfirmation", "Protocol": "email"}]}]
        with self.assertRaises(SystemExit):
            alerts.destination()

    @patch("alerts.aws")
    @patch("alerts.site_key", return_value=("https://example.cloudfront.net", "a"*64))
    def test_setup(self, site_key, aws):
        aws.side_effect = [{"Account": "702021854889"},
                           {"endpointAddress": "example-ats.iot.ap-southeast-2.amazonaws.com"},
                           {}, {}, None]
        with patch.object(sys, "argv", ["alerts.py", "setup"]), patch(
                "builtins.input", side_effect=["test@example.org", "CREATE"]):
            alerts.main()
        self.assertEqual([c.args[1] for c in aws.call_args_list], [
            "get-caller-identity", "describe-endpoint", "validate-template", "create-stack", "wait"])
        self.assertIn("winterguard-alerts", aws.call_args_list[-2].args)

    @patch("alerts.aws")
    def test_endpoint_denied(self, aws):
        aws.side_effect = [{"Account": "702021854889"}, SystemExit("AccessDenied")]
        with patch.object(sys, "argv", ["alerts.py", "setup"]), self.assertRaises(SystemExit):
            alerts.main()
        self.assertEqual(aws.call_count, 2)

    @patch("alerts.aws")
    def test_account(self, aws):
        aws.return_value = {"Account": "wrong"}
        with patch.object(sys, "argv", ["alerts.py", "setup"]), self.assertRaises(SystemExit):
            alerts.main()
        aws.assert_called_once_with("sts", "get-caller-identity")

    @patch("alerts.time.sleep")
    @patch("alerts.aws")
    def test_replay_pipeline(self, aws, sleep):
        sent, logs = [], []
        def fake(*args):
            if args[0] == "iot-data":
                event = json.loads(Path(args[-1].removeprefix("fileb://")).read_text())
                sent.append(event["reading"])
                event["sourceTopic"] = args[args.index("--topic")+1]
                with patch.dict(os.environ, DESTINATION="test-topic"), patch("builtins.print") as output:
                    self.handler(event, None)
                logs.extend({"message": " ".join(c.args)} for c in output.call_args_list)
            else:
                return {"events": logs}
        aws.side_effect = fake
        alerts.replay("test", self.rows)
        self.assertEqual(sent, self.rows)
        self.publish.assert_called_once()

    @patch("alerts.time.sleep")
    @patch("alerts.aws")
    def test_no_alarm_if_control_unverified(self, aws, sleep):
        aws.return_value = {"events": []}
        with self.assertRaises(SystemExit):
            alerts.replay("test", self.rows)
        self.assertEqual(sum(c.args[0] == "iot-data" for c in aws.call_args_list), 1)


if __name__ == "__main__":
    unittest.main()
