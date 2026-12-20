"""A2. Compare-and-swap writes for both development and DynamoDB."""
from copy import deepcopy
from threading import Lock
from .recipes import require


class Memory:
    def __init__(self):
        self.rows = {}
        self.lock = Lock()

    def get(self, key):
        return deepcopy(self.rows.get(key))

    def save(self, row):
        with self.lock:
            key = row["recipeId"]
            old = self.rows.get(key)
            require((old and old["version"] == row["version"]) or
                    (not old and row["version"] == 1), "VERSION_CONFLICT", 409)
            row["version"] += 1
            self.rows[key] = deepcopy(row)

    def listing(self, user, public):
        with self.lock:
            return [deepcopy(r) for r in self.rows.values()
                    if r["status"] != "DELETING" and
                    (r["visibility"] == "public" if public else r["ownerId"] == user)]

    def remove(self, key):
        self.rows.pop(key, None)


class Dynamo:
    def __init__(self, table):
        self.table = table

    def get(self, key):
        row = self.table.get_item(Key={"recipeId": key}, ConsistentRead=True).get("Item")
        if row:
            for field in ("version", "openQuestionCount", "fileSize"):
                row[field] = int(row[field])
        return row

    def save(self, row):
        from boto3.dynamodb.conditions import Attr
        version = row["version"]
        condition = (Attr("recipeId").not_exists() if version == 1
                     else Attr("version").eq(version))
        item = row | {"version": version + 1}
        if item["visibility"] == "public":
            item["publicFeed"] = "published"
        else:
            item.pop("publicFeed", None)
        try:
            self.table.put_item(Item=item, ConditionExpression=condition)
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            require(False, "VERSION_CONFLICT", 409)
        row["version"] += 1

    def listing(self, user, public):
        from boto3.dynamodb.conditions import Key
        field, value = ("publicFeed", "published") if public else ("ownerId", user)
        args = dict(IndexName=field, KeyConditionExpression=Key(field).eq(value),
                    ScanIndexForward=False)
        rows = []
        while True:
            page = self.table.query(**args)
            for item in page["Items"]:
                row = self.get(item["recipeId"])
                if row and row["status"] != "DELETING" and (
                    row["visibility"] == "public" if public else row["ownerId"] == user
                ):
                    rows.append(row)
            if "LastEvaluatedKey" not in page:
                return rows
            args["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def remove(self, key):
        self.table.delete_item(Key={"recipeId": key})
