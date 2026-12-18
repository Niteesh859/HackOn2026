"""Settings for the extraction pipeline. The ONLY module that reads environment variables.

Cases:
- BEDROCK_MODEL_ID unset or blank -> settings still load; require_model_id() raises ConfigError
- AWS_REGION unset or blank -> falls back to AWS_DEFAULT_REGION, then None (boto / Strands pick their default)
- MODEL_TEMPERATURE unset or blank -> 0.0; not a number, nan/inf or negative -> ConfigError when settings are loaded
- RECIPE_BUCKET unset or blank -> None (only needed by later steps)
- TRANSCRIBE_LANGUAGE_MODE unset or blank -> "multi"; "multi", "identify", "hi-IN" or "en-IN" -> kept;
  anything else (case matters) -> ConfigError when settings are loaded
- TRANSCRIBE_MAX_SPEAKERS unset or blank -> 2; whole number 2..30 -> int; else -> ConfigError
- TRANSCRIBE_POLL_SECONDS unset or blank -> 5.0; TRANSCRIBE_TIMEOUT_SECONDS unset or blank -> 840.0;
  either one not a number, nan/inf, zero or negative -> ConfigError
- surrounding whitespace on any value -> stripped
- nothing fails at import time
- load_env_file(): repo-root .env read for local runs only; real env vars always win
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

# Transcribe (spec §2: language identification over hi-IN and en-IN, no custom vocabulary).
TRANSCRIBE_LANGUAGE_OPTIONS = ("hi-IN", "en-IN")
# "multi" = IdentifyMultipleLanguages (code-switched media), "identify" = IdentifyLanguage (one
# language per file), or a fixed LanguageCode. AWS docs: hi-IN and en-IN are both in the
# multi-language list, and batch language id combines with any other feature (diarization incl.).
TRANSCRIBE_LANGUAGE_MODES = ("multi", "identify") + TRANSCRIBE_LANGUAGE_OPTIONS
MAX_SPEAKERS_RANGE = (2, 30)  # botocore MaxSpeakers shape: min 2, max 30


class ConfigError(RuntimeError):
    """A required setting is missing or malformed."""


@dataclass(frozen=True)
class Settings:
    """Loaded settings; frozen (assigning a field raises FrozenInstanceError)."""

    bedrock_model_id: str | None
    aws_region: str | None
    model_temperature: float
    recipe_bucket: str | None
    transcribe_language_mode: str = "multi"
    transcribe_max_speakers: int = 2
    transcribe_poll_seconds: float = 5.0
    transcribe_timeout_seconds: float = 840.0  # fits the 15-min Lambda (spec §6) with room for steps 2-4

    def require_model_id(self) -> str:
        """Return the model id.

        Cases:
        - set -> returned
        - None or "" -> ConfigError
        """
        if not self.bedrock_model_id:
            raise ConfigError("BEDROCK_MODEL_ID is not set; put the Bedrock inference-profile id in the repo-root .env or export it")
        return self.bedrock_model_id


def _clean(name: str) -> str | None:
    """Env var value stripped of whitespace. Cases: unset -> None; blank -> None; else stripped value."""
    value = os.environ.get(name, "").strip()
    return value or None


def _temperature(raw: str | None) -> float:
    """Cases: None -> 0.0; number >= 0 -> float; not a number, nan, inf or negative -> ConfigError."""
    if raw is None:
        return 0.0
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"MODEL_TEMPERATURE must be a number, got {raw!r}") from exc
    if not math.isfinite(value) or value < 0:
        raise ConfigError(f"MODEL_TEMPERATURE must be a finite number >= 0, got {raw!r}")
    return value


def _language_mode(raw: str | None) -> str:
    """Cases: None -> "multi"; one of TRANSCRIBE_LANGUAGE_MODES -> kept; else -> ConfigError."""
    if raw is None:
        return "multi"
    if raw not in TRANSCRIBE_LANGUAGE_MODES:
        raise ConfigError(f"TRANSCRIBE_LANGUAGE_MODE must be one of {', '.join(TRANSCRIBE_LANGUAGE_MODES)}, got {raw!r}")
    return raw


def _max_speakers(raw: str | None) -> int:
    """Cases: None -> 2; whole number in MAX_SPEAKERS_RANGE -> int; not an int or out of range -> ConfigError."""
    if raw is None:
        return 2
    low, high = MAX_SPEAKERS_RANGE
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"TRANSCRIBE_MAX_SPEAKERS must be a whole number {low}..{high}, got {raw!r}") from exc
    if not low <= value <= high:
        raise ConfigError(f"TRANSCRIBE_MAX_SPEAKERS must be a whole number {low}..{high}, got {raw!r}")
    return value


def _positive_seconds(name: str, raw: str | None, default: float) -> float:
    """Cases: None -> default; finite number > 0 -> float; not a number, nan, inf, 0 or negative -> ConfigError."""
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number of seconds, got {raw!r}") from exc
    if not math.isfinite(value) or value <= 0:
        raise ConfigError(f"{name} must be a finite number > 0, got {raw!r}")
    return value


def load() -> Settings:
    """Read the settings from the environment now (not cached, so tests can monkeypatch env).

    Cases: see the module docstring.
    """
    return Settings(
        bedrock_model_id=_clean("BEDROCK_MODEL_ID"),
        aws_region=_clean("AWS_REGION") or _clean("AWS_DEFAULT_REGION"),
        model_temperature=_temperature(_clean("MODEL_TEMPERATURE")),
        recipe_bucket=_clean("RECIPE_BUCKET"),
        transcribe_language_mode=_language_mode(_clean("TRANSCRIBE_LANGUAGE_MODE")),
        transcribe_max_speakers=_max_speakers(_clean("TRANSCRIBE_MAX_SPEAKERS")),
        transcribe_poll_seconds=_positive_seconds("TRANSCRIBE_POLL_SECONDS", _clean("TRANSCRIBE_POLL_SECONDS"), 5.0),
        transcribe_timeout_seconds=_positive_seconds("TRANSCRIBE_TIMEOUT_SECONDS", _clean("TRANSCRIBE_TIMEOUT_SECONDS"), 840.0),
    )


def load_env_file(path: Path = DEFAULT_ENV_FILE) -> list[str]:
    """Put KEY=value lines from a local .env into os.environ, for laptop runs (never Lambda).

    Returns the names it set.

    Cases:
    - file missing -> nothing set, []
    - blank lines and lines starting with # -> skipped
    - line without "=" -> skipped
    - `export KEY=value` -> same as KEY=value
    - value wrapped in matching single or double quotes -> quotes removed, kept verbatim inside
    - unquoted value followed by whitespace + # -> the comment is dropped (`KEY=   # note` is empty)
    - KEY already set in the environment (even blank) -> left as is (real env wins)
    - empty value (KEY=) -> not set, so the setting stays unset
    """
    if not path.is_file():
        return []
    names = []
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, value = (part.strip() for part in line.split("=", 1))
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        elif value.startswith("#"):
            value = ""
        else:
            value = value.split(" #", 1)[0].split("\t#", 1)[0].strip()
        if not key or not value or key in os.environ:
            continue
        os.environ[key] = value
        names.append(key)
    return names
