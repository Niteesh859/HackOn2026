"""build_recipe_from_segments wires extract + check (fake model, no network)."""
import json
import logging
from pathlib import Path

import pytest

from agent import contracts
from agent.schema import PipelineFailure, Segment

FIX = Path(__file__).resolve().parents[1] / "fixtures"


def load_segments():
    return [Segment.model_validate(s) for s in json.loads((FIX / "segments.json").read_text())]


def fixture_draft():
    d = json.loads((FIX / "recipe_file.json").read_text())
    for k in ("schema_version", "recipe_id"):
        d.pop(k)
    for s in d["steps"]:
        s.pop("start_seconds")
    for q in d["questions"]:
        q.pop("answer"); q.pop("state")
    return {"is_recipe": True, **d}


def test_good_draft_gives_the_fixture_recipe_file():
    recipe = contracts.build_recipe_from_segments(load_segments(), "abc123", call_model=lambda s, u: fixture_draft())
    assert recipe.model_dump() == json.loads((FIX / "recipe_file.json").read_text())


def test_too_few_main_words_is_no_speech_without_a_model_call():
    calls = []
    segs = [Segment(id=1, speaker="main", start=0, end=1, text="bas itna"),
            Segment(id=2, speaker="other", start=1, end=2, text=" ".join(["word"] * 40))]
    with pytest.raises(PipelineFailure) as e:
        contracts.build_recipe_from_segments(segs, "r1", call_model=lambda s, u: calls.append(1))
    assert e.value.reason == "no_speech" and calls == []


def test_rule_breaking_draft_twice_is_model_output_invalid():
    bad = fixture_draft()
    bad["questions"] = []  # i2 has no amount and no question
    calls = []
    def fake(s, u):
        calls.append(1)
        return bad
    with pytest.raises(PipelineFailure) as e:
        contracts.build_recipe_from_segments(load_segments(), "r1", call_model=fake)
    assert e.value.reason == "model_output_invalid" and len(calls) == 2


def test_model_saying_no_recipe_is_not_a_recipe():
    with pytest.raises(PipelineFailure) as e:
        contracts.build_recipe_from_segments(load_segments(), "r1", call_model=lambda s, u: {"is_recipe": False})
    assert e.value.reason == "not_a_recipe"


def words_segment(seg_id, speaker, count):
    return Segment(id=seg_id, speaker=speaker, start=0, end=1, text=" ".join(["word"] * count))


def test_main_word_count():
    assert contracts.main_word_count([]) == 0
    assert contracts.main_word_count([words_segment(1, "other", 30)]) == 0
    assert contracts.main_word_count([Segment(id=1, speaker="main", start=0, end=1, text="   ")]) == 0
    assert contracts.main_word_count([Segment(id=1, speaker="main", start=0, end=1, text="ek  do\tteen\nchaar")]) == 4
    assert contracts.main_word_count([words_segment(1, "main", 3), words_segment(2, "main", 5)]) == 8


def test_no_segments_is_no_speech():
    with pytest.raises(PipelineFailure) as e:
        contracts.build_recipe_from_segments([], "r1", call_model=lambda s, u: {"is_recipe": False})
    assert e.value.reason == "no_speech"


def test_19_main_words_is_no_speech_and_20_reaches_the_model():
    calls = []
    def fake(s, u):
        calls.append(1)
        return {"is_recipe": False}
    with pytest.raises(PipelineFailure) as e:
        contracts.build_recipe_from_segments([words_segment(1, "main", 19)], "r1", call_model=fake)
    assert e.value.reason == "no_speech" and calls == []
    with pytest.raises(PipelineFailure) as e:
        contracts.build_recipe_from_segments([words_segment(1, "main", 20)], "r1", call_model=fake)
    assert e.value.reason == "not_a_recipe" and calls == [1]


def test_not_a_recipe_is_not_retried():
    calls = []
    def fake(s, u):
        calls.append(1)
        return {"is_recipe": False}
    with pytest.raises(PipelineFailure):
        contracts.build_recipe_from_segments(load_segments(), "r1", call_model=fake)
    assert len(calls) == 1


def test_rule_breaking_draft_then_good_draft_succeeds():
    bad = fixture_draft()
    bad["questions"] = []
    outputs = [bad, fixture_draft()]
    recipe = contracts.build_recipe_from_segments(load_segments(), "r1", call_model=lambda s, u: outputs.pop(0))
    assert recipe.recipe_id == "r1" and outputs == []


def test_unexpected_model_error_propagates():
    def fake(s, u):
        raise RuntimeError("no credentials")
    with pytest.raises(RuntimeError):
        contracts.build_recipe_from_segments(load_segments(), "r1", call_model=fake)


def test_empty_recipe_id_raises_before_any_model_call():
    # Regression: a blank recipe_id used to cost a model call before check() rejected it.
    calls = []
    def fake(s, u):
        calls.append(1)
        return fixture_draft()
    for bad_id in ("", "  "):
        with pytest.raises(ValueError):
            contracts.build_recipe_from_segments(load_segments(), bad_id, call_model=fake)
    assert calls == []


def info_lines(caplog):
    return [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]


def test_logs_one_info_line_per_step_with_recipe_id(caplog):
    # Regression: on success the extract step logged no line with the recipe id,
    # and extract logged one INFO line per attempt (§12: one line per step).
    caplog.set_level(logging.INFO, logger="agent")
    bad = fixture_draft()
    bad["questions"] = []
    outputs = [bad, fixture_draft()]
    contracts.build_recipe_from_segments(load_segments(), "abc123", call_model=lambda s, u: outputs.pop(0))
    lines = info_lines(caplog)
    assert len(lines) == 2
    assert lines[0].startswith("recipe=abc123 step=extract outcome=ok duration=")
    assert lines[1].startswith("recipe=abc123 step=check outcome=ok duration=")


def test_failure_logs_reason_but_no_transcript_or_detail(caplog):
    caplog.set_level(logging.INFO, logger="agent")
    bad = fixture_draft()
    bad["questions"] = []
    with pytest.raises(PipelineFailure):
        contracts.build_recipe_from_segments(load_segments(), "abc123", call_model=lambda s, u: bad)
    lines = info_lines(caplog)
    assert len(lines) == 1
    assert lines[0].startswith("recipe=abc123 step=extract outcome=model_output_invalid duration=")
    for seg in load_segments():
        assert seg.text not in lines[0]
    assert "i2" not in lines[0]


def test_prepare_local_run_returns_model_id_from_env(monkeypatch):
    monkeypatch.setattr(contracts.config, "load_env_file", lambda: [])
    monkeypatch.setenv("MODEL_PROVIDER", "bedrock")  # openrouter is the default since the free-providers decision
    monkeypatch.setenv("BEDROCK_MODEL_ID", "some-profile")
    assert contracts.prepare_local_run() == "some-profile"


def test_prepare_local_run_returns_openrouter_model_by_default(monkeypatch):
    monkeypatch.setattr(contracts.config, "load_env_file", lambda: [])
    monkeypatch.delenv("MODEL_PROVIDER", raising=False)
    monkeypatch.setenv("OPENROUTER_MODEL", "some/model:free")
    assert contracts.prepare_local_run() == "some/model:free"


def test_prepare_local_run_without_model_id_raises_config_error(monkeypatch):
    monkeypatch.setattr(contracts.config, "load_env_file", lambda: [])
    monkeypatch.delenv("BEDROCK_MODEL_ID", raising=False)
    with pytest.raises(contracts.ConfigError):
        contracts.prepare_local_run()


# --- build_recipe: full pipeline with hear, prepare and S3 faked -------------------------

import sys
import types

from botocore.exceptions import ClientError

from agent import hear_fish  # imported now, with the real agent.hear, before any stand-in
from agent.schema import AudioRef

AUDIO = AudioRef(bucket="b", key="audio/u1/abc123.m4a")


class FakeHearError(Exception):
    def __init__(self, detail):
        super().__init__(detail)
        self.detail = detail


@pytest.fixture
def hear_module(monkeypatch):
    """The hear module build_recipe resolves HearError from: a stand-in until agent/hear.py lands,
    then still a stand-in so these tests never reach Transcribe."""
    fake = types.ModuleType("agent.hear")
    fake.HearError = FakeHearError
    fake.transcribe = lambda audio, recipe_id: pytest.fail("real hear called")
    monkeypatch.setitem(sys.modules, "agent.hear", fake)
    return fake


class FakeS3:
    def __init__(self, fail_keys=()):
        self.puts = {}
        self.fail_keys = fail_keys

    def put_object(self, Bucket, Key, Body, ContentType):
        if Key in self.fail_keys:
            raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "PutObject")
        self.puts[(Bucket, Key)] = (json.loads(Body), ContentType)


def run(s3, *, hear_fn=None, prepare_fn=None, call_model=None, audio=AUDIO, recipe_id="abc123"):
    return contracts.build_recipe(
        audio, recipe_id,
        hear_fn=hear_fn or (lambda a, r: {"raw": True}),
        prepare_fn=prepare_fn or (lambda raw: load_segments()),
        call_model=call_model or (lambda s, u: fixture_draft()),
        s3_client=s3,
    )


def recipe_keys(s3):
    return [k for (_, k) in s3.puts if k.startswith("recipes/")]


def test_build_recipe_success_writes_recipe_and_counts_questions(hear_module):
    s3 = FakeS3()
    result = run(s3)
    expected = json.loads((FIX / "recipe_file.json").read_text())
    assert result.ok and result.failure_reason is None
    assert result.recipe_key == "recipes/u1/abc123.json"
    assert result.question_count == len(expected["questions"])
    body, ctype = s3.puts[("b", "recipes/u1/abc123.json")]
    assert body == expected and ctype == "application/json"
    segs, _ = s3.puts[("b", "transcripts/u1/abc123/segments.json")]
    assert segs == [s.model_dump() for s in load_segments()]


def test_build_recipe_hear_error_is_transcription_failed(hear_module):
    def hear_fn(a, r):
        raise FakeHearError("job FAILED: unsupported media")
    s3 = FakeS3()
    result = run(s3, hear_fn=hear_fn)
    assert not result.ok and result.failure_reason == "transcription_failed"
    assert result.failure_detail == "job FAILED: unsupported media"
    assert result.recipe_key is None and s3.puts == {}


def test_build_recipe_prepare_value_error_is_transcription_failed(hear_module):
    def prepare_fn(raw):
        raise ValueError("no items")
    s3 = FakeS3()
    result = run(s3, prepare_fn=prepare_fn)
    assert not result.ok and result.failure_reason == "transcription_failed"
    assert s3.puts == {}


@pytest.mark.parametrize("case", ["no_speech", "not_a_recipe", "model_output_invalid"])
def test_build_recipe_pipeline_failures_return_ok_false_without_recipe(hear_module, case):
    bad = fixture_draft()
    bad["questions"] = []
    segments = {"no_speech": [words_segment(1, "main", 5)]}.get(case, load_segments())
    model = {"not_a_recipe": lambda s, u: {"is_recipe": False}}.get(case, lambda s, u: bad)
    s3 = FakeS3()
    result = run(s3, prepare_fn=lambda raw: segments, call_model=model)
    assert not result.ok and result.failure_reason == case and result.failure_detail
    assert result.recipe_key is None and recipe_keys(s3) == []


@pytest.mark.parametrize("key,recipe_id", [
    ("recipes/u1/abc123.m4a", "abc123"),   # wrong prefix
    ("audio/abc123.m4a", "abc123"),        # no user id
    ("audio/u1/x/abc123.m4a", "abc123"),   # too deep
    ("audio//abc123.m4a", "abc123"),       # empty user id
    ("audio/u1/abc123", "abc123"),         # no extension
    ("audio/u1/.m4a", ""),                 # empty recipe id
    ("audio/u1/abc123.m4a", "other"),      # recipe id mismatch
])
def test_build_recipe_bad_key_raises_before_hear(hear_module, key, recipe_id):
    calls = []
    with pytest.raises(ValueError):
        run(FakeS3(), audio=AudioRef(bucket="b", key=key), recipe_id=recipe_id,
            hear_fn=lambda a, r: calls.append(1))
    assert calls == []


def test_parse_audio_key_splits_on_last_dot():
    assert contracts.parse_audio_key("audio/u1/r.1.m4a") == ("u1", "r.1")


def test_build_recipe_debug_segments_write_failure_does_not_fail(hear_module):
    s3 = FakeS3(fail_keys={"transcripts/u1/abc123/segments.json"})
    result = run(s3)
    assert result.ok and recipe_keys(s3) == ["recipes/u1/abc123.json"]


def test_build_recipe_unexpected_hear_error_propagates(hear_module):
    def hear_fn(a, r):
        raise RuntimeError("bug")
    with pytest.raises(RuntimeError):
        run(FakeS3(), hear_fn=hear_fn)


def test_build_recipe_logs_steps_without_transcript(hear_module, caplog):
    caplog.set_level(logging.INFO, logger="agent")
    run(FakeS3())
    lines = info_lines(caplog)
    steps = [l.split()[1] for l in lines]
    assert steps == ["step=hear", "step=prepare", "step=extract", "step=check", "step=write"]
    assert all(l.startswith("recipe=abc123 ") for l in lines)
    for seg in load_segments():
        assert all(seg.text not in l for l in lines)


# ---------- transcribe_for_eval (hear + prepare only, for evals/hearing) ----------

def test_transcribe_for_eval_returns_raw_and_real_prepare_segments():
    raw = json.loads((FIX / "transcribe_result.json").read_text())
    calls = []

    def hear_fn(audio, recipe_id):
        calls.append((audio.key, recipe_id))
        return raw

    got_raw, segments = contracts.transcribe_for_eval(
        contracts.AudioRef(bucket="b", key="audio/eval/multi-C01-v1.wav"), "multi-C01-v1", hear_fn=hear_fn)
    assert got_raw is raw and calls == [("audio/eval/multi-C01-v1.wav", "multi-C01-v1")]
    assert segments and all(isinstance(s, Segment) for s in segments)


@pytest.mark.parametrize("key,recipe_id", [("audio/eval.wav", "eval"), ("audio/eval/multi-C01-v1.wav", "other")])
def test_transcribe_for_eval_bad_key_raises_before_hear(key, recipe_id):
    with pytest.raises(ValueError):
        contracts.transcribe_for_eval(contracts.AudioRef(bucket="b", key=key), recipe_id,
                                      hear_fn=lambda a, r: pytest.fail("hear called"))


def test_transcribe_for_eval_errors_propagate_unmapped():
    audio = contracts.AudioRef(bucket="b", key="audio/eval/r1.wav")

    def hear_fn(a, r):
        raise FakeHearError("job FAILED")
    with pytest.raises(FakeHearError):
        contracts.transcribe_for_eval(audio, "r1", hear_fn=hear_fn, prepare_fn=lambda raw: [])

    def prepare_fn(raw):
        raise ValueError("no items")
    with pytest.raises(ValueError, match="no items"):
        contracts.transcribe_for_eval(audio, "r1", hear_fn=lambda a, r: {}, prepare_fn=prepare_fn)


# --- hear provider dispatch (HEAR_PROVIDER: fish_audio default | transcribe) ---

class FishS3:
    """put_object recorder that also serves get_object for the audio key."""

    def __init__(self, audio=b"RIFFwav", error=None):
        self.puts, self.gets, self.audio, self.error = {}, [], audio, error

    def put_object(self, Bucket, Key, Body, ContentType):
        self.puts[Key] = Body

    def get_object(self, Bucket, Key):
        self.gets.append((Bucket, Key))
        if self.error:
            raise self.error
        return {"Body": types.SimpleNamespace(read=lambda: self.audio)}


@pytest.fixture
def fish_env(monkeypatch):
    for name in ("HEAR_PROVIDER", "FISH_ASR_LANGUAGE", "FISH_ASR_MODEL", "FISH_TIMEOUT_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "fish-key")
    calls = []

    def fake_transcribe_bytes(audio, **kw):
        calls.append((audio, kw))
        return {"raw": True}

    monkeypatch.setattr(hear_fish, "transcribe_bytes", fake_transcribe_bytes)
    return calls


def test_default_hear_is_fish_reading_audio_bytes_from_s3(hear_module, fish_env):
    s3 = FishS3(audio=b"AUDIO")
    result = contracts.build_recipe(AUDIO, "abc123", prepare_fn=lambda raw: [], s3_client=s3,
                                    call_model=lambda *a: pytest.fail("no model call for no_speech"))
    assert result.failure_reason == "no_speech"
    assert s3.gets == [(AUDIO.bucket, AUDIO.key)]
    (audio, kw), = fish_env
    assert audio == b"AUDIO"
    assert kw["api_key"] == "fish-key" and kw["filename"] == AUDIO.key.rsplit("/", 1)[-1]
    assert kw["model"] == "transcribe-2-pro" and kw["language"] is None and kw["timeout"] == 900.0


def test_fish_settings_passed_through(hear_module, fish_env, monkeypatch):
    monkeypatch.setenv("FISH_ASR_LANGUAGE", "hi")
    monkeypatch.setenv("FISH_ASR_MODEL", "transcribe-1-pro")
    monkeypatch.setenv("FISH_TIMEOUT_SECONDS", "60")
    contracts.build_recipe(AUDIO, "abc123", prepare_fn=lambda raw: [], s3_client=FishS3(),
                           call_model=lambda *a: None)
    (_audio, kw), = fish_env
    assert (kw["language"], kw["model"], kw["timeout"]) == ("hi", "transcribe-1-pro", 60.0)


def test_fish_missing_key_is_config_error_before_any_read(hear_module, fish_env, monkeypatch):
    monkeypatch.delenv("FISH_AUDIO_API_KEY")
    s3 = FishS3()
    with pytest.raises(contracts.ConfigError, match="FISH_AUDIO_API_KEY"):
        contracts.build_recipe(AUDIO, "abc123", s3_client=s3)
    assert s3.gets == [] and fish_env == []


def test_fish_audio_unreadable_in_s3_is_transcription_failed(hear_module, fish_env):
    err = ClientError({"Error": {"Code": "NoSuchKey", "Message": "x"}}, "GetObject")
    s3 = FishS3(error=err)
    result = contracts.build_recipe(AUDIO, "abc123", s3_client=s3)
    assert result.ok is False and result.failure_reason == "transcription_failed"
    assert "NoSuchKey" in result.failure_detail
    assert fish_env == [] and s3.puts == {}


def test_hear_provider_transcribe_uses_hear_transcribe(hear_module, fish_env, monkeypatch):
    monkeypatch.setenv("HEAR_PROVIDER", "transcribe")
    monkeypatch.delenv("FISH_AUDIO_API_KEY")  # not needed for Transcribe
    seen = []
    hear_module.transcribe = lambda audio, rid: seen.append(rid) or {"t": 1}
    s3 = FishS3()
    contracts.build_recipe(AUDIO, "abc123", prepare_fn=lambda raw: [], s3_client=s3,
                           call_model=lambda *a: None)
    assert seen == ["abc123"] and s3.gets == [] and fish_env == []


def test_transcribe_file_for_eval_reads_local_file(tmp_path, fish_env):
    wav = tmp_path / "C01.wav"
    wav.write_bytes(b"WAVDATA")
    raw, segs = contracts.transcribe_file_for_eval(wav, "fish_audio-C01-v1", prepare_fn=lambda raw: ["s"])
    assert raw == {"raw": True} and segs == ["s"]
    (audio, kw), = fish_env
    assert audio == b"WAVDATA" and kw["filename"] == "C01.wav"


def test_transcribe_file_for_eval_injected_hear_and_errors(tmp_path, fish_env, monkeypatch):
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"x")
    got = contracts.transcribe_file_for_eval(wav, "r", hear_bytes_fn=lambda d, n: {"n": n},
                                             prepare_fn=lambda raw: [])
    assert got == ({"n": "a.wav"}, [])
    with pytest.raises(ValueError):
        contracts.transcribe_file_for_eval(wav, "  ")
    with pytest.raises(OSError):
        contracts.transcribe_file_for_eval(tmp_path / "missing.wav", "r")
    monkeypatch.delenv("FISH_AUDIO_API_KEY")
    with pytest.raises(contracts.ConfigError):
        contracts.transcribe_file_for_eval(wav, "r")
    assert fish_env == []
