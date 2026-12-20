"""evals/run.py: case selection, the pipeline wrapper and the CLI. Never calls the real
pipeline: --fake, a monkeypatched run_pipeline, or a fake agent.contracts module."""

import json
import shutil
import sys
import types
from pathlib import Path

import pytest

from agent.schema import PipelineFailure, RecipeFile
from evals import run
from evals.fake import fake_recipe
from evals.score import load_case

CASES = Path(__file__).resolve().parents[2] / "evals" / "cases"
HOLDOUT = ["C06", "C07", "C09", "C12"]


def names(dirs):
    return [d.name for d in dirs]


# ---------- select_cases ----------

def test_default_split_dev_excludes_holdout():
    got = names(run.select_cases("dev", None))
    assert len(got) == 8 and not set(got) & set(HOLDOUT)


def test_holdout_and_all_splits():
    assert names(run.select_cases("holdout", None)) == HOLDOUT
    assert len(run.select_cases("all", None)) == 12


def test_unknown_split_refused():
    # regression: an unknown split selected nothing and main crashed on scores[0]
    with pytest.raises(SystemExit, match="unknown split"):
        run.select_cases("test", None)


def test_unknown_case_id_refused():
    with pytest.raises(SystemExit, match="C99"):
        run.select_cases("dev", ["C01", "C99"])


def test_ids_pick_only_those_once():
    assert names(run.select_cases("dev", ["C03", "C01", "C03"])) == ["C01", "C03"]


def test_holdout_id_refused_on_dev_split():
    # regression: --cases C06 ran a holdout case under the default dev split
    with pytest.raises(SystemExit, match="holdout"):
        run.select_cases("dev", ["C01", "C06"])


def test_holdout_id_allowed_on_holdout_or_all():
    assert names(run.select_cases("holdout", ["C06"])) == ["C06"]
    assert names(run.select_cases("all", ["C01", "C06"])) == ["C01", "C06"]


def test_no_cases_folder_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "CASES", tmp_path / "missing")
    with pytest.raises(SystemExit, match="build_cases"):
        run.select_cases("dev", None)


def test_empty_split_refused_and_stray_folder_ignored(tmp_path, monkeypatch):
    # regression: a split with no cases reached main and crashed with IndexError
    shutil.copytree(CASES / "C01", tmp_path / "C01")
    (tmp_path / "__pycache__").mkdir()
    monkeypatch.setattr(run, "CASES", tmp_path)
    assert names(run.select_cases("all", None)) == ["C01"]
    with pytest.raises(SystemExit, match="no cases in split"):
        run.main(["--split", "holdout", "--fake", "--out", str(tmp_path / "r.json")])
    assert not (tmp_path / "r.json").exists()


# ---------- run_pipeline (fake agent.contracts) ----------

def fake_contracts(monkeypatch, behaviour):
    mod = types.ModuleType("agent.contracts")
    mod.build_recipe_from_segments = behaviour
    monkeypatch.setitem(sys.modules, "agent.contracts", mod)


def fake_setup(monkeypatch, prepare):
    mod = types.ModuleType("agent.contracts")
    mod.ConfigError = type("ConfigError", (RuntimeError,), {})
    mod.prepare_local_run = prepare(mod) if prepare.__code__.co_argcount else prepare
    monkeypatch.setitem(sys.modules, "agent.contracts", mod)
    return mod


def test_missing_model_stops_before_any_case(tmp_path, monkeypatch):
    def no_model(mod):
        def prepare():
            raise mod.ConfigError("BEDROCK_MODEL_ID is not set")
        return prepare
    calls = []
    monkeypatch.setattr(run, "run_pipeline", lambda case: calls.append(case["id"]))
    fake_setup(monkeypatch, no_model)
    with pytest.raises(SystemExit) as e:
        run.main(["--cases", "C01", "--out", str(tmp_path / "run.json")])
    assert "setup: BEDROCK_MODEL_ID is not set" in str(e.value)
    assert calls == [] and not (tmp_path / "run.json").exists()


def test_run_pipeline_returns_recipe(monkeypatch):
    case = load_case(CASES / "C01")
    seen = {}

    def ok(segments, recipe_id):
        seen["n"], seen["id"] = len(segments), recipe_id
        return RecipeFile.model_validate(fake_recipe(case))

    fake_contracts(monkeypatch, ok)
    recipe, failure, detail = run.run_pipeline(case)
    assert failure is None and detail is None
    assert recipe == fake_recipe(case)
    assert seen == {"n": len(case["segments"]), "id": "C01"}


def test_run_pipeline_expected_failure(monkeypatch):
    def fail(segments, recipe_id):
        raise PipelineFailure("model_output_invalid", "s1 cites segment 2 from a non-main speaker")

    fake_contracts(monkeypatch, fail)
    assert run.run_pipeline(load_case(CASES / "C01")) == (
        None, "model_output_invalid", "s1 cites segment 2 from a non-main speaker")


def test_run_pipeline_crash_is_recorded(monkeypatch):
    def crash(segments, recipe_id):
        raise RuntimeError("boom")

    fake_contracts(monkeypatch, crash)
    assert run.run_pipeline(load_case(CASES / "C01")) == (None, "crash", "RuntimeError: boom")


def test_run_pipeline_does_not_swallow_interrupt(monkeypatch):
    def stop(segments, recipe_id):
        raise KeyboardInterrupt

    fake_contracts(monkeypatch, stop)
    with pytest.raises(KeyboardInterrupt):
        run.run_pipeline(load_case(CASES / "C01"))


# ---------- main ----------

def test_fake_run_all_is_perfect_and_creates_out_folder(tmp_path):
    out = tmp_path / "deep" / "dir" / "run.json"
    assert run.main(["--fake", "--split", "all", "--out", str(out)]) == 0
    saved = json.loads(out.read_text(encoding="utf-8"))
    agg = saved["aggregate"]
    assert saved["mode"] == "fake" and saved["split"] == "all" and saved["dataset_version"] == "v1"
    assert len(saved["cases"]) == 12 and agg["failures"] == 0
    assert agg["labels_caught"] == agg["labels_total"]
    assert agg["false_alarms"] == 0 and agg["needs_judge"] == 0


def test_failures_are_scored_and_run_goes_on(tmp_path, monkeypatch):
    def pipeline(case):
        if case["id"] == "C01":
            return None, "not_a_recipe", "no cooking instructions"
        return None, "crash", "RuntimeError: boom"

    monkeypatch.setattr(run, "run_pipeline", pipeline)
    fake_setup(monkeypatch, lambda: "fake-model")
    out = tmp_path / "run.json"
    assert run.main(["--cases", " C01, C03,", "--out", str(out)]) == 0
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["mode"] == "pipeline" and saved["split"] == "custom" and saved["cases"] == ["C01", "C03"]
    assert [r["failure"] for r in saved["results"]] == ["not_a_recipe", "crash"]
    assert saved["aggregate"]["failures"] == 2
    assert "FAILED not_a_recipe" in saved["table"]


def test_bad_split_flag_exits_2():
    with pytest.raises(SystemExit) as e:
        run.main(["--split", "test"])
    assert e.value.code == 2


def test_pct_zero_denominator():
    assert run._pct(0, 0) == "0/0"
    assert run._pct(3, 4) == "3/4 (75%)"


# --- --workers (parallel cases) ---

def test_run_parallel_keeps_order_and_uses_threads():
    import threading
    import time as _t

    from evals.run import run_parallel
    seen = set()

    def fn(x):
        seen.add(threading.get_ident())
        _t.sleep(0.02 * (5 - x))  # later items finish first
        return x * 10
    assert run_parallel(fn, [1, 2, 3, 4], 4) == [10, 20, 30, 40]
    assert len(seen) > 1
    assert run_parallel(fn, [1, 2], 1) == [10, 20]


def test_run_parallel_propagates_errors():
    from evals.run import run_parallel

    def fn(x):
        raise RuntimeError("boom")
    with pytest.raises(RuntimeError):
        run_parallel(fn, [1, 2], 2)


@pytest.mark.parametrize("bad", ["0", "-1", "x"])
def test_workers_must_be_positive(bad):
    from evals import run as run_mod
    with pytest.raises(SystemExit) as e:
        run_mod.main(["--fake", "--workers", bad])
    assert e.value.code == 2
