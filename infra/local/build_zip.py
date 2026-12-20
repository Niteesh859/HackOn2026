"""Build the worker Lambda ZIP: backend worker + agent + their dependencies, for Python 3.12 x86_64.

    python infra/local/build_zip.py                    # -> infra/local/build/worker.zip
    python infra/local/build_zip.py --with-fakes       # + tests/integration/lambda_fakes (local stack only)

Dependencies come from agent/requirements.txt, installed for the Lambda platform (manylinux x86_64,
CPython 3.12) whatever the build machine is. The Lambda entry point stays
backend.functions.audio_received.lambda_handler; AGENT_HANDLER picks the agent callable.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "infra/local/build"
FAKES = ROOT / "tests/integration/lambda_fakes"
SAMPLES = ROOT / "evals/samples/2026-12-19"
FAKE_CLIPS = ("C01", "C04")  # dev split only: C01 has 2 questions, C04 none
SKIP_PARTS = {".venv", "__pycache__", "node_modules", ".pytest_cache"}
PLATFORM = ["--platform", "manylinux2014_x86_64", "--implementation", "cp",
            "--python-version", "3.12", "--only-binary=:all:"]


def source_files(folder: Path):
    """Cases: .py files under folder -> yielded; anything under .venv, __pycache__ or other SKIP_PARTS -> skipped."""
    for path in sorted(folder.rglob("*")):
        if path.is_file() and not SKIP_PARTS & set(path.relative_to(ROOT).parts) and path.suffix == ".py":
            yield path


def install_deps(target: Path, requirements: Path) -> None:
    """Install Linux wheels. On Windows resolve platform markers with uv before pip."""
    cmd = [sys.executable, "-m", "pip", "install", "-q", "--target", str(target), *PLATFORM]
    if sys.platform != "win32":
        subprocess.run([*cmd, "-r", str(requirements)], check=True)
        return
    # pip --platform selects Linux wheels but evaluates sys_platform against Windows.
    with tempfile.TemporaryDirectory() as tmp:
        lock = Path(tmp) / "linux.txt"
        subprocess.run([sys.executable, "-m", "uv", "pip", "compile",
                        "--python-version", "3.12", "--python-platform", "x86_64-manylinux_2_17",
                        "--only-binary", ":all:", str(requirements), "--output-file", str(lock),
                        "--quiet"], check=True)
        subprocess.run([*cmd, "--no-deps", "--no-compile", "-r", str(lock)], check=True)


def build(with_fakes: bool = False, out: Path = BUILD / "worker.zip") -> Path:
    """Write the ZIP and return its path.

    Cases:
    - dependencies cached in build/deps-<hash of requirements> -> reused, not reinstalled
    - with_fakes -> it_agent.py at the ZIP root and it_data/<clip>.json from evals/samples
    - without -> include sample handler, omit integration fakes
    """
    req = ROOT / "agent/requirements.txt"
    deps = BUILD / f"deps-{hashlib.sha256(req.read_bytes()).hexdigest()[:12]}"
    if not deps.exists():
        tmp = deps.with_suffix(".tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        install_deps(tmp, req)
        tmp.rename(deps)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(deps.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix.lower() not in {".exe", ".pyd"}:
                z.write(path, path.relative_to(deps).as_posix())
        for folder in ("backend", "agent"):
            for path in source_files(ROOT / folder):
                z.write(path, path.relative_to(ROOT).as_posix())
        # Keep the existing development handler available during rollout and rollback.
        z.write(ROOT / "infra/local/sample_agent.py", "test_agent.py")
        z.write(ROOT / "tests/fixtures/sample-recipe.json", "sample-recipe.json")
        if with_fakes:
            for path in FAKES.glob("*.py"):
                z.write(path, path.name)
            for clip in FAKE_CLIPS:
                z.write(SAMPLES / f"{clip}.json", f"it_data/{clip}.json")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--with-fakes", action="store_true")
    args = parser.parse_args()
    path = build(args.with_fakes)
    print(f"{path} {path.stat().st_size / 1e6:.1f} MB")
