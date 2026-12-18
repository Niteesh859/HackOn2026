"""agent/config.py: settings come from env vars, with clear errors for bad values."""
import dataclasses

import pytest

from agent import config

ENV = ("BEDROCK_MODEL_ID", "AWS_REGION", "AWS_DEFAULT_REGION", "MODEL_TEMPERATURE", "RECIPE_BUCKET")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ENV:
        monkeypatch.delenv(name, raising=False)


def test_empty_env_loads_defaults():
    s = config.load()
    assert s == config.Settings(bedrock_model_id=None, aws_region=None, model_temperature=0.0, recipe_bucket=None)


def test_all_values_are_read_and_stripped(monkeypatch):
    monkeypatch.setenv("BEDROCK_MODEL_ID", "  my-model  ")
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    monkeypatch.setenv("MODEL_TEMPERATURE", " 0.3 ")
    monkeypatch.setenv("RECIPE_BUCKET", "bucket")
    s = config.load()
    assert s == config.Settings(bedrock_model_id="my-model", aws_region="ap-south-1",
                                model_temperature=0.3, recipe_bucket="bucket")


def test_require_model_id_returns_it(monkeypatch):
    monkeypatch.setenv("BEDROCK_MODEL_ID", "my-model")
    assert config.load().require_model_id() == "my-model"


@pytest.mark.parametrize("value", [None, "", "   "])
def test_missing_or_blank_model_id_raises_on_require(monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("BEDROCK_MODEL_ID", value)
    s = config.load()
    assert s.bedrock_model_id is None
    with pytest.raises(config.ConfigError):
        s.require_model_id()


def test_region_falls_back_to_default_region(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    assert config.load().aws_region == "us-east-1"


def test_blank_region_falls_back_to_default_region(monkeypatch):
    monkeypatch.setenv("AWS_REGION", " ")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    assert config.load().aws_region == "us-east-1"


def test_aws_region_wins_over_default_region(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    assert config.load().aws_region == "ap-south-1"


@pytest.mark.parametrize("raw, expected", [("0", 0.0), ("1", 1.0), ("0.7", 0.7), ("", 0.0)])
def test_temperature_values(monkeypatch, raw, expected):
    monkeypatch.setenv("MODEL_TEMPERATURE", raw)
    assert config.load().model_temperature == expected


@pytest.mark.parametrize("raw", ["warm", "nan", "inf", "-0.1"])
def test_bad_temperature_raises(monkeypatch, raw):
    # regression: nan, inf and negative values were accepted and only failed at Bedrock
    monkeypatch.setenv("MODEL_TEMPERATURE", raw)
    with pytest.raises(config.ConfigError):
        config.load()


def test_settings_are_frozen():
    s = config.load()
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.bedrock_model_id = "x"


def test_load_reads_env_each_time(monkeypatch):
    assert config.load().recipe_bucket is None
    monkeypatch.setenv("RECIPE_BUCKET", "b")
    assert config.load().recipe_bucket == "b"
