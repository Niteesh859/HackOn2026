"""HTTP API payload v2 exercises the real production Flask entrypoint."""
import json
import sys
from importlib import import_module

from backend.shared import config
from backend.shared.recipes_table import Memory


def test_gateway_preflight_and_auth(monkeypatch):
    origin = "http://localhost:5173"
    monkeypatch.setattr(config, "settings", lambda: ("client", origin))
    monkeypatch.setattr(config, "resources", lambda: (Memory(), None))
    name = "backend.functions.api.gateway"
    try:
        handler = import_module(name).lambda_handler
        http = dict(method="GET", sourceIp="127.0.0.1", protocol="HTTP/1.1", path="/recipes")
        event = dict(version="2.0", rawPath="/recipes", rawQueryString="",
                     headers={"host": "example.com", "origin": origin},
                     requestContext={"http": http}, isBase64Encoded=False)
        response = handler(event, None)
        assert response["statusCode"] == 401
        assert json.loads(response["body"]) == {"error": {"code": "INVALID_TOKEN"}}
        http["method"] = "OPTIONS"
        response = handler(event, None)
        assert response["statusCode"] == 200
        headers = {k.lower(): v for k, v in response["headers"].items()}
        assert headers["access-control-allow-origin"] == origin
    finally:
        sys.modules.pop(name, None)
