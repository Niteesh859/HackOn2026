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
    record = {"models": [], "agents": [], "calls": []}

    class BedrockModel:
        def __init__(self, **kwargs):
            record["models"].append(kwargs)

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
    strands.models = models
    monkeypatch.setitem(sys.modules, "strands", strands)
    monkeypatch.setitem(sys.modules, "strands.models", models)
    return record


@pytest.fixture(autouse=True)
def env(monkeypatch):
    for name in ("BEDROCK_MODEL_ID", "AWS_REGION", "AWS_DEFAULT_REGION", "MODEL_TEMPERATURE", "RECIPE_BUCKET"):
        monkeypatch.delenv(name, raising=False)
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
    assert record == {"models": [], "agents": [], "calls": []}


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
