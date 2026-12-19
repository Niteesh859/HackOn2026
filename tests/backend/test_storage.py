from urllib.parse import parse_qs, urlparse
from backend.shared import config, storage


def test_signed_upload_headers():
    bucket = config.s3_resource(region_name="us-east-1", aws_access_key_id="fake",
                                aws_secret_access_key="fake").Bucket("demo-example")
    url = storage.link(bucket, dict(recipeId="123", contentType="audio/mpeg", fileSize=3), True)
    headers = parse_qs(urlparse(url).query)["X-Amz-SignedHeaders"][0].split(";")
    assert {"if-none-match", "content-length", "content-type"} <= set(headers)
