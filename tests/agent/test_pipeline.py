"""agent.pipeline: the backend entry point generate() and the v2 -> backend shape adapter."""
import io
import json
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from agent import pipeline
from agent.config import ConfigError
from agent.schema import RecipeFile, Segment
from backend.shared.jobs import package

FIX = Path(__file__).resolve().parents[1] / "fixtures"
RID = "0123456789abcdef0123456789abcdef"
KEY = f"audio/{RID}"


def fixture_recipe(**changes) -> RecipeFile:
    data = json.loads((FIX / "recipe_file.json").read_text())
    data.update(changes)
    return RecipeFile.model_validate(data)


def load_segments():
    return [Segment.model_validate(s) for s in json.loads((FIX / "segments.json").read_text())]


def fixture_draft():
    d = json.loads((FIX / "recipe_file.json").read_text())
    for k in ("schema_version", "recipe_id"):
        d.pop(k)
    for s in d["steps"]:
        s.pop("start_seconds")
    for q in d["questions"]:
        q.pop("answer")
    return {"is_recipe": True, **d}


def step(id, text, segs, cue=None, note=None):
    return dict(id=id, text=text, cue=cue, note=note, from_segments=segs, start_seconds=0.0)


def ing(id, name, segs, amount=None, note=None):
    return dict(id=id, name=name, amount=amount, note=note, from_segments=segs)


def q(id, text, about):
    return dict(id=id, text=text, about=about, answer=None)


# --- to_backend --------------------------------------------------------------------------

def test_fixture_converts_to_the_backend_shape():
    out = pipeline.to_backend(fixture_recipe())
    assert out == {
        "title": "Masala chai",
        "ingredients": ["1.5 cups water", "ginger — Crushed.",
                        "tulsi leaves — Optional, a nice addition in winter."],
        "steps": [
            {"id": "s1", "text": "Put the water on high heat with the crushed ginger and cardamom."},
            {"id": "s2", "text": "Add the tea leaves and boil."},
        ],
        "highlights": ["Step 2: jab tak rang achha gehra na ho jaye", "Step 2 tip: Don't let it boil over.",
                       "Dadi makes this every morning; stronger in winter."],
        "questions": [
            {"questionId": "q1", "stepId": "s1", "ingredientIndex": 1, "prompt": "How much ginger?",
             "template": "Put the water on high heat with the crushed ginger and cardamom. (ginger: {answer})"},
            {"questionId": "q2", "stepId": "s2", "ingredientIndex": 2, "prompt": "How many tulsi leaves, if you add them?",
             "template": "Add the tea leaves and boil. (tulsi leaves: {answer})"},
        ],
    }


def test_converted_fixture_passes_backend_package():
    out = package(pipeline.to_backend(fixture_recipe()))
    assert out["status"] == "NEEDS_INPUT" and out["openQuestionCount"] == 2
    assert [s["uncertain"] for s in out["steps"]] == [True, True]


def test_no_questions_is_ready_in_backend():
    out = package(pipeline.to_backend(fixture_recipe(questions=[], ingredients=[
        ing("i1", "water", [1], amount="1.5 cups")])))
    assert out["status"] == "READY" and out["questions"] == []


def test_no_notes_and_no_cues_gives_no_highlights():
    recipe = fixture_recipe(notes=None, steps=[step("s1", "Boil.", [1])], questions=[],
                            ingredients=[ing("i1", "water", [1], amount="1 cup")])
    assert pipeline.to_backend(recipe)["highlights"] == []


def test_question_about_a_step_uses_that_step():
    recipe = fixture_recipe(questions=[q("q1", "Until when?", "s2")],
                            ingredients=[ing("i1", "water", [1], amount="1 cup")])
    [out] = pipeline.to_backend(recipe)["questions"]
    assert out == {"questionId": "q1", "stepId": "s2", "prompt": "Until when?",
                   "template": "Add the tea leaves and boil. ({answer})"}


def test_ingredient_question_goes_to_the_nearest_step_by_segment_gap():
    recipe = fixture_recipe(
        steps=[step("s1", "A.", [1, 2]), step("s2", "B.", [6, 7]), step("s3", "C.", [10])],
        ingredients=[ing("i1", "salt", [8])], questions=[q("q1", "How much salt?", "i1")])
    [out] = pipeline.to_backend(recipe)["questions"]
    assert out["stepId"] == "s2"  # gap 1 to s2, 2 to s3


def test_ingredient_question_tie_goes_to_the_earlier_step():
    recipe = fixture_recipe(
        steps=[step("s1", "A.", [1]), step("s2", "B.", [5])],
        ingredients=[ing("i1", "salt", [3])], questions=[q("q1", "How much salt?", "i1")])
    assert pipeline.to_backend(recipe)["questions"][0]["stepId"] == "s1"


def test_two_questions_on_one_step_are_merged_keeping_the_first_id():
    recipe = fixture_recipe(
        steps=[step("s1", "Mix.", [1, 2])],
        ingredients=[ing("i1", "salt", [1]), ing("i2", "chilli", [2])],
        questions=[q("q1", "How much salt?", "i1"), q("q2", "How much chilli?", "i2")])
    [out] = pipeline.to_backend(recipe)["questions"]
    assert out == {"questionId": "q1", "stepId": "s1", "prompt": "How much salt? How much chilli?",
                   "template": "Mix. ({answer})"}
    assert package(pipeline.to_backend(recipe))["openQuestionCount"] == 1


def test_general_question_takes_the_first_step_without_a_question():
    recipe = fixture_recipe(
        steps=[step("s1", "A.", [1]), step("s2", "B.", [2])],
        ingredients=[ing("i1", "salt", [1])],
        questions=[q("q1", "Anything else?", None), q("q2", "How much salt?", "i1")])
    out = pipeline.to_backend(recipe)["questions"]
    assert [(x["questionId"], x["stepId"]) for x in out] == [("q2", "s1"), ("q1", "s2")]


def test_general_question_with_every_step_taken_merges_into_the_first():
    recipe = fixture_recipe(
        steps=[step("s1", "A.", [1])], ingredients=[ing("i1", "salt", [1])],
        questions=[q("q1", "How much salt?", "i1"), q("q2", "Anything else?", None)])
    [out] = pipeline.to_backend(recipe)["questions"]
    assert out["prompt"] == "How much salt? Anything else?" and out["template"] == "A. ({answer})"


def test_unknown_about_id_is_treated_as_general():
    recipe = fixture_recipe(steps=[step("s1", "A.", [1])], ingredients=[],
                            questions=[q("q1", "What?", "i9")])
    assert pipeline.to_backend(recipe)["questions"][0]["stepId"] == "s1"


def test_literal_answer_placeholder_in_step_text_keeps_one_placeholder():
    recipe = fixture_recipe(steps=[step("s1", "Write {answer} here.", [1])], ingredients=[],
                            questions=[q("q1", "What?", "s1")])
    [out] = pipeline.to_backend(recipe)["questions"]
    assert out["template"].count("{answer}") == 1
    package(pipeline.to_backend(recipe))  # does not raise


# --- AgentError ---------------------------------------------------------------------------

@pytest.mark.parametrize("reason,code", [("no_speech", "NO_SPEECH"), ("not_a_recipe", "NOT_A_RECIPE"),
                                         ("model_output_invalid", "INVALID_AGENT_OUTPUT"),
                                         ("transcription_failed", "PROCESSING_FAILED")])
def test_agent_error_maps_reason_to_backend_code(reason, code):
    exc = pipeline.AgentError(reason, "secret transcript words")
    assert exc.error_code == code and exc.reason == reason
    assert "secret" not in str(exc)


def test_agent_error_unknown_reason_is_a_programming_error():
    with pytest.raises(ValueError):
        pipeline.AgentError("weird")


def test_error_codes_cover_every_failure_reason():
    from agent.schema import FAILURE_REASONS
    assert set(pipeline.ERROR_CODES) == set(FAILURE_REASONS)


# --- generate -----------------------------------------------------------------------------

class FakeS3:
    def __init__(self, body=b"audio-bytes", content_type="audio/mp4", fail=False):
        self.body, self.content_type, self.fail, self.calls = body, content_type, fail, []

    def get_object(self, Bucket, Key):
        self.calls.append(("get", Bucket, Key))
        if self.fail:
            raise ClientError({"Error": {"Code": "NoSuchKey", "Message": "no"}}, "GetObject")
        return {"Body": io.BytesIO(self.body)}

    def head_object(self, Bucket, Key):
        if self.fail:
            raise ClientError({"Error": {"Code": "404", "Message": "no"}}, "HeadObject")
        return {"ContentType": self.content_type}

    def put_object(self, **kw):  # generate must never write
        pytest.fail("generate wrote to S3")


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("AUDIO_BUCKET", "bucket-1")
    monkeypatch.delenv("HEAR_PROVIDER", raising=False)


def gen(s3=None, *, heard=None, segments=None, draft=None, **kw):
    heard_calls = [] if heard is None else heard
    def hear(data, filename):
        heard_calls.append((data, filename))
        return {"raw": True}
    return pipeline.generate(
        recipeId=kw.pop("recipeId", RID), audioKey=kw.pop("audioKey", KEY),
        hear_bytes_fn=kw.pop("hear_bytes_fn", hear),
        prepare_fn=kw.pop("prepare_fn", lambda raw: segments if segments is not None else load_segments()),
        call_model=kw.pop("call_model", lambda s, u: draft if draft is not None else fixture_draft()),
        s3_client=s3 or FakeS3(), **kw)


def test_generate_returns_backend_shape_and_reads_the_audio(env):
    s3, heard = FakeS3(), []
    out = gen(s3, heard=heard)
    assert package(out)["status"] == "NEEDS_INPUT"
    assert out["title"] == "Masala chai"
    assert heard == [(b"audio-bytes", f"{RID}.m4a")]
    assert s3.calls == [("get", "bucket-1", KEY)]


@pytest.mark.parametrize("ctype,name", [("audio/mpeg", f"{RID}.mp3"), ("audio/wav", f"{RID}.wav"),
                                        ("audio/webm", f"{RID}.webm"), ("audio/ogg", RID), (None, RID)])
def test_generate_names_the_file_from_the_content_type(env, ctype, name):
    heard = []
    gen(FakeS3(content_type=ctype), heard=heard)
    assert heard[0][1] == name


@pytest.mark.parametrize("key,rid", [
    ("audio/u1/r1.m4a", RID),                      # agent's old key format
    (f"audio/{RID}.m4a", RID),                     # extension
    (f"audio/{'f' * 32}", RID),                    # other recipe
    (f"recipes/{RID}", RID),                       # wrong prefix
    ("audio/ABCDEF0123456789ABCDEF0123456789", "ABCDEF0123456789ABCDEF0123456789"),  # not lower hex
])
def test_generate_rejects_a_key_that_does_not_match(env, key, rid):
    s3 = FakeS3()
    with pytest.raises(ValueError):
        gen(s3, audioKey=key, recipeId=rid)
    assert s3.calls == []


def test_generate_without_audio_bucket_is_config_error(monkeypatch):
    monkeypatch.delenv("AUDIO_BUCKET", raising=False)
    with pytest.raises(ConfigError):
        gen()


def test_generate_with_transcribe_provider_is_config_error(env, monkeypatch):
    monkeypatch.setenv("HEAR_PROVIDER", "transcribe")
    with pytest.raises(ConfigError):
        gen(hear_bytes_fn=None)


def test_generate_without_fish_key_is_config_error(env, monkeypatch):
    monkeypatch.delenv("FISH_AUDIO_API_KEY", raising=False)
    with pytest.raises(ConfigError):
        gen(hear_bytes_fn=None)


def test_generate_unreadable_audio_is_transcription_failed(env):
    with pytest.raises(pipeline.AgentError) as e:
        gen(FakeS3(fail=True))
    assert e.value.reason == "transcription_failed" and e.value.error_code == "PROCESSING_FAILED"


def test_generate_fish_failure_is_transcription_failed(env):
    from agent.hear import HearError
    def hear(data, filename):
        raise HearError("fish said 500")
    with pytest.raises(pipeline.AgentError) as e:
        gen(hear_bytes_fn=hear)
    assert e.value.reason == "transcription_failed" and e.value.detail == "fish said 500"


def test_generate_malformed_transcript_is_transcription_failed(env):
    def bad(raw):
        raise ValueError("no results")
    with pytest.raises(pipeline.AgentError) as e:
        gen(prepare_fn=bad)
    assert e.value.reason == "transcription_failed"


def test_generate_too_few_words_is_no_speech(env):
    with pytest.raises(pipeline.AgentError) as e:
        gen(segments=[Segment(id=1, speaker="main", start=0, end=1, text="bas")])
    assert e.value.error_code == "NO_SPEECH"


def test_generate_not_a_recipe(env):
    with pytest.raises(pipeline.AgentError) as e:
        gen(draft={"is_recipe": False})
    assert e.value.error_code == "NOT_A_RECIPE"


def test_generate_invalid_model_output_twice(env):
    bad = fixture_draft()
    bad["questions"] = []
    with pytest.raises(pipeline.AgentError) as e:
        gen(draft=bad)
    assert e.value.error_code == "INVALID_AGENT_OUTPUT"


def test_generate_unexpected_model_bug_propagates(env):
    def boom(s, u):
        raise RuntimeError("bug")
    with pytest.raises(RuntimeError):
        gen(call_model=boom)


def test_ingredient_answer_updates_list_and_step_without_exposing_internal_target():
    from decimal import Decimal
    from backend.shared.recipes import answer, view

    row = package(pipeline.to_backend(fixture_recipe()))
    row["ownerId"] = "cook"
    row["questions"][0]["ingredientIndex"] = Decimal(1)
    assert "ingredientIndex" not in view(row, "cook")["questions"][0]
    answer(row, dict(questionId="q1", action="answer", answer="1 inch"))
    assert row["ingredients"][1].startswith("1 inch ginger")
    assert "Crushed." in row["ingredients"][1]
    assert "ginger: 1 inch" in row["steps"][0]["text"]
    before = row["ingredients"].copy()
    answer(row, dict(questionId="q2", action="skip"))
    assert row["ingredients"] == before
    assert row["status"] == "READY"


@pytest.mark.parametrize("index", [-1, 3, True, "1", None, 2])
def test_invalid_or_duplicate_ingredient_target_is_rejected(index):
    from backend.shared.recipes import Problem

    result = pipeline.to_backend(fixture_recipe())
    result["questions"][0]["ingredientIndex"] = index
    with pytest.raises(Problem):
        package(result)
