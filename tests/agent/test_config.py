"""agent/config.py: settings come from env vars, with clear errors for bad values."""
import dataclasses
import os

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


# ---- load_env_file (local .env for laptop runs) ----


@pytest.fixture(autouse=True)
def private_environ(monkeypatch):
    # load_env_file writes os.environ directly; give each test its own copy so nothing
    # leaks into later tests (regression: a leaked BEDROCK_MODEL_ID hid run_local failures)
    monkeypatch.setattr(os, "environ", dict(os.environ))

def test_env_file_missing_sets_nothing(tmp_path):
    assert config.load_env_file(tmp_path / "nope.env") == []


def test_env_file_sets_values_and_skips_comments_blanks_and_bad_lines(tmp_path, monkeypatch):
    for k in ("BEDROCK_MODEL_ID", "AWS_REGION", "MODEL_TEMPERATURE", "ODD"):
        monkeypatch.delenv(k, raising=False)
    f = tmp_path / ".env"
    f.write_text("# comment\n\nBEDROCK_MODEL_ID=apac.some-model\nexport AWS_REGION = 'ap-southeast-2'\nnot a line\nMODEL_TEMPERATURE=\n")
    assert config.load_env_file(f) == ["BEDROCK_MODEL_ID", "AWS_REGION"]
    s = config.load()
    assert s.bedrock_model_id == "apac.some-model" and s.aws_region == "ap-southeast-2"
    assert "MODEL_TEMPERATURE" not in os.environ


def test_env_file_never_overrides_real_env(tmp_path, monkeypatch):
    monkeypatch.setenv("BEDROCK_MODEL_ID", "from-shell")
    f = tmp_path / ".env"
    f.write_text("BEDROCK_MODEL_ID=from-file\n")
    assert config.load_env_file(f) == []
    assert config.load().bedrock_model_id == "from-shell"


def test_env_file_inline_comment_is_not_a_value(tmp_path, monkeypatch):
    # regression: `KEY=   # note` (as in .env.example) must not set KEY to the comment
    monkeypatch.delenv("BEDROCK_MODEL_ID", raising=False)
    monkeypatch.delenv("AWS_REGION", raising=False)
    f = tmp_path / ".env"
    f.write_text("BEDROCK_MODEL_ID=   # inference profile id\nAWS_REGION=us-east-1  # region\n")
    assert config.load_env_file(f) == ["AWS_REGION"]
    assert config.load().aws_region == "us-east-1"


def test_env_file_quoted_value_keeps_hash(tmp_path, monkeypatch):
    monkeypatch.delenv("ODD", raising=False)
    f = tmp_path / ".env"
    f.write_text('ODD="a #b"\n')
    config.load_env_file(f)
    assert os.environ["ODD"] == "a #b"
