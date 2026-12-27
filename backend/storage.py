"""Where data is kept. Two versions with the same methods:

MemoryStore  runs on a laptop and costs nothing.
AwsStore     uses DynamoDB (summaries, status, drills) and S3 (raw readings).
"""
import gzip
import heapq
import json


class MemoryStore:
    def __init__(self):
        self.items = {}   # hall -> {key: value}
        self.raw = {}     # file name -> bytes

    def put(self, hall, key, value, keep_seconds=None):
        """Save an item. Returns True if the same key was already there."""
        items = self.items.setdefault(hall, {})
        existed = key in items
        items[key] = json.loads(json.dumps(value))     # a copy, like a real database
        return existed

    def get(self, hall, key):
        value = self.items.get(hall, {}).get(key)
        return json.loads(json.dumps(value))

    def newest(self, hall, prefix, limit, up_to="~"):
        """The newest items whose key starts with prefix, oldest first."""
        items = self.items.get(hall, {})
        keys = heapq.nlargest(limit, [k for k in list(items) if prefix <= k <= prefix + up_to])
        return [items[k] for k in reversed(keys)]

    def put_raw(self, name, value):
        self.raw[name] = gzip.compress(json.dumps(value).encode())


class AwsStore:
    def __init__(self, table_name, bucket):
        import boto3
        self.table = boto3.resource("dynamodb").Table(table_name)
        self.s3 = boto3.client("s3")
        self.bucket = bucket

    def put(self, hall, key, value, keep_seconds=None):
        import time
        # The value is stored as one JSON string. It is smaller than separate
        # fields, and DynamoDB charges by size.
        item = {"hall": hall, "key": key, "data": json.dumps(value, separators=(",", ":"))}
        if keep_seconds:
            item["expires"] = int(time.time()) + keep_seconds
        answer = self.table.put_item(Item=item, ReturnValues="ALL_OLD")
        return "Attributes" in answer

    def get(self, hall, key):
        item = self.table.get_item(Key={"hall": hall, "key": key}, ConsistentRead=True).get("Item")
        return json.loads(item["data"]) if item else None

    def newest(self, hall, prefix, limit, up_to="~"):
        from boto3.dynamodb.conditions import Key
        condition = Key("hall").eq(hall) & Key("key").between(prefix, prefix + up_to)
        items, start = [], {}
        while len(items) < limit:
            page = self.table.query(KeyConditionExpression=condition, ScanIndexForward=False,
                                    Limit=limit - len(items), ConsistentRead=True, **start)
            items += page["Items"]
            if "LastEvaluatedKey" not in page:
                break
            start = {"ExclusiveStartKey": page["LastEvaluatedKey"]}
        return [json.loads(i["data"]) for i in reversed(items)]

    def put_raw(self, name, value):
        self.s3.put_object(Bucket=self.bucket, Key=name, Body=gzip.compress(json.dumps(value).encode()))
