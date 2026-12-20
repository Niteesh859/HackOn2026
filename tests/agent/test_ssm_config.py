"""No real SSM requests. Verify provider selection, rotation and fail-closed errors."""
import os

import boto3
import pytest
from botocore.exceptions import ClientError

from agent import config


@pytest.fixture
def params(monkeypatch):
    prefix = "/andaaz-se/dev/"
    monkeypatch.setenv("AGENT_SSM_PREFIX", prefix)
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "unused-local")
    items = [dict(Name=prefix + name, Type=kind, Value=value) for name, kind, value in (
        ("OPENROUTER_MODEL", "String", "model"),
        ("OPENROUTER_API_KEY", "SecureString", "router-test"),
        ("FISH_AUDIO_API_KEY", "SecureString", "fish-test"))]

    class SSM:
        def get_parameters(self, *, Names, WithDecryption):
            assert WithDecryption is True
            assert sorted(Names) == [prefix + name for name in
                                     ("FISH_AUDIO_API_KEY", "OPENROUTER_API_KEY", "OPENROUTER_MODEL")]
            return {"Parameters": items}

    monkeypatch.setattr(boto3, "client", lambda service: {"ssm": SSM()}[service])
    return items


def test_ssm_rotation_and_no_secret_in_env_or_repr(params):
    settings = config.load()
    assert settings.fish_audio_api_key == "fish-test"
    assert settings.openrouter_api_key == "router-test"
    assert settings.openrouter_model == "model"
    assert "fish-test" not in repr(settings) and "router-test" not in repr(settings)
    assert os.environ["FISH_AUDIO_API_KEY"] == "unused-local"
    params[-1]["Value"] = "rotated"
    assert config.load().fish_audio_api_key == "rotated"


@pytest.mark.parametrize("bad", ["missing", "blank", "plaintext", "denied"])
def test_ssm_never_falls_back_to_env_on_error(params, bad, monkeypatch):
    if bad == "missing":
        params.pop()
    elif bad == "blank":
        params[0]["Value"] = " "
    elif bad == "plaintext":
        params[-1]["Type"] = "String"
    else:
        def denied(service):
            raise ClientError({"Error": {"Code": "AccessDenied", "Message": "private"}}, "GetParameters")
        monkeypatch.setattr(boto3, "client", denied)
    with pytest.raises(config.ConfigError) as exc:
        config.load()
    assert "private" not in str(exc.value) and "fish-test" not in str(exc.value)
