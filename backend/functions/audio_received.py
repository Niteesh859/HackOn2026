"""A4. Bind the team's agent callable when deploying the S3 trigger."""
from backend.shared import config, jobs, storage
from urllib.parse import unquote_plus
import re


def lambda_handler(event, context):
    """A4. Direct S3 notifications or an internal failed-job retry."""
    handle(event, config.agent_handler())


def handle(event, agent):
    db, bucket = config.resources()
    if "retryRecipeId" in event:
        return jobs.process(db, event["retryRecipeId"], agent, bucket, retry=True,
                            expected_version=event.get("version"))
    if event.get("Event") == "s3:TestEvent":
        return
    for record in event["Records"]:
        if not record.get("eventName", "").startswith("ObjectCreated:"):
            continue
        obj = record["s3"]
        key = unquote_plus(obj["object"]["key"])
        if obj["bucket"]["name"] == bucket.name and re.fullmatch("audio/[a-f0-9]{32}", key):
            rid = key.removeprefix("audio/")
            row = db.get(rid)
            if row is None or row["status"] == "DELETING":
                storage.discard(bucket, key, obj["object"].get("versionId"))
            else:
                jobs.process(db, rid, agent, bucket)
