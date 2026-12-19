"""evals/hearing/run.py: guards, offline/fake/real flows for both providers. No network: AWS setup,
S3, Transcribe and the Fish wrapper are faked, and evals.hearing.score is replaced by a stand-in module."""

import hashlib
import json
import os
import sys
import types
from pathlib import Path

import pytest

from evals.hearing import run

AUDIO = Path(__file__).resolve().parents[2] / "evals" / "dataset" / "release" / "v1" / "audio"


@pytest.fixture
def scorer(monkeypatch):
    fake = types.ModuleType("evals.hearing.score")
    fake.score_clip = lambda ref, hyp: {"clip": ref["id"], "failed": hyp is None}
    fake.aggregate = lambda scores: {"clips": len(scores)}
    fake.format_table = lambda agg, per_clip: f"TABLE {agg['clips']} " + ",".join(
        s["clip"] + ("!" if s["failed"] else "") for s in per_clip)
    monkeypatch.setitem(sys.modules, "evals.hearing.score", fake)
    return fake


class NotFound(Exception):
    response = {"Error": {"Code": "404"}}


class FakeS3:
    def __init__(self, objects=None):
        self.objects = objects or {}
        self.puts = []

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise NotFound()
        return self.objects[Key]

    def put_object(self, Bucket, Key, Body, ContentType):
        self.puts.append(Key)


def summary(tmp_path):
    [p] = tmp_path.glob("*.json")
    return json.loads(p.read_text())


# ---------- guards ----------

T = ["--provider", "transcribe"]


@pytest.mark.parametrize("argv", [T, T + ["--mode", "hi-IN"], T + ["--mode", "multi", "--split", "test"],
                                  T + ["--mode", "multi", "--offline", "--fake"], ["--offline", "--fake"],
                                  ["--provider", "whisper"], ["--split", "test"]])
def test_bad_mode_split_or_flags_exit_2(argv):
    with pytest.raises(SystemExit) as e:
        run.main(argv)
    assert e.value.code == 2


@pytest.mark.parametrize("argv, msg", [
    (T, "--mode identify|multi is required with --provider transcribe"),
    (["--mode", "multi"], "--mode is only for --provider transcribe"),          # default provider is fish
    (["--provider", "fish_audio", "--mode", "identify", "--fake"], "--mode is only for --provider transcribe"),
    (["--bucket", "b"], "--bucket is only for --provider transcribe"),
])
def test_provider_mode_rules(argv, msg, capsys):
    with pytest.raises(SystemExit) as e:
        run.main(argv)
    assert e.value.code == 2 and msg in capsys.readouterr().err


def test_run_label():
    assert run.run_label("fish_audio", None) == "fish_audio"
    assert run.run_label("transcribe", "multi") == "multi"


def test_split_guards():
    assert [r["id"] for r in run.select_cases("holdout", None)] == ["C06", "C07", "C09", "C12"]
    assert len(run.select_cases("dev", None)) == 8 and len(run.select_cases("all", None)) == 12
    with pytest.raises(SystemExit, match="holdout cases"):
        run.select_cases("dev", ["C01", "C06"])
    with pytest.raises(SystemExit, match="unknown cases"):
        run.select_cases("all", ["C13"])


def test_offline_with_no_saved_runs_gives_a_clear_message(tmp_path, scorer):
    with pytest.raises(SystemExit, match="no saved hypotheses.*run without --offline"):
        run.main(T + ["--mode", "multi", "--offline"], runs_dir=tmp_path)


def test_offline_missing_clip_is_recorded_and_the_rest_scored(tmp_path, scorer):
    run.save_json(tmp_path / "identify" / "C01.json", {"raw": {}, "segments": [{"id": 1}]})
    run.main(T + ["--mode", "identify", "--offline", "--cases", "C01,C03"], runs_dir=tmp_path)
    s = summary(tmp_path)
    assert s["source"] == "offline" and s["table"] == "TABLE 2 C01,C03!"
    assert [f["clip"] for f in s["failures"]] == ["C03"]


def test_fake_and_offline_need_the_scorer(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "load_scorer", lambda: None)
    with pytest.raises(SystemExit, match="score.py is missing"):
        run.main(T + ["--mode", "multi", "--fake"], runs_dir=tmp_path)


@pytest.mark.parametrize("argv, label", [(T + ["--mode", "multi"], "multi"), ([], "fish_audio")])
def test_fake_run_scores_every_clip(tmp_path, scorer, argv, label):
    run.main(argv + ["--fake", "--split", "all"], runs_dir=tmp_path)
    s = summary(tmp_path)
    assert s["aggregate"] == {"clips": 12} and s["failures"] == [] and s["source"] == "fake"
    assert s["label"] == label and next(tmp_path.glob("*.json")).name.endswith(f"-{label}-fake.json")


# ---------- real run (faked AWS) ----------

@pytest.mark.parametrize("mode", ["identify", "multi"])
def test_real_run_sets_mode_records_failure_and_goes_on(tmp_path, scorer, monkeypatch, mode):
    monkeypatch.setenv(run.LANGUAGE_ENV, "hi-IN")
    s3 = FakeS3()
    monkeypatch.setattr(run, "_aws_setup", lambda bucket: ("evalb", s3))
    calls = []

    def transcribe(audio, recipe_id):
        calls.append((audio.key, recipe_id, os.environ[run.LANGUAGE_ENV]))
        if "C02" in recipe_id:
            raise RuntimeError("Transcribe job failed")
        return {"results": {"items": []}}, [{"id": 1, "speaker": "main", "start": 0, "end": 1, "text": "x"}]

    monkeypatch.setattr(run, "_transcribe_fn", lambda: transcribe)
    run.main(T + ["--mode", mode, "--cases", "C01,C02,C03"], runs_dir=tmp_path)

    assert calls == [(f"audio/eval/{mode}-{c}-v1.wav", f"{mode}-{c}-v1", mode) for c in ("C01", "C02", "C03")]
    assert os.environ[run.LANGUAGE_ENV] == "hi-IN"  # restored
    assert s3.puts == [f"audio/eval/{mode}-{c}-v1.wav" for c in ("C01", "C02", "C03")]
    hyp = json.loads((tmp_path / mode / "C01.json").read_text())
    assert hyp["meta"]["recipe_id"] == f"{mode}-C01-v1" and hyp["segments"][0]["text"] == "x"
    assert not (tmp_path / mode / "C02.json").exists()
    [s] = [json.loads(p.read_text()) for p in tmp_path.glob("*.json")]
    assert s["failures"] == [{"clip": "C02", "error": "RuntimeError: Transcribe job failed"}]
    assert s["table"] == "TABLE 3 C01,C02!,C03"  # failure scored at the floor
    assert s["source"] == "aws" and s["provider"] == "transcribe" and s["label"] == mode
    assert not (tmp_path / "fish_audio").exists()


def test_real_run_without_bucket_exits_with_setup_message(tmp_path, scorer, monkeypatch):
    monkeypatch.delenv("EVAL_BUCKET", raising=False)
    monkeypatch.setattr(run, "load_env_file", lambda path=run.ENV_FILE: [])
    monkeypatch.setattr(run, "_transcribe_fn", lambda: pytest.fail("transcribe reached"))
    with pytest.raises(SystemExit, match="setup: no bucket"):
        run.main(T + ["--mode", "multi"], runs_dir=tmp_path)


def test_upload_skipped_when_same_size_and_md5():
    wav = AUDIO / "C01.wav"
    md5 = hashlib.md5(wav.read_bytes()).hexdigest()
    same = FakeS3({"k": {"ContentLength": wav.stat().st_size, "ETag": f'"{md5}"'}})
    assert run.ensure_uploaded(same, "b", "k", wav) is False and same.puts == []
    changed = FakeS3({"k": {"ContentLength": 1, "ETag": f'"{md5}"'}})
    assert run.ensure_uploaded(changed, "b", "k", wav) is True and changed.puts == ["k"]


def test_cost_line_and_price(monkeypatch):
    refs = [{"duration_s": 60.0}, {"duration_s": 30.0}]
    monkeypatch.delenv(run.PRICE_ENV, raising=False)
    assert run.price_per_minute(None) is None and "1.50 min" in run.cost_line(refs, None)
    assert "$0.15" in run.cost_line(refs, run.price_per_minute("0.1"))
    with pytest.raises(SystemExit):
        run.price_per_minute("-1")


# ---------- Fish Audio (faked wrapper, no network) ----------

def _no_env_file(monkeypatch):
    monkeypatch.setattr(run, "load_env_file", lambda path=run.ENV_FILE: [])


def test_fish_run_writes_hypotheses_records_failure_and_scores(tmp_path, scorer, monkeypatch):
    _no_env_file(monkeypatch)
    monkeypatch.setenv(run.FISH_KEY_ENV, "test-key")
    monkeypatch.setattr(run, "_aws_setup", lambda bucket: pytest.fail("AWS setup reached"))
    monkeypatch.setattr(run, "_transcribe_fn", lambda: pytest.fail("Transcribe reached"))
    calls = []

    def transcribe(path, recipe_id):
        calls.append((path, recipe_id))
        if "C02" in recipe_id:
            raise RuntimeError("Fish ASR HTTP 402")
        return ({"status": "COMPLETED", "source": "fish_audio", "model": "transcribe-2-pro", "results": {"items": []}},
                [{"id": 1, "speaker": "main", "start": 0, "end": 1, "text": "x"}])

    monkeypatch.setattr(run, "_fish_transcribe_fn", lambda: transcribe)
    run.main(["--cases", "C01,C02,C03"], runs_dir=tmp_path)

    assert calls == [(run.AUDIO / f"{c}.wav", f"fish_audio-{c}-v1") for c in ("C01", "C02", "C03")]
    hyp = json.loads((tmp_path / "fish_audio" / "C01.json").read_text())
    assert hyp["segments"][0]["text"] == "x"
    assert {k: hyp["meta"][k] for k in ("provider", "model", "recipe_id", "dataset_version")} == {
        "provider": "fish_audio", "model": "transcribe-2-pro", "recipe_id": "fish_audio-C01-v1", "dataset_version": "v1"}
    assert isinstance(hyp["meta"]["job_seconds"], float)
    assert not (tmp_path / "fish_audio" / "C02.json").exists()
    [p] = tmp_path.glob("*.json")
    assert p.name.endswith("-fish_audio.json")
    s = json.loads(p.read_text())
    assert s["failures"] == [{"clip": "C02", "error": "RuntimeError: Fish ASR HTTP 402"}]
    assert s["table"] == "TABLE 3 C01,C02!,C03" and s["source"] == "api" and s["provider"] == "fish_audio"


def test_fish_missing_wav_is_a_recorded_failure_before_any_call(tmp_path):
    with pytest.raises(FileNotFoundError):
        run.transcribe_clip_fish({"id": "C01", "dataset_version": "v1"}, lambda *a, **k: pytest.fail("called"),
                                 audio_dir=tmp_path)


@pytest.mark.parametrize("value", [None, "", "   "])
def test_fish_without_key_exits_with_setup_message_before_any_call(tmp_path, scorer, monkeypatch, value):
    if value is None:
        monkeypatch.setenv(run.FISH_KEY_ENV, "x")
        monkeypatch.delenv(run.FISH_KEY_ENV)
    else:
        monkeypatch.setenv(run.FISH_KEY_ENV, value)
    monkeypatch.setattr(run, "ENV_FILE", tmp_path / "missing.env")  # the real .env must not supply a key
    monkeypatch.setattr(run, "_fish_transcribe_fn", lambda: pytest.fail("Fish reached"))
    with pytest.raises(SystemExit, match="setup: no FISH_AUDIO_API_KEY"):
        run.main([], runs_dir=tmp_path / "runs")
    assert not (tmp_path / "runs").exists()


def test_fish_key_from_env_file_is_used(tmp_path, scorer, monkeypatch):
    monkeypatch.setenv(run.FISH_KEY_ENV, "x")  # recorded, so the key loaded below is removed afterwards
    monkeypatch.delenv(run.FISH_KEY_ENV)
    env = tmp_path / ".env"
    env.write_text("FISH_AUDIO_API_KEY=from-file\n")
    monkeypatch.setattr(run, "ENV_FILE", env)
    seen = []
    monkeypatch.setattr(run, "_fish_transcribe_fn",
                        lambda: lambda path, recipe_id: seen.append(os.environ[run.FISH_KEY_ENV]) or ({}, []))
    run.main(["--cases", "C01"], runs_dir=tmp_path / "runs")
    assert seen == ["from-file"]


def test_fish_offline_reads_the_fish_folder(tmp_path, scorer):
    run.save_json(tmp_path / "fish_audio" / "C01.json", {"raw": {}, "segments": []})
    run.save_json(tmp_path / "multi" / "C03.json", {"raw": {}, "segments": []})  # other provider: ignored
    run.main(["--offline", "--cases", "C01,C03"], runs_dir=tmp_path)
    [p] = tmp_path.glob("*.json")
    s = json.loads(p.read_text())
    assert p.name.endswith("-fish_audio-offline.json") and s["table"] == "TABLE 2 C01,C03!"
    with pytest.raises(SystemExit, match="no saved hypotheses.*fish_audio"):
        run.main(["--offline", "--cases", "C03"], runs_dir=tmp_path / "empty")


def test_fish_cost_line_points_to_pricing_and_uses_fish_env(monkeypatch):
    refs = [{"duration_s": 60.0}, {"duration_s": 30.0}]
    monkeypatch.delenv(run.FISH_PRICE_ENV, raising=False)
    line = run.cost_line(refs, None, "fish_audio")
    assert "1.50 min" in line and run.FISH_PRICING_URL in line and "$" not in line  # no built-in price
    monkeypatch.setenv(run.FISH_PRICE_ENV, "0.001")
    monkeypatch.setenv(run.PRICE_ENV, "9")
    assert run.price_per_minute(None, run.FISH_PRICE_ENV) == 0.001
    assert "$0.0015" in run.cost_line(refs, 0.001, "fish_audio")


def test_no_confidence_note():
    assert run.no_confidence_note(None) is None and run.no_confidence_note({"clips": 1}) is None
    assert run.no_confidence_note({"flags": {"tp": 0, "fp": 0, "fn": 0, "tn": 3, "no_confidence": 2}}) is None
    assert "n/a" in run.no_confidence_note({"flags": {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "no_confidence": 5}})
