"""A3. Private recordings and short-lived direct links."""
from .recipes import require


def key(row):
    return "audio/" + row["recipeId"]


def link(bucket, row, upload):
    params = {"Bucket": bucket.name, "Key": key(row)}
    if upload:
        params.update(ContentType=row["contentType"], ContentLength=row["fileSize"],
                      IfNoneMatch="*")
    return bucket.meta.client.generate_presigned_url(
        "put_object" if upload else "get_object", Params=params, ExpiresIn=300)


def verify(bucket, row):
    obj = bucket.Object(key(row))
    require(obj.content_length == row["fileSize"] and
            obj.content_type == row["contentType"], "INVALID_UPLOAD")


def remove(bucket, row):
    """A3 owner deletion. Include historical versions, null versions and markers."""
    client = bucket.meta.client
    for target in (key(row), result_key(row)):
        pages = client.get_paginator("list_object_versions").paginate(
            Bucket=bucket.name, Prefix=target)
        versions = [obj for page in pages for group in ("Versions", "DeleteMarkers")
                    for obj in page.get(group, []) if obj["Key"] == target]
        # Keep current objects in place until older versions have been removed.
        for obj in sorted(versions, key=lambda v: v["IsLatest"]):
            discard(bucket, target, obj["VersionId"])


def result_key(row):
    return "recipes/" + row["recipeId"] + ".json"


def discard(bucket, target, version):
    """A3 late event cleanup. Only remove the event's own object version."""
    params = {"VersionId": version} if version else {}
    bucket.Object(target).delete(**params)


def archive(bucket, row, result):
    """A3. Store the validated original separately from subsequent edits."""
    import json
    response = bucket.Object(result_key(row)).put(
        Body=json.dumps(result, ensure_ascii=False).encode(), ContentType="application/json")
    return response.get("VersionId")
