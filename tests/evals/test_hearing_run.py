"""evals/hearing/run.py: guards, offline/fake/real flows. No AWS: setup, S3 and transcribe are faked,
and evals.hearing.score is replaced by a stand-in module."""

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

@pytest.mark.parametrize("argv", [[], ["--mode", "hi-IN"], ["--mode", "multi", "--split", "test"],
                                  ["--mode", "multi", "--offline", "--fake"]])
def test_bad_mode_split_or_flags_exit_2(argv):
    with pytest.raises(SystemExit) as e:
        run.main(argv)
    assert e.value.code == 2


def test_split_guards():
    assert [r["id"] for r in run.select_cases("holdout", None)] == ["C06", "C07", "C09", "C12"]
    assert len(run.select_cases("dev", None)) == 8 and len(run.select_cases("all", None)) == 12
    with pytest.raises(SystemExit, match="holdout cases"):
        run.select_cases("dev", ["C01", "C06"])
    with pytest.raises(SystemExit, match="unknown cases"):
        run.select_cases("all", ["C13"])


def test_offline_with_no_saved_runs_gives_a_clear_message(tmp_path, scorer):
    with pytest.raises(SystemExit, match="no saved hypotheses.*run without --offline"):
        run.main(["--mode", "multi", "--offline"], runs_dir=tmp_path)


def test_offline_missing_clip_is_recorded_and_the_rest_scored(tmp_path, scorer):
    run.save_json(tmp_path / "identify" / "C01.json", {"raw": {}, "segments": [{"id": 1}]})
    run.main(["--mode", "identify", "--offline", "--cases", "C01,C03"], runs_dir=tmp_path)
    s = summary(tmp_path)
    assert s["source"] == "offline" and s["table"] == "TABLE 2 C01,C03!"
    assert [f["clip"] for f in s["failures"]] == ["C03"]


def test_fake_and_offline_need_the_scorer(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "load_scorer", lambda: None)
    with pytest.raises(SystemExit, match="score.py is missing"):
        run.main(["--mode", "multi", "--fake"], runs_dir=tmp_path)


def test_fake_run_scores_every_clip(tmp_path, scorer):
    run.main(["--mode", "multi", "--fake", "--split", "all"], runs_dir=tmp_path)
    s = summary(tmp_path)
    assert s["aggregate"] == {"clips": 12} and s["failures"] == [] and s["source"] == "fake"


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
    run.main(["--mode", mode, "--cases", "C01,C02,C03"], runs_dir=tmp_path)

    assert calls == [(f"audio/eval/{mode}-{c}-v1.wav", f"{mode}-{c}-v1", mode) for c in ("C01", "C02", "C03")]
    assert os.environ[run.LANGUAGE_ENV] == "hi-IN"  # restored
    assert s3.puts == [f"audio/eval/{mode}-{c}-v1.wav" for c in ("C01", "C02", "C03")]
    hyp = json.loads((tmp_path / mode / "C01.json").read_text())
    assert hyp["meta"]["recipe_id"] == f"{mode}-C01-v1" and hyp["segments"][0]["text"] == "x"
    assert not (tmp_path / mode / "C02.json").exists()
    [s] = [json.loads(p.read_text()) for p in tmp_path.glob("*.json")]
    assert s["failures"] == [{"clip": "C02", "error": "RuntimeError: Transcribe job failed"}]
    assert s["table"] == "TABLE 3 C01,C02!,C03"  # failure scored at the floor


def test_real_run_without_bucket_exits_with_setup_message(tmp_path, scorer, monkeypatch):
    monkeypatch.delenv("EVAL_BUCKET", raising=False)
    monkeypatch.setattr(run, "load_env_file", lambda path=run.ENV_FILE: [])
    monkeypatch.setattr(run, "_transcribe_fn", lambda: pytest.fail("transcribe reached"))
    with pytest.raises(SystemExit, match="setup: no bucket"):
        run.main(["--mode", "multi"], runs_dir=tmp_path)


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
