"""Windows/Linux AWS CLI v2 runner for the isolated WinterGuard header replay."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
STACK = "winterguard-alerts"
REGION = "ap-southeast-2"
TOPIC = "winterguard/demo/header/pressure"
GROUP = "/aws/lambda/winterguard-demo-alerts"


def aws(*args):
    cmd = ["aws", "--profile", "winterguard", "--region", REGION, "--no-cli-pager",
           "--output", "json", *args]
    result = subprocess.run(cmd, capture_output=True, text=True,
                            env=dict(os.environ, AWS_MAX_ATTEMPTS="2"))
    if result.returncode:
        raise SystemExit(result.stderr.strip() or "AWS CLI failed")
    return json.loads(result.stdout) if result.stdout.strip() else None


def readings():
    data = json.loads((HERE.parents[2] / "web/src/operator/replay.json").read_text(encoding="utf8"))
    rows = [r for r in data["history"] if r["sensor"] == "header-pressure_gauge_pa"]
    case = next(a for a in data["alerts"] if a["id"] == "case-1")
    template = json.loads((HERE / "stack.json").read_text(encoding="utf8"))
    lines = template["Resources"]["Processor"]["Properties"]["Code"]["ZipFile"]["Fn::Join"][1]
    expected = next(line for line in lines if line.startswith("EXPECTED = ")).split("'")[1]
    if rows != json.loads(expected) or (
        case["owner"], case["sectors"], case["state"], case["reason"], case["at"], case["sensor"]
    ) != ("demo-gas-A", ["A", "B"], "OPEN", "DEMO_ALARM", rows[1]["at"], rows[1]["sensor"]):
        raise SystemExit("Replay changed. Review the case and Lambda before publishing.")
    return rows


def destination():
    stack = aws("cloudformation", "describe-stacks", "--stack-name", STACK)["Stacks"][0]
    if stack["StackStatus"] not in ("CREATE_COMPLETE", "UPDATE_COMPLETE"):
        raise SystemExit(stack["StackStatus"])
    topic = next(o["OutputValue"] for o in stack["Outputs"] if o["OutputKey"] == "Topic")
    subs = aws("sns", "list-subscriptions-by-topic", "--topic-arn", topic)["Subscriptions"]
    if len(subs) != 1 or subs[0]["Protocol"] != "email" or not subs[0]["SubscriptionArn"].startswith("arn:"):
        raise SystemExit("Need exactly one confirmed demo email subscription. Check your inbox and spam.")
    return subs[0]["Endpoint"]


def replay(endpoint, rows):
    run = secrets.token_hex(12)
    print("Synthetic run", run, flush=True)
    start = str(int(time.time() * 1000) - 60000)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "event.json"
        for row, marker in zip(rows, ["NORMAL", "SNS_ACCEPTED"]):
            path.write_text(json.dumps({"run": run, "reading": row}), encoding="utf8")
            aws("iot-data", "publish", "--endpoint-url", "https://" + endpoint,
                "--topic", TOPIC, "--qos", "0", "--payload", "fileb://" + str(path))
            print("IoT accepted", row["value"], "Pa gauge. Checking Lambda...", flush=True)
            for _ in range(20):
                time.sleep(3)
                events = aws("logs", "filter-log-events", "--log-group-name", GROUP,
                             "--start-time", start, "--filter-pattern", '"' + run + '"')["events"]
                if any(run + " REJECTED" in e["message"] for e in events):
                    raise SystemExit("Lambda rejected this replay.")
                if any(run + " " + marker in e["message"] for e in events):
                    print(marker, flush=True)
                    break
            else:
                raise SystemExit("No matching log yet. Inspect CloudWatch and inbox before retrying.")
    print("Verify this run ID in the email. SNS acceptance alone cannot confirm delivery.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["setup", "send", "errors", "remove"])
    action = parser.parse_args().action
    if aws("sts", "get-caller-identity")["Account"] != "702021854889":
        raise SystemExit("Wrong team account. Stopped.")
    if action == "errors":
        events = aws("cloudformation", "describe-stack-events", "--stack-name", STACK)["StackEvents"]
        for e in reversed(events):
            if e["ResourceStatus"].endswith("FAILED"):
                print(e["LogicalResourceId"], e.get("ResourceStatusReason", ""))
        return
    if action == "remove":
        if input("Type winterguard-alerts to delete this demo stack and its logs: ") == STACK:
            aws("cloudformation", "delete-stack", "--stack-name", STACK)
            aws("cloudformation", "wait", "stack-delete-complete", "--stack-name", STACK)
            print("Deleted", STACK)
        return
    rows = readings()
    endpoint = aws("iot", "describe-endpoint", "--endpoint-type", "iot:Data-ATS")["endpointAddress"]
    if not re.fullmatch(r"[a-zA-Z0-9-]+\.iot\.ap-southeast-2\.amazonaws\.com", endpoint):
        raise SystemExit("Unexpected IoT endpoint.")
    if action == "setup":
        template = "file://" + str(HERE / "stack.json")
        aws("cloudformation", "validate-template", "--template-body", template)
        email = input("Your own demo inbox for SNS confirmation: ").strip()
        if not re.fullmatch(r"[a-zA-Z0-9._+-]+@[a-zA-Z0-9.-]+\.[A-Za-z]{2,}", email):
            raise SystemExit("Invalid demo email.")
        if input("Type CREATE after team cost and release approval (creates IAM role and sends confirmation): ") != "CREATE":
            return
        aws("cloudformation", "create-stack", "--stack-name", STACK, "--template-body", template,
            "--capabilities", "CAPABILITY_IAM", "--parameters", "ParameterKey=DemoEmail,ParameterValue=" + email)
        print("Creating winterguard-alerts. Confirm the AWS subscription in your inbox.", flush=True)
        aws("cloudformation", "wait", "stack-create-complete", "--stack-name", STACK)
        print("Stack ready. Once confirmed, run alerts.py send.")
    else:
        address = destination()
        if input(f"Type SEND to replay case-1 to {address}: ") == "SEND":
            replay(endpoint, rows)


if __name__ == "__main__":
    main()
