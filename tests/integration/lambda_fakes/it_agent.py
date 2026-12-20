"""Test-only agent callable for the local stack: AGENT_HANDLER=it_agent:generate.

Runs the REAL agent.pipeline.generate (S3 read, extract retries, check, v2 -> backend shape)
with only the two outside calls replaced:
- hearing (Fish Audio): the uploaded bytes name a scenario, b"it:<scenario>"; segments are the
  saved real Fish segments of an eval sample (it_data/<clip>.json, put in the ZIP by build_zip.py)
- model (OpenRouter): the saved real model reply for that sample, unless the scenario is live

Scenarios:
- C01 / C04          -> saved segments + saved model reply (C01: 2 questions, C04: none)
- no_speech          -> one short segment; the pipeline stops before the model
- not_a_recipe       -> C01 segments, model says is_recipe=false
- invalid            -> C01 segments, model reply breaks the schema every time
- fish_down          -> hearing fails (HearError)
- model_bug          -> the model call raises RuntimeError
- imports            -> imports the real model stack (strands, openai, agent.model), then as C04
- live:<clip>        -> saved segments, the REAL configured model (needs OPENROUTER_* in the Lambda env)
- anything else      -> HearError("unknown scenario")
"""

import json
from pathlib import Path

from agent import pipeline
from agent.hear import HearError
from agent.extract import _default_call_model
from agent.schema import Segment

DATA = Path(__file__).resolve().parent / "it_data"


def sample(clip: str) -> dict:
    return json.loads((DATA / f"{clip}.json").read_text(encoding="utf-8"))


def draft_from(recipe: dict) -> dict:
    """A saved RecipeFile back to the model's draft shape (computed fields removed)."""
    d = {k: v for k, v in recipe.items() if k not in ("schema_version", "recipe_id")}
    d["steps"] = [{k: v for k, v in s.items() if k != "start_seconds"} for s in d["steps"]]
    d["questions"] = [{k: v for k, v in q.items() if k != "answer"} for q in d["questions"]]
    return {"is_recipe": True, **d}


def _never(system, user):
    raise AssertionError("no_speech must stop before the model")


def plan(scenario: str):
    """scenario -> (segments as dicts, call_model or None for the real model)."""
    if scenario.startswith("live:"):
        return sample(scenario[5:])["segments"], None
    if scenario == "imports":
        import openai  # noqa: F401
        import strands  # noqa: F401
        from agent import model  # noqa: F401
        scenario = "C04"
    if scenario in ("C01", "C04"):
        s = sample(scenario)
        return s["segments"], lambda system, user: draft_from(s["recipe"])
    c01 = sample("C01")
    if scenario == "no_speech":
        return [dict(id=1, speaker="main", start=0, end=1, text="bas itna", low_confidence_words=[])], _never
    if scenario == "not_a_recipe":
        return c01["segments"], lambda system, user: {"is_recipe": False}
    if scenario == "invalid":
        return c01["segments"], lambda system, user: {"is_recipe": True, "invented_field": 1}
    if scenario == "model_bug":
        def boom(system, user):
            raise RuntimeError("model bug")
        return c01["segments"], boom
    raise HearError(f"unknown scenario {scenario!r}")


def generate(*, recipeId, audioKey):
    state = {}

    def hear(data: bytes, filename: str) -> dict:
        text = data.decode("utf-8", "replace").strip()  # tests pad to keep a byte size
        print(f"it_agent recipe={recipeId} filename={filename} scenario={text}", flush=True)
        if not text.startswith("it:"):
            raise HearError("not an it: upload")
        if text == "it:fish_down":
            raise HearError("fish is down")
        state["segments"], state["call_model"] = plan(text[3:])
        return {"scenario": text}

    def prepare(raw):
        return [Segment.model_validate(s) for s in state["segments"]]

    def call_model(system, user):
        # chosen after hearing: None means a live scenario -> the agent's real model call
        fake = state["call_model"]
        return (fake or _default_call_model)(system, user)

    return pipeline.generate(recipeId=recipeId, audioKey=audioKey, hear_bytes_fn=hear,
                             prepare_fn=prepare, call_model=call_model)
