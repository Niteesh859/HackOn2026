"""The ONLY module code outside agent/ may import (context/extraction-pipeline.md §5).

Version 0 wires steps 3 and 4. `build_recipe` (full pipeline with Transcribe and S3)
comes in build steps 6-7.
"""

from __future__ import annotations

import logging
import time

from . import check, config, extract
from .schema import AudioRef, Failure, PipelineFailure, PipelineResult, RecipeFile, Segment

__all__ = ["build_recipe", "build_recipe_from_segments", "prepare_local_run", "ConfigError", "AudioRef", "PipelineResult",
           "RecipeFile", "Segment", "PipelineFailure"]

log = logging.getLogger(__name__)

MIN_MAIN_WORDS = 20  # §8 no_speech

ConfigError = config.ConfigError


def prepare_local_run() -> str:
    """For laptop runs (run_local, evals): read the repo-root .env, then check the model is set.

    Returns the model id. Never called on Lambda, where settings come from the environment.

    Cases:
    - BEDROCK_MODEL_ID in the environment or .env -> returned
    - missing everywhere -> ConfigError (fail fast, before any case runs)
    - bad MODEL_TEMPERATURE -> ConfigError
    """
    config.load_env_file()
    return config.load().require_model_id()


def main_word_count(segments: list[Segment]) -> int:
    """Count whitespace-separated words spoken by `main` segments.

    Cases:
    - no segments -> 0
    - only `other` segments -> 0
    - empty or whitespace-only text -> 0 for that segment
    - repeated spaces, tabs or newlines -> not counted as words
    """
    return sum(len(s.text.split()) for s in segments if s.speaker == "main")


def build_recipe_from_segments(segments: list[Segment], recipe_id: str, *, call_model=None) -> RecipeFile:
    """Steps 3 and 4 only. No AWS calls except the model. Used by evals and tests.

    `call_model` replaces the Bedrock call (tests pass a fake); None uses agent.model.

    Cases:
    - empty or blank recipe_id -> ValueError (caller bug), before any model call
    - fewer than 20 words from main speakers (incl. no segments) -> PipelineFailure(no_speech), no model call
    - exactly 20 main words -> goes on to the model
    - model output invalid twice (schema or check rules) -> PipelineFailure(model_output_invalid)
    - model says no cooking instructions -> PipelineFailure(not_a_recipe); never retried
    - call_model raises an unexpected exception -> propagates (programming error)
    - valid draft -> RecipeFile with start_seconds computed and questions open

    Logging (§12): exactly one INFO line per step, `recipe=<id> step=<extract|check>
    outcome=<ok|reason> duration=<s>`, success or failure. No transcript text, no
    failure detail (it can quote model output) at INFO.
    """
    if not recipe_id or not recipe_id.strip():
        raise ValueError("recipe_id must be a non-empty string")
    words = main_word_count(segments)
    if words < MIN_MAIN_WORDS:
        raise PipelineFailure("no_speech", f"{words} words from the main speaker (need {MIN_MAIN_WORDS})")

    def accept(draft) -> str | None:
        if not draft.is_recipe:
            return None  # a valid answer; check() turns it into not_a_recipe
        return "; ".join(check.rule_errors(draft, segments)) or None

    t0 = time.monotonic()
    draft = extract.extract(segments, call_model=call_model, accept=accept)
    outcome = draft.reason if isinstance(draft, Failure) else "ok"
    log.info("recipe=%s step=extract outcome=%s duration=%.2fs", recipe_id, outcome, time.monotonic() - t0)
    if isinstance(draft, Failure):
        raise PipelineFailure(draft.reason, draft.detail)

    t1 = time.monotonic()
    result = check.check(draft, segments, recipe_id)
    outcome = result.reason if isinstance(result, Failure) else "ok"
    log.info("recipe=%s step=check outcome=%s duration=%.3fs", recipe_id, outcome, time.monotonic() - t1)
    if isinstance(result, Failure):
        raise PipelineFailure(result.reason, result.detail)
    return result


def build_recipe(audio: AudioRef, recipe_id: str) -> PipelineResult:
    """Full pipeline: hear -> prepare -> extract -> check. Build steps 6-7; not in v0 yet."""
    raise NotImplementedError("build_recipe arrives with prepare.py and hear.py (build steps 6-7)")
