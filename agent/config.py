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
- MODEL_PROVIDER unset or blank -> "openrouter"; "openrouter" or "bedrock" -> kept; anything else
  (case matters) -> ConfigError when settings are loaded
- OPENROUTER_API_KEY, OPENROUTER_MODEL unset or blank -> None; settings still load;
  require_openrouter_key() / require_model_id() raise ConfigError when a model is built
- OPENROUTER_BASE_URL unset or blank -> "https://openrouter.ai/api/v1"; set -> kept (trailing "/" dropped);
  not starting with http:// or https:// -> ConfigError
- require_model_id() -> BEDROCK_MODEL_ID for provider bedrock, OPENROUTER_MODEL for openrouter;
  the error names the env var for the active provider
- HEAR_PROVIDER unset or blank -> "fish_audio"; "fish_audio" or "transcribe" -> kept; else -> ConfigError
- FISH_AUDIO_API_KEY unset or blank -> None; require_fish_key() raises ConfigError
- FISH_ASR_LANGUAGE unset or blank -> None (Fish auto-detects the language); set -> kept as a hint
- FISH_ASR_MODEL unset or blank -> "transcribe-2-pro" (Fish bills a missing/unknown model header as the retired
  transcribe-1, so the id is always sent explicitly); set -> kept
- FISH_TIMEOUT_SECONDS unset or blank -> 900 (Fish suggests ~15 min for long audio); not a finite number > 0 -> ConfigError
  (Fish docs: optional ISO 639-1 hint such as `en`; detection is automatic either way, unknown hints are ignored)
- surrounding whitespace on any value -> stripped
- nothing fails at import time
- load_env_file(): repo-root .env read for local runs only; real env vars always win
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, fields
from pathlib import Path

DEFAULT_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

# Transcribe (spec §2: language identification over hi-IN and en-IN, no custom vocabulary).
TRANSCRIBE_LANGUAGE_OPTIONS = ("hi-IN", "en-IN")
# "multi" = IdentifyMultipleLanguages (code-switched media), "identify" = IdentifyLanguage (one
# language per file), or a fixed LanguageCode. AWS docs: hi-IN and en-IN are both in the
# multi-language list, and batch language id combines with any other feature (diarization incl.).
TRANSCRIBE_LANGUAGE_MODES = ("multi", "identify") + TRANSCRIBE_LANGUAGE_OPTIONS
MAX_SPEAKERS_RANGE = (2, 30)  # botocore MaxSpeakers shape: min 2, max 30

# Extraction model host. OpenRouter is the default (free `:free` models, no AWS plan needed);
# Bedrock stays as the second provider.
MODEL_PROVIDERS = ("openrouter", "bedrock")
DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"  # openrouter.ai/docs/quickstart
# Speech to text. Fish Audio ASR is the default; Amazon Transcribe stays as the second provider.
HEAR_PROVIDERS = ("fish_audio", "transcribe")
DEFAULT_FISH_ASR_MODEL = "transcribe-2-pro"  # Fish ASR model header (docs.fish.audio pricing page)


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
    model_provider: str = "openrouter"
    openrouter_api_key: str | None = None
    openrouter_model: str | None = None
    openrouter_base_url: str = DEFAULT_OPENROUTER_BASE_URL
    hear_provider: str = "fish_audio"
    fish_audio_api_key: str | None = None
    fish_asr_language: str | None = None
    fish_asr_model: str = DEFAULT_FISH_ASR_MODEL
    fish_timeout_seconds: float = 900.0

    def __repr__(self) -> str:
        # never print API keys (logs, test failures)
        hidden = {"openrouter_api_key", "fish_audio_api_key"}
        parts = ", ".join(
            f"{f.name}={'***' if f.name in hidden and getattr(self, f.name) else repr(getattr(self, f.name))}"
            for f in fields(self)
        )
        return f"Settings({parts})"

    def require_model_id(self) -> str:
        """Return the model id for the active provider.

        Cases:
        - provider bedrock, BEDROCK_MODEL_ID set -> returned; None or "" -> ConfigError naming BEDROCK_MODEL_ID
        - provider openrouter, OPENROUTER_MODEL set -> returned; None or "" -> ConfigError naming OPENROUTER_MODEL
        """
        if self.model_provider == "bedrock":
            if not self.bedrock_model_id:
                raise ConfigError("BEDROCK_MODEL_ID is not set; put the Bedrock inference-profile id in the repo-root .env or export it")
            return self.bedrock_model_id
        if not self.openrouter_model:
            raise ConfigError("OPENROUTER_MODEL is not set; put an OpenRouter model id (e.g. one ending in :free) in the repo-root .env or export it")
        return self.openrouter_model

    def require_openrouter_key(self) -> str:
        """Cases: OPENROUTER_API_KEY set -> returned; None or "" -> ConfigError."""
        if not self.openrouter_api_key:
            raise ConfigError("OPENROUTER_API_KEY is not set; put your OpenRouter key in the repo-root .env or export it")
        return self.openrouter_api_key

    def require_fish_key(self) -> str:
        """Cases: FISH_AUDIO_API_KEY set -> returned; None or "" -> ConfigError."""
        if not self.fish_audio_api_key:
            raise ConfigError("FISH_AUDIO_API_KEY is not set; put your Fish Audio key in the repo-root .env or export it")
        return self.fish_audio_api_key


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


def _choice(name: str, raw: str | None, options: tuple[str, ...]) -> str:
    """Cases: None -> options[0] (the default); one of options -> kept; else -> ConfigError naming the env var."""
    if raw is None:
        return options[0]
    if raw not in options:
        raise ConfigError(f"{name} must be one of {', '.join(options)}, got {raw!r}")
    return raw


def _base_url(raw: str | None) -> str:
    """Cases: None -> DEFAULT_OPENROUTER_BASE_URL; http(s) URL -> kept without trailing "/"; else -> ConfigError."""
    if raw is None:
        return DEFAULT_OPENROUTER_BASE_URL
    if not raw.startswith(("https://", "http://")):
        raise ConfigError(f"OPENROUTER_BASE_URL must start with https:// or http://, got {raw!r}")
    return raw.rstrip("/")


def _provider_values() -> dict[str, str | None]:
    """Local builds use env. With SSM, require a complete typed set before any paid call."""
    names = ("FISH_AUDIO_API_KEY", "OPENROUTER_API_KEY", "OPENROUTER_MODEL")
    prefix = _clean("AGENT_SSM_PREFIX")
    if not prefix:
        return {name: _clean(name) for name in names}

    import boto3
    from botocore.exceptions import BotoCoreError, ClientError

    paths = {prefix.rstrip("/") + "/" + name: name for name in names}
    try:
        response = boto3.client("ssm").get_parameters(Names=list(paths), WithDecryption=True)
    except (ClientError, BotoCoreError):
        raise ConfigError("Cannot read agent parameters from SSM") from None
    values = {}
    for item in response["Parameters"]:
        name = paths[item["Name"]]
        allowed = ("String", "SecureString") if name == "OPENROUTER_MODEL" else ("SecureString",)
        value = item["Value"].strip()
        if item["Type"] not in allowed or not value:
            raise ConfigError(f"Invalid SSM type or empty value for {name}")
        values[name] = value
    if len(values) != len(names):
        raise ConfigError("Incomplete agent parameters in SSM")
    return values


def load() -> Settings:
    """Read the settings from the environment now (not cached, so tests can monkeypatch env).

    Cases: see the module docstring.
    """
    providers = _provider_values()
    return Settings(
        bedrock_model_id=_clean("BEDROCK_MODEL_ID"),
        aws_region=_clean("AWS_REGION") or _clean("AWS_DEFAULT_REGION"),
        model_temperature=_temperature(_clean("MODEL_TEMPERATURE")),
        recipe_bucket=_clean("RECIPE_BUCKET"),
        transcribe_language_mode=_language_mode(_clean("TRANSCRIBE_LANGUAGE_MODE")),
        transcribe_max_speakers=_max_speakers(_clean("TRANSCRIBE_MAX_SPEAKERS")),
        transcribe_poll_seconds=_positive_seconds("TRANSCRIBE_POLL_SECONDS", _clean("TRANSCRIBE_POLL_SECONDS"), 5.0),
        transcribe_timeout_seconds=_positive_seconds("TRANSCRIBE_TIMEOUT_SECONDS", _clean("TRANSCRIBE_TIMEOUT_SECONDS"), 840.0),
        model_provider=_choice("MODEL_PROVIDER", _clean("MODEL_PROVIDER"), MODEL_PROVIDERS),
        openrouter_api_key=providers["OPENROUTER_API_KEY"],
        openrouter_model=providers["OPENROUTER_MODEL"],
        openrouter_base_url=_base_url(_clean("OPENROUTER_BASE_URL")),
        hear_provider=_choice("HEAR_PROVIDER", _clean("HEAR_PROVIDER"), HEAR_PROVIDERS),
        fish_audio_api_key=providers["FISH_AUDIO_API_KEY"],
        fish_asr_language=_clean("FISH_ASR_LANGUAGE"),
        fish_asr_model=_clean("FISH_ASR_MODEL") or DEFAULT_FISH_ASR_MODEL,
        fish_timeout_seconds=_positive_seconds("FISH_TIMEOUT_SECONDS", _clean("FISH_TIMEOUT_SECONDS"), 900.0),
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
