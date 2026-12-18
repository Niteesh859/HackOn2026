"""Shared settings and helpers for the synthetic test-clip pipeline.

Everything this pipeline reads or writes lives in evals/dataset/.
The API key is read from GEMINI_API_KEY (env var or the repo-root .env, which is gitignored).
"""
from __future__ import annotations

import os
import time
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
SPEC = HERE / "Andaaz-Se-Test-Clips.md"

OUT = HERE / "out"
AUDIO_DIR = OUT / "audio"          # C01.wav ... C16.wav (gitignored by *.wav)
MANIFEST_DIR = OUT / "manifests"   # C01.json ... per-turn timestamps
TURN_DIR = OUT / "turns"           # per-turn PCM cache, so a crash never re-bills a turn
SAMPLE_DIR = OUT / "samples"       # voice-design preview samples
VOICES_FILE = OUT / "voices.json"  # {"Dadi": "voice_...", "Riya": "voice_..."}
USAGE_FILE = OUT / "usage.jsonl"   # one line per API call, raw usage as returned

MODEL = "gemini-3.8-flash-tts"
SAMPLE_RATE = 24000
SAMPLE_WIDTH = 2   # bytes, 16-bit PCM
CHANNELS = 1
GAP_MS = 300

# Pricing, USD per 1M tokens. Source: https://ai.google.dev/gemini-api/docs/pricing (checked 2026-12-18).
AUDIO_TOKENS_PER_SECOND = 25
PRICE_SWITCH = date(2027, 1, 1)
PRICES = {
    "standard": {"until_2026": {"input": 0.50, "output": 9.00}, "from_2027": {"input": 1.00, "output": 18.00}},
    "batch":    {"until_2026": {"input": 0.25, "output": 4.50}, "from_2027": {"input": 0.50, "output": 9.00}},
}


def current_period(today: date | None = None) -> str:
    return "until_2026" if (today or date.today()) < PRICE_SWITCH else "from_2027"


def load_env() -> None:
    """Copy KEY=VALUE lines from the repo-root .env into os.environ without overwriting.

    Cases: no .env -> nothing; blank/comment/no '=' lines -> skipped;
    'export KEY=v' -> KEY; quoted values -> unquoted; key already in env -> kept.
    """
    path = REPO_ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


OPENROUTER_MODEL = "google/gemini-3.8-flash-tts"
OPENROUTER_URL = "https://openrouter.ai/api/v1/audio/speech"


def provider() -> str:
    """'gemini' (direct Google API, default) or 'openrouter'; set TTS_PROVIDER in .env."""
    load_env()
    return os.environ.get("TTS_PROVIDER", "gemini").strip().lower()


def provider_key_set() -> bool:
    load_env()
    if provider() == "openrouter":
        return bool(os.environ.get("OPENROUTER_API_KEY"))
    return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))


class HTTPFailure(Exception):
    """HTTP error with .code, so with_retry can decide whether to retry."""

    def __init__(self, code: int, message: str):
        super().__init__(f"HTTP {code}: {message}")
        self.code = code


def make_client():
    """Return a google-genai client on v1beta (TTS and voices need v1beta)."""
    load_env()
    if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        raise SystemExit("GEMINI_API_KEY is not set. Add it to the repo-root .env (gitignored) or export it.")
    try:
        from google import genai
    except ImportError:
        raise SystemExit("google-genai is not installed: pip install -r evals/dataset/requirements.txt")
    return genai.Client(http_options={"api_version": "v1beta"})


def with_retry(fn, *, what: str, attempts: int = 5):
    """Call fn(); retry only on rate limits (429) and server errors (5xx), with backoff.

    Cases: success -> result; 429/5xx/timeout -> wait 2,4,8,16 s then retry; last attempt fails -> raise;
    any other error (400 bad request, 401/403 key, 404 model) -> raise at once, never retried.
    """
    delay = 2.0
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:  # SDK raises google.genai.errors.APIError with .code
            code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
            timed_out = "timeout" in type(exc).__name__.lower()
            if (code not in (429, 500, 502, 503, 504) and not timed_out) or attempt == attempts:
                raise
            print(f"    {what}: {'timed out' if timed_out else f'HTTP {code}'}, retry {attempt}/{attempts - 1} in {delay:.0f}s")
            time.sleep(delay)
            delay *= 2
