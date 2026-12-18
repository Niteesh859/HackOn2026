"""Settings for the extraction pipeline. The ONLY module that reads environment variables.

Cases:
- BEDROCK_MODEL_ID unset or blank -> settings still load; require_model_id() raises ConfigError
- AWS_REGION unset -> falls back to AWS_DEFAULT_REGION, then None (boto / Strands pick their default)
- MODEL_TEMPERATURE unset -> 0.0; not a number -> ConfigError when settings are loaded
- RECIPE_BUCKET unset -> None (only needed by later steps)
- nothing fails at import time
"""

from __future__ import annotations

import os
from dataclasses import dataclass


class ConfigError(RuntimeError):
    """A required setting is missing or malformed."""


@dataclass(frozen=True)
class Settings:
    bedrock_model_id: str | None
    aws_region: str | None
    model_temperature: float
    recipe_bucket: str | None

    def require_model_id(self) -> str:
        if not self.bedrock_model_id:
            raise ConfigError("BEDROCK_MODEL_ID is not set; export it to the Bedrock model or inference-profile id to use")
        return self.bedrock_model_id


def _clean(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def load() -> Settings:
    """Read the settings from the environment now (not cached, so tests can monkeypatch env)."""
    raw_temp = _clean("MODEL_TEMPERATURE")
    try:
        temperature = float(raw_temp) if raw_temp is not None else 0.0
    except ValueError as exc:
        raise ConfigError(f"MODEL_TEMPERATURE must be a number, got {raw_temp!r}") from exc
    return Settings(
        bedrock_model_id=_clean("BEDROCK_MODEL_ID"),
        aws_region=_clean("AWS_REGION") or _clean("AWS_DEFAULT_REGION"),
        model_temperature=temperature,
        recipe_bucket=_clean("RECIPE_BUCKET"),
    )
