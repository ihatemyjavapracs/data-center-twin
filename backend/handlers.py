"""Entry points for AWS Lambda. They check the secret, then call app.py."""
import base64
import json
import os
import time

from backend import app

MAX_BODY = 50_000
_store = None


def store():
    global _store
    if _store is None:
        from backend.storage import AwsStore
        _store = AwsStore(os.environ["TABLE"], os.environ["BUCKET"])
    return _store


def reply(status, body):
    return {"statusCode": status, "headers": {"content-type": "application/json"}, "body": json.dumps(body)}


def read_json(event):
    body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body)
    if len(body) > MAX_BODY:
        raise app.Refused(413, "too large")
    try:
        value = json.loads(body)
    except ValueError:
        value = None
    if not isinstance(value, dict):
        raise app.Refused(400, "not a valid JSON object")
    return value


def ingest_handler(event, context=None):
    """Called by the hall gateways. Answers 200 only after the data is saved."""
    headers = event.get("headers") or {}
    hall = headers.get("x-hall", "")
    hashes = json.loads(os.environ["HALL_HASHES"])
    if not app.secret_matches(headers.get("x-secret"), hashes.get(hall)):
        return reply(401, {"error": "wrong hall or secret"})
    try:
        return reply(200, app.ingest(store(), hall, read_json(event), time.time()))
    except app.Refused as refused:
        return reply(refused.status, {"error": str(refused)})


def api_handler(event, context=None):
    """Called by the web page."""
    headers = event.get("headers") or {}
    if not app.secret_matches(headers.get("x-passcode"), os.environ["PASSCODE_HASH"]):
        return reply(401, {"error": "wrong passcode"})
    route = (event["requestContext"]["http"]["method"], event.get("rawPath", "/"))
    query = event.get("queryStringParameters") or {}
    now = time.time()
    try:
        if route == ("GET", "/building"):
            return reply(200, app.building(store(), now))
        if route == ("GET", "/history"):
            try:
                rack, minutes = int(query.get("rack", 0)), int(query.get("minutes", 60))
            except ValueError:
                raise app.Refused(400, "rack and minutes must be numbers")
            return reply(200, app.rack_history(store(), query.get("hall"), rack, minutes))
        if route == ("GET", "/timeline"):
            return reply(200, app.timeline(store()))
        if route == ("POST", "/drill"):
            ask = read_json(event)
            return reply(200, app.start_drill(store(), ask.get("hall"), ask.get("kind"), ask.get("seconds", 300), now))
        if route == ("POST", "/repair"):
            return reply(200, app.repair(store(), read_json(event).get("hall"), now))
        return reply(404, {"error": "no such page"})
    except app.Refused as refused:
        return reply(refused.status, {"error": str(refused)})
