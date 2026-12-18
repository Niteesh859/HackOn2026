"""Settings for the extraction pipeline. The ONLY module that reads environment variables.

Cases:
- BEDROCK_MODEL_ID unset or blank -> settings still load; require_model_id() raises ConfigError
- AWS_REGION unset or blank -> falls back to AWS_DEFAULT_REGION, then None (boto / Strands pick their default)
- MODEL_TEMPERATURE unset or blank -> 0.0; not a number, nan/inf or negative -> ConfigError when settings are loaded
- RECIPE_BUCKET unset or blank -> None (only needed by later steps)
- surrounding whitespace on any value -> stripped
- nothing fails at import time
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass


class ConfigError(RuntimeError):
    """A required setting is missing or malformed."""


@dataclass(frozen=True)
class Settings:
    """Loaded settings; frozen (assigning a field raises FrozenInstanceError)."""

    bedrock_model_id: str | None
    aws_region: str | None
    model_temperature: float
    recipe_bucket: str | None

    def require_model_id(self) -> str:
        """Return the model id.

        Cases:
        - set -> returned
        - None or "" -> ConfigError
        """
        if not self.bedrock_model_id:
            raise ConfigError("BEDROCK_MODEL_ID is not set; export it to the Bedrock model or inference-profile id to use")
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


def load() -> Settings:
    """Read the settings from the environment now (not cached, so tests can monkeypatch env).

    Cases: see the module docstring.
    """
    return Settings(
        bedrock_model_id=_clean("BEDROCK_MODEL_ID"),
        aws_region=_clean("AWS_REGION") or _clean("AWS_DEFAULT_REGION"),
        model_temperature=_temperature(_clean("MODEL_TEMPERATURE")),
        recipe_bucket=_clean("RECIPE_BUCKET"),
    )
