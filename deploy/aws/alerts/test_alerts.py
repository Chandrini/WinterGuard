import json
import os
import sys
import unittest
from unittest.mock import Mock, patch
from pathlib import Path

import alerts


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
        self.event = {"sourceTopic": alerts.TOPIC, "reading": self.rows[1], "run": "a"*24}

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
            {"OutputKey": "Topic", "OutputValue": "arn:test"}]}]},
            {"Subscriptions": [{"SubscriptionArn": "PendingConfirmation", "Protocol": "email"}]}]
        with self.assertRaises(SystemExit):
            alerts.destination()

    @patch("alerts.aws")
    def test_setup(self, aws):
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
                logs.append({"message": " ".join(output.call_args.args)})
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
