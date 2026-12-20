"""infra/local/build_zip.py: what goes into the worker ZIP (no pip, no Docker)."""
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/local"))
import build_zip  # noqa: E402

sys.path.pop(0)


@pytest.fixture
def fake_deps(monkeypatch, tmp_path):
    monkeypatch.setattr(build_zip, "BUILD", tmp_path)

    def install(target, requirements):
        (target / "somelib").mkdir(parents=True)
        (target / "bin").mkdir()
        (target / "bin/tool.exe").write_bytes(b"windows")
        (target / "somelib/__init__.py").write_text("")
        (target / "somelib/__pycache__").mkdir()
        (target / "somelib/__pycache__/x.pyc").write_text("")
    calls = []
    monkeypatch.setattr(build_zip, "install_deps", lambda t, r: (calls.append(t), install(t, r)))
    return calls


def names(path):
    return set(zipfile.ZipFile(path).namelist())


def test_source_files_skip_venv_and_caches():
    files = [p.relative_to(ROOT).as_posix() for p in build_zip.source_files(ROOT / "agent")]
    assert "agent/pipeline.py" in files and "agent/contracts.py" in files
    assert not [f for f in files if ".venv" in f or "__pycache__" in f or not f.endswith(".py")]


def test_zip_has_worker_agent_and_deps_without_fakes(fake_deps, tmp_path):
    z = names(build_zip.build(out=tmp_path / "w.zip"))
    assert "backend/functions/audio_received.py" in z and "agent/pipeline.py" in z
    assert "somelib/__init__.py" in z and not [n for n in z if "__pycache__" in n]
    assert "bin/tool.exe" not in z
    assert "it_agent.py" not in z and not [n for n in z if n.startswith("it_data/")]


def test_zip_with_fakes_adds_it_agent_and_dev_samples(fake_deps, tmp_path):
    z = names(build_zip.build(with_fakes=True, out=tmp_path / "w.zip"))
    assert "it_agent.py" in z
    assert {n for n in z if n.startswith("it_data/")} == {"it_data/C01.json", "it_data/C04.json"}


def test_fake_clips_are_dev_split_only():
    import json
    for clip in build_zip.FAKE_CLIPS:
        assert json.loads((build_zip.SAMPLES / f"{clip}.json").read_text(encoding="utf-8"))["split"] == "dev"


def test_deps_are_installed_once_and_reused(fake_deps, tmp_path):
    build_zip.build(out=tmp_path / "a.zip")
    build_zip.build(out=tmp_path / "b.zip")
    assert len(fake_deps) == 1


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_worker_resolves_linux_dependencies_on_windows(monkeypatch, tmp_path, platform):
    calls = []
    monkeypatch.setattr(build_zip.sys, "platform", platform)
    monkeypatch.setattr(build_zip.subprocess, "run", lambda args, check: calls.append(args))
    req = tmp_path / "requirements.txt"
    build_zip.install_deps(tmp_path / "deps", req)
    assert "manylinux2014_x86_64" in calls[-1]
    if platform == "win32":
        resolve, install = calls
        assert "x86_64-manylinux_2_17" in resolve and str(req) in resolve
        assert "--no-deps" in install and install[-1] == resolve[resolve.index("--output-file") + 1]
    else:
        assert len(calls) == 1 and calls[0][-1] == str(req) and "--no-deps" not in calls[0]


def test_sample_mode_runs_with_missing_ssm_and_real_agent_packaged(fake_deps, tmp_path, monkeypatch):
    import boto3
    import importlib
    from backend.shared.config import agent_handler
    from backend.shared.jobs import package

    path = build_zip.build(out=tmp_path / "worker.zip")
    with zipfile.ZipFile(path) as z:
        assert "agent/pipeline.py" in z.namelist()
        z.extract("test_agent.py", tmp_path)
        z.extract("sample-recipe.json", tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("AGENT_HANDLER", "test_agent:generate")
    monkeypatch.setenv("AGENT_SSM_PREFIX", "/andaaz-se/dev")
    monkeypatch.setattr(boto3, "client", lambda *a, **kw: pytest.fail("sample called AWS"))
    try:
        result = agent_handler()(recipeId="sample", audioKey="audio/sample")
        assert package(result)["status"] == "NEEDS_INPUT"
        monkeypatch.setenv("AGENT_HANDLER", "agent.pipeline:generate")
        assert agent_handler() is importlib.import_module("agent.pipeline").generate
    finally:
        sys.modules.pop("test_agent", None)
