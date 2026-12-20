"""agent/model.py with fake `strands` modules: no network, no Bedrock, no real Strands."""
import sys
import types

import pytest

from agent import config, model
from agent.schema import DraftRecipe


class FakeResult:
    def __init__(self, structured_output, stop_reason="end_turn"):
        self.structured_output = structured_output
        self.stop_reason = stop_reason


def install_fake_strands(monkeypatch, structured_output):
    """Put fake `strands` and `strands.models` into sys.modules; returns the call record."""
    record = {"models": [], "openai_models": [], "agents": [], "calls": []}

    class BedrockModel:
        def __init__(self, **kwargs):
            record["models"].append(kwargs)

    class OpenAIModel:
        def __init__(self, **kwargs):
            record["openai_models"].append(kwargs)

    class Agent:
        def __init__(self, **kwargs):
            record["agents"].append(kwargs)

        def __call__(self, prompt, **kwargs):
            record["calls"].append((prompt, kwargs))
            return FakeResult(structured_output)

    strands = types.ModuleType("strands")
    strands.Agent = Agent
    models = types.ModuleType("strands.models")
    models.BedrockModel = BedrockModel
    openai_mod = types.ModuleType("strands.models.openai")
    openai_mod.OpenAIModel = OpenAIModel
    models.openai = openai_mod
    strands.models = models
    monkeypatch.setitem(sys.modules, "strands", strands)
    monkeypatch.setitem(sys.modules, "strands.models", models)
    monkeypatch.setitem(sys.modules, "strands.models.openai", openai_mod)
    return record


EMPTY_RECORD = {"models": [], "openai_models": [], "agents": [], "calls": []}


@pytest.fixture(autouse=True)
def env(monkeypatch):
    for name in ("BEDROCK_MODEL_ID", "AWS_REGION", "AWS_DEFAULT_REGION", "MODEL_TEMPERATURE", "RECIPE_BUCKET",
                 "MODEL_PROVIDER", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "OPENROUTER_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    # the tests below this fixture are the Bedrock path (openrouter is the default; set bedrock explicitly)
    monkeypatch.setenv("MODEL_PROVIDER", "bedrock")
    monkeypatch.setenv("BEDROCK_MODEL_ID", "test-model")
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    monkeypatch.setenv("MODEL_TEMPERATURE", "0.2")


def test_bedrock_model_gets_settings_from_config(monkeypatch):
    record = install_fake_strands(monkeypatch, DraftRecipe(is_recipe=False))
    model.call_extract_model("SYSTEM", "USER")
    assert record["models"] == [{"model_id": "test-model", "region_name": "ap-south-1", "temperature": 0.2}]
    agent_kwargs = record["agents"][0]
    assert agent_kwargs["system_prompt"] == "SYSTEM"
    assert agent_kwargs["tools"] == [] and agent_kwargs["callback_handler"] is None


def test_unset_region_passes_none(monkeypatch):
    monkeypatch.delenv("AWS_REGION")
    record = install_fake_strands(monkeypatch, DraftRecipe(is_recipe=False))
    model.call_extract_model("SYSTEM", "USER")
    assert record["models"][0]["region_name"] is None


def test_agent_is_called_once_with_structured_output_and_one_attempt(monkeypatch):
    record = install_fake_strands(monkeypatch, DraftRecipe(is_recipe=False))
    model.call_extract_model("SYSTEM", "USER")
    assert record["calls"] == [("USER", {"structured_output_model": DraftRecipe,
                                         "limits": {"structured_output_attempts": 1}})]


def test_structured_output_is_returned_as_dict(monkeypatch):
    draft = DraftRecipe(is_recipe=True, title="Chai")
    install_fake_strands(monkeypatch, draft)
    assert model.call_extract_model("SYSTEM", "USER") == draft.model_dump()


def test_no_structured_output_raises_value_error(monkeypatch):
    install_fake_strands(monkeypatch, None)
    with pytest.raises(ValueError, match="no structured output"):
        model.call_extract_model("SYSTEM", "USER")


def test_missing_model_id_raises_config_error_before_agent_is_built(monkeypatch):
    monkeypatch.delenv("BEDROCK_MODEL_ID")
    record = install_fake_strands(monkeypatch, DraftRecipe(is_recipe=False))
    with pytest.raises(config.ConfigError):
        model.call_extract_model("SYSTEM", "USER")
    assert record == EMPTY_RECORD


def test_missing_model_id_raises_config_error_before_strands_import(monkeypatch):
    # regression: strands was imported first, so a missing package hid the ConfigError
    monkeypatch.delenv("BEDROCK_MODEL_ID")
    monkeypatch.setitem(sys.modules, "strands", None)  # any `import strands` now fails
    with pytest.raises(config.ConfigError):
        model.call_extract_model("SYSTEM", "USER")


def test_bad_temperature_raises_config_error_before_agent_is_built(monkeypatch):
    monkeypatch.setenv("MODEL_TEMPERATURE", "warm")
    record = install_fake_strands(monkeypatch, DraftRecipe(is_recipe=False))
    with pytest.raises(config.ConfigError):
        model.call_extract_model("SYSTEM", "USER")
    assert record["agents"] == []


def test_strands_parse_error_reaches_the_caller(monkeypatch):
    class StructuredOutputError(Exception):
        pass

    def boom(self, prompt, **kwargs):
        raise StructuredOutputError("bad json")

    install_fake_strands(monkeypatch, None)
    monkeypatch.setattr(sys.modules["strands"].Agent, "__call__", boom)
    with pytest.raises(StructuredOutputError):
        model.call_extract_model("SYSTEM", "USER")


# ---- OpenRouter provider (default) ----


@pytest.fixture
def openrouter(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_MODEL", "vendor/some-model:free")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")


def test_openrouter_is_the_default_provider(monkeypatch, openrouter):
    monkeypatch.delenv("MODEL_PROVIDER")
    record = install_fake_strands(monkeypatch, DraftRecipe(is_recipe=False))
    model.call_extract_model("SYSTEM", "USER")
    assert record["models"] == [] and len(record["openai_models"]) == 1


def test_openrouter_model_gets_base_url_key_model_id_and_temperature(monkeypatch, openrouter):
    record = install_fake_strands(monkeypatch, DraftRecipe(is_recipe=False))
    model.call_extract_model("SYSTEM", "USER")
    assert record["openai_models"] == [{
        "client_args": {"base_url": "https://openrouter.ai/api/v1", "api_key": "sk-or-test"},
        "model_id": "vendor/some-model:free",
        "params": {"temperature": 0.2},
    }]
    assert record["models"] == []
    agent_kwargs = record["agents"][0]
    assert agent_kwargs["system_prompt"] == "SYSTEM"
    assert agent_kwargs["tools"] == [] and agent_kwargs["callback_handler"] is None


def test_openrouter_custom_base_url_is_passed(monkeypatch, openrouter):
    monkeypatch.setenv("OPENROUTER_BASE_URL", "https://proxy.example/api/v1/")
    record = install_fake_strands(monkeypatch, DraftRecipe(is_recipe=False))
    model.call_extract_model("SYSTEM", "USER")
    assert record["openai_models"][0]["client_args"]["base_url"] == "https://proxy.example/api/v1"


def test_openrouter_called_once_with_same_structured_output_args(monkeypatch, openrouter):
    draft = DraftRecipe(is_recipe=True, title="Chai")
    record = install_fake_strands(monkeypatch, draft)
    assert model.call_extract_model("SYSTEM", "USER") == draft.model_dump()
    assert record["calls"] == [("USER", {"structured_output_model": DraftRecipe,
                                         "limits": {"structured_output_attempts": 1}})]


def test_openrouter_no_structured_output_raises_value_error(monkeypatch, openrouter):
    install_fake_strands(monkeypatch, None)
    with pytest.raises(ValueError, match="no structured output"):
        model.call_extract_model("SYSTEM", "USER")


@pytest.mark.parametrize("missing, named", [("OPENROUTER_MODEL", "OPENROUTER_MODEL"),
                                            ("OPENROUTER_API_KEY", "OPENROUTER_API_KEY")])
def test_openrouter_missing_setting_raises_before_agent_is_built(monkeypatch, openrouter, missing, named):
    monkeypatch.delenv(missing)
    record = install_fake_strands(monkeypatch, DraftRecipe(is_recipe=False))
    with pytest.raises(config.ConfigError, match=named):
        model.call_extract_model("SYSTEM", "USER")
    assert record == EMPTY_RECORD


@pytest.mark.parametrize("missing", ["OPENROUTER_MODEL", "OPENROUTER_API_KEY"])
def test_openrouter_missing_setting_raises_before_strands_or_openai_import(monkeypatch, openrouter, missing):
    # same pattern as the Bedrock regression: settings are checked before any provider import
    monkeypatch.delenv(missing)
    monkeypatch.setitem(sys.modules, "strands", None)
    monkeypatch.setitem(sys.modules, "strands.models.openai", None)
    monkeypatch.setitem(sys.modules, "openai", None)
    with pytest.raises(config.ConfigError, match=missing):
        model.call_extract_model("SYSTEM", "USER")


def test_openrouter_ignores_bedrock_model_id(monkeypatch, openrouter):
    # BEDROCK_MODEL_ID is set by the env fixture; it must not leak into the OpenRouter call
    record = install_fake_strands(monkeypatch, DraftRecipe(is_recipe=False))
    model.call_extract_model("SYSTEM", "USER")
    assert record["openai_models"][0]["model_id"] == "vendor/some-model:free"


def test_bedrock_needs_no_openrouter_settings(monkeypatch):
    # env fixture: provider bedrock, no OPENROUTER_* set -> Bedrock path still works
    record = install_fake_strands(monkeypatch, DraftRecipe(is_recipe=False))
    model.call_extract_model("SYSTEM", "USER")
    assert record["openai_models"] == [] and len(record["models"]) == 1


def test_bad_provider_raises_config_error_before_agent_is_built(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "OpenRouter")
    record = install_fake_strands(monkeypatch, DraftRecipe(is_recipe=False))
    with pytest.raises(config.ConfigError, match="MODEL_PROVIDER"):
        model.call_extract_model("SYSTEM", "USER")
    assert record == EMPTY_RECORD


def test_importing_model_needs_no_provider_package():
    import importlib
    import subprocess

    code = ("import sys; sys.modules['strands'] = None; sys.modules['openai'] = None; "
            "import agent.model")
    from pathlib import Path
    root = Path(importlib.import_module("agent").__path__[0]).parent
    subprocess.run([sys.executable, "-c", code], check=True, cwd=root)
