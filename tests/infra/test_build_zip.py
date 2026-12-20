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
