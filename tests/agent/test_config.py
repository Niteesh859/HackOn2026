"""agent/config.py: settings come from env vars, with clear errors for bad values."""
import dataclasses
import os

import pytest

from agent import config

ENV = ("BEDROCK_MODEL_ID", "AWS_REGION", "AWS_DEFAULT_REGION", "MODEL_TEMPERATURE", "RECIPE_BUCKET",
       "MODEL_PROVIDER", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "OPENROUTER_BASE_URL",
       "HEAR_PROVIDER", "FISH_AUDIO_API_KEY", "FISH_ASR_LANGUAGE",
       "FISH_ASR_MODEL", "FISH_TIMEOUT_SECONDS")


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
    # provider bedrock set explicitly: openrouter is now the default provider (user decision)
    monkeypatch.setenv("MODEL_PROVIDER", "bedrock")
    monkeypatch.setenv("BEDROCK_MODEL_ID", "my-model")
    assert config.load().require_model_id() == "my-model"


@pytest.mark.parametrize("value", [None, "", "   "])
def test_missing_or_blank_model_id_raises_on_require(monkeypatch, value):
    monkeypatch.setenv("MODEL_PROVIDER", "bedrock")
    if value is not None:
        monkeypatch.setenv("BEDROCK_MODEL_ID", value)
    s = config.load()
    assert s.bedrock_model_id is None
    with pytest.raises(config.ConfigError, match="BEDROCK_MODEL_ID"):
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


# ---- Transcribe settings (hear.py) ----

TRANSCRIBE_ENV = ("TRANSCRIBE_LANGUAGE_MODE", "TRANSCRIBE_MAX_SPEAKERS", "TRANSCRIBE_POLL_SECONDS",
                  "TRANSCRIBE_TIMEOUT_SECONDS")


@pytest.fixture(autouse=True)
def clean_transcribe_env(monkeypatch):
    for name in TRANSCRIBE_ENV:
        monkeypatch.delenv(name, raising=False)


def test_transcribe_defaults():
    s = config.load()
    assert (s.transcribe_language_mode, s.transcribe_max_speakers) == ("multi", 2)
    assert (s.transcribe_poll_seconds, s.transcribe_timeout_seconds) == (5.0, 840.0)


@pytest.mark.parametrize("mode", ["multi", "identify", "hi-IN", "en-IN", " multi "])
def test_transcribe_language_mode_values(monkeypatch, mode):
    monkeypatch.setenv("TRANSCRIBE_LANGUAGE_MODE", mode)
    assert config.load().transcribe_language_mode == mode.strip()


@pytest.mark.parametrize("mode", ["auto", "MULTI", "hi-in", "en-US"])
def test_bad_transcribe_language_mode_raises(monkeypatch, mode):
    monkeypatch.setenv("TRANSCRIBE_LANGUAGE_MODE", mode)
    with pytest.raises(config.ConfigError):
        config.load()


@pytest.mark.parametrize("raw, expected", [("2", 2), ("30", 30), (" 4 ", 4), ("", 2)])
def test_transcribe_max_speakers_values(monkeypatch, raw, expected):
    monkeypatch.setenv("TRANSCRIBE_MAX_SPEAKERS", raw)
    assert config.load().transcribe_max_speakers == expected


@pytest.mark.parametrize("raw", ["1", "31", "2.5", "two", "-2"])
def test_bad_transcribe_max_speakers_raises(monkeypatch, raw):
    monkeypatch.setenv("TRANSCRIBE_MAX_SPEAKERS", raw)
    with pytest.raises(config.ConfigError):
        config.load()


@pytest.mark.parametrize("name", ["TRANSCRIBE_POLL_SECONDS", "TRANSCRIBE_TIMEOUT_SECONDS"])
def test_transcribe_seconds_values(monkeypatch, name):
    monkeypatch.setenv(name, "2.5")
    s = config.load()
    assert getattr(s, name.lower()) == 2.5


@pytest.mark.parametrize("name", ["TRANSCRIBE_POLL_SECONDS", "TRANSCRIBE_TIMEOUT_SECONDS"])
@pytest.mark.parametrize("raw", ["0", "-1", "nan", "inf", "soon"])
def test_bad_transcribe_seconds_raise(monkeypatch, name, raw):
    monkeypatch.setenv(name, raw)
    with pytest.raises(config.ConfigError, match=name):
        config.load()


# ---- provider settings (OpenRouter / Bedrock, Fish Audio / Transcribe) ----


def test_provider_defaults():
    s = config.load()
    assert s.model_provider == "openrouter" and s.hear_provider == "fish_audio"
    assert s.openrouter_api_key is None and s.openrouter_model is None
    assert s.openrouter_base_url == "https://openrouter.ai/api/v1"
    assert s.fish_audio_api_key is None and s.fish_asr_language is None


@pytest.mark.parametrize("raw, expected", [("openrouter", "openrouter"), ("bedrock", "bedrock"),
                                           (" bedrock ", "bedrock"), ("", "openrouter")])
def test_model_provider_values(monkeypatch, raw, expected):
    monkeypatch.setenv("MODEL_PROVIDER", raw)
    assert config.load().model_provider == expected


@pytest.mark.parametrize("raw", ["OpenRouter", "BEDROCK", "openai", "ollama"])
def test_bad_model_provider_raises(monkeypatch, raw):
    monkeypatch.setenv("MODEL_PROVIDER", raw)
    with pytest.raises(config.ConfigError, match="MODEL_PROVIDER"):
        config.load()


@pytest.mark.parametrize("raw, expected", [("fish_audio", "fish_audio"), ("transcribe", "transcribe"),
                                           (" transcribe ", "transcribe"), ("", "fish_audio")])
def test_hear_provider_values(monkeypatch, raw, expected):
    monkeypatch.setenv("HEAR_PROVIDER", raw)
    assert config.load().hear_provider == expected


@pytest.mark.parametrize("raw", ["fish", "Fish_Audio", "whisper", "TRANSCRIBE"])
def test_bad_hear_provider_raises(monkeypatch, raw):
    monkeypatch.setenv("HEAR_PROVIDER", raw)
    with pytest.raises(config.ConfigError, match="HEAR_PROVIDER"):
        config.load()


def test_openrouter_values_are_read_and_stripped(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", " sk-or-1 ")
    monkeypatch.setenv("OPENROUTER_MODEL", " vendor/m:free ")
    s = config.load()
    assert (s.openrouter_api_key, s.openrouter_model) == ("sk-or-1", "vendor/m:free")


def test_require_model_id_openrouter_returns_openrouter_model(monkeypatch):
    monkeypatch.setenv("OPENROUTER_MODEL", "vendor/m:free")
    monkeypatch.setenv("BEDROCK_MODEL_ID", "bedrock-profile")
    assert config.load().require_model_id() == "vendor/m:free"


def test_require_model_id_bedrock_returns_bedrock_id(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "bedrock")
    monkeypatch.setenv("OPENROUTER_MODEL", "vendor/m:free")
    monkeypatch.setenv("BEDROCK_MODEL_ID", "bedrock-profile")
    assert config.load().require_model_id() == "bedrock-profile"


@pytest.mark.parametrize("value", [None, "", "  "])
def test_require_model_id_openrouter_missing_names_openrouter_model(monkeypatch, value):
    monkeypatch.setenv("BEDROCK_MODEL_ID", "bedrock-profile")  # must not be used as a fallback
    if value is not None:
        monkeypatch.setenv("OPENROUTER_MODEL", value)
    with pytest.raises(config.ConfigError, match="OPENROUTER_MODEL"):
        config.load().require_model_id()


@pytest.mark.parametrize("value", [None, "", "  "])
def test_require_openrouter_key(monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("OPENROUTER_API_KEY", value)
    with pytest.raises(config.ConfigError, match="OPENROUTER_API_KEY"):
        config.load().require_openrouter_key()
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-1")
    assert config.load().require_openrouter_key() == "sk-or-1"


@pytest.mark.parametrize("value", [None, "", "  "])
def test_require_fish_key(monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("FISH_AUDIO_API_KEY", value)
    with pytest.raises(config.ConfigError, match="FISH_AUDIO_API_KEY"):
        config.load().require_fish_key()
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "fish-1")
    assert config.load().require_fish_key() == "fish-1"


@pytest.mark.parametrize("raw, expected", [("https://proxy.example/api/v1", "https://proxy.example/api/v1"),
                                           ("https://openrouter.ai/api/v1/", "https://openrouter.ai/api/v1"),
                                           ("http://localhost:8080/v1", "http://localhost:8080/v1"),
                                           ("", "https://openrouter.ai/api/v1")])
def test_openrouter_base_url_values(monkeypatch, raw, expected):
    monkeypatch.setenv("OPENROUTER_BASE_URL", raw)
    assert config.load().openrouter_base_url == expected


@pytest.mark.parametrize("raw", ["openrouter.ai/api/v1", "ftp://x", "localhost"])
def test_bad_openrouter_base_url_raises(monkeypatch, raw):
    monkeypatch.setenv("OPENROUTER_BASE_URL", raw)
    with pytest.raises(config.ConfigError, match="OPENROUTER_BASE_URL"):
        config.load()


@pytest.mark.parametrize("raw, expected", [("en", "en"), (" hi ", "hi"), ("", None)])
def test_fish_asr_language_values(monkeypatch, raw, expected):
    monkeypatch.setenv("FISH_ASR_LANGUAGE", raw)
    assert config.load().fish_asr_language == expected


def test_repr_hides_api_keys(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-secret")
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "fish-secret")
    text = repr(config.load())
    assert "sk-or-secret" not in text and "fish-secret" not in text
    assert "openrouter_api_key=***" in text and "openrouter_model=None" in text


def test_env_file_sets_provider_keys(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("OPENROUTER_API_KEY=sk-or-file\nOPENROUTER_MODEL=vendor/m:free\nFISH_AUDIO_API_KEY=fish-file\n")
    assert config.load_env_file(f) == ["OPENROUTER_API_KEY", "OPENROUTER_MODEL", "FISH_AUDIO_API_KEY"]
    s = config.load()
    assert s.require_openrouter_key() == "sk-or-file" and s.require_model_id() == "vendor/m:free"
    assert s.require_fish_key() == "fish-file"


def test_fish_model_and_timeout_defaults():
    s = config.load()
    assert s.fish_asr_model == "transcribe-2-pro"  # sent explicitly: Fish bills a missing header as transcribe-1
    assert s.fish_timeout_seconds == 900.0


def test_fish_model_and_timeout_set(monkeypatch):
    monkeypatch.setenv("FISH_ASR_MODEL", " transcribe-1-pro ")
    monkeypatch.setenv("FISH_TIMEOUT_SECONDS", "120")
    s = config.load()
    assert (s.fish_asr_model, s.fish_timeout_seconds) == ("transcribe-1-pro", 120.0)


@pytest.mark.parametrize("raw", ["0", "-5", "abc", "nan", "inf"])
def test_bad_fish_timeout_raises(monkeypatch, raw):
    monkeypatch.setenv("FISH_TIMEOUT_SECONDS", raw)
    with pytest.raises(config.ConfigError, match="FISH_TIMEOUT_SECONDS"):
        config.load()
