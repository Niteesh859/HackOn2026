"""itstack.scenario (runs without Docker: no stack fixture)."""
from itstack import scenario


def test_scenario_bytes():
    assert scenario("C01") == b"it:C01"


def test_scenario_padded_to_size():
    assert scenario("C04", 12) == b"it:C04      "


def test_invoke_waits_long_enough_and_never_resends(monkeypatch):
    """Regression 2026-12-20: boto3's 60 s default timeout + retries re-sent a live run's event."""
    import io
    import boto3
    import itstack
    seen = {}

    class Client:
        def invoke(self, **kw):
            return {"Payload": io.BytesIO(b"null")}

    def client(name, config=None):
        seen["config"] = config
        return Client()
    monkeypatch.setattr(boto3, "client", client)
    assert itstack.invoke({}) == (None, "null")
    assert seen["config"].read_timeout >= 300
    assert seen["config"].retries["total_max_attempts"] == 1
