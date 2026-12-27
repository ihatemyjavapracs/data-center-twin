"""The Lambda handlers and the AWS storage code, against a pretend AWS (moto)."""
import json
import os
import time

import boto3
import pytest
from moto import mock_aws

from backend import handlers
from backend.storage import AwsStore
from tests.helpers import batch
from tools.make_secrets import sha256


@pytest.fixture
def aws(monkeypatch):
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("HALL_HASHES", json.dumps({"A": sha256("secret-a"), "B": sha256("secret-b")}))
    monkeypatch.setenv("PASSCODE_HASH", sha256("open"))
    with mock_aws():
        boto3.client("s3").create_bucket(
            Bucket="raw", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
        boto3.client("dynamodb").create_table(
            TableName="twin", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "hall", "KeyType": "HASH"}, {"AttributeName": "key", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in ("hall", "key")])
        monkeypatch.setattr(handlers, "_store", AwsStore("twin", "raw"))
        yield


def send(hall="A", secret="secret-a", body=None):
    return handlers.ingest_handler({"headers": {"x-hall": hall, "x-secret": secret}, "body": body})


def ask(method, path, query=None, body=None, passcode="open"):
    answer = handlers.api_handler({"headers": {"x-passcode": passcode}, "rawPath": path, "body": body and json.dumps(body),
                                   "queryStringParameters": query, "requestContext": {"http": {"method": method}}})
    return answer["statusCode"], json.loads(answer["body"])


def test_store_twice_then_read_back(aws):
    now = int(time.time()) // 30 * 30
    for window in (now - 60, now - 30, now - 30):
        assert send(body=json.dumps(batch(window=window)))["statusCode"] == 200
    assert len(boto3.client("s3").list_objects_v2(Bucket="raw")["Contents"]) == 2
    status, answer = ask("GET", "/history", {"hall": "A", "rack": "7", "minutes": "60"})
    assert status == 200 and [p[0] for p in answer["points"]] == [now - 60, now - 30]
    status, answer = ask("GET", "/building")
    assert answer["halls"]["A"]["state"] == "live" and answer["simulated"] is True


def test_wrong_secrets_are_refused(aws):
    body = json.dumps(batch())
    assert send(secret="secret-b", body=body)["statusCode"] == 401
    assert send(hall="Z", body=body)["statusCode"] == 401
    assert send(hall="B", secret="secret-b", body=body)["statusCode"] == 403
    assert ask("GET", "/building", passcode="guess")[0] == 401


def test_bad_requests_do_not_crash(aws):
    assert send(body="not json")["statusCode"] == 400
    assert send(body="[]")["statusCode"] == 400
    assert send(body="x" * 60_000)["statusCode"] == 413
    assert ask("GET", "/history", {"hall": "A", "rack": "x"})[0] == 400
    assert ask("GET", "/nothing")[0] == 404
    assert ask("POST", "/drill", body={"hall": "A", "kind": "fire"})[0] == 400


def test_drill_through_the_api(aws):
    assert ask("POST", "/drill", body={"hall": "A", "kind": "cooling"})[0] == 200
    assert ask("POST", "/drill", body={"hall": "A", "kind": "power"})[0] == 409
    now = int(time.time()) // 30 * 30
    answer = json.loads(send(body=json.dumps(batch(window=now - 30)))["body"])
    assert answer["commands"] == [{"kind": "cooling", "action": "fail", "seconds": 300}]
    assert ask("POST", "/repair", body={"hall": "A"})[0] == 200
    assert ask("GET", "/timeline")[0] == 200
