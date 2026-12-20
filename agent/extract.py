"""Step 3: segments -> draft recipe, via the model (context/extraction-pipeline.md §3, §4).

Imports only model, schema and prompts.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Callable

from pydantic import ValidationError

from .prompts.extract import EXTRACT_PROMPT, build_user_message
from .schema import DraftRecipe, Failure, Segment

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 2

CallModel = Callable[[str, str], "dict | DraftRecipe"]
Accept = Callable[[DraftRecipe], "str | None"]


def _invalid_output_errors() -> tuple[type[BaseException], ...]:
    errors: list[type[BaseException]] = [ValidationError, ValueError, json.JSONDecodeError]
    try:
        from strands.types.exceptions import StructuredOutputException

        errors.append(StructuredOutputException)
    except ImportError:  # strands not installed (e.g. tests with a fake model)
        pass
    return tuple(errors)


def _default_call_model(system_prompt: str, user_text: str):
    from . import model  # lazy: tests with a fake model never touch Strands/boto

    return model.call_extract_model(system_prompt, user_text)


def extract(
    segments: list[Segment],
    *,
    call_model: CallModel | None = None,
    accept: Accept | None = None,
) -> DraftRecipe | Failure:
    """Ask the model for a DraftRecipe; at most 2 model calls.

    `call_model(system_prompt, user_text)` returns a dict or DraftRecipe (default:
    model.call_extract_model). `accept(draft)` returns an error string to reject a valid
    draft (e.g. check.py's code rules), or None/"" to accept it.

    Cases:
    - first attempt valid and accepted -> that draft
    - valid draft with is_recipe False -> returned as-is (check.py makes it not_a_recipe)
    - first invalid (call raises ValidationError/ValueError/JSON/Strands structured-output error,
      result fails DraftRecipe.model_validate, or accept() returns an error) -> one more call,
      with the error appended to the user message
    - second invalid -> Failure(reason="model_output_invalid", detail=<last error>)
    - call raises any other exception (programming error, credentials, network) -> propagates
      at once, no second call
    - accept() raises -> propagates (a bug in the caller's rules)
    - accept() returns "" -> accepted, same as None
    - call_model returns a DraftRecipe instance -> used as-is; a dict -> validated
    - call_model returns None / a list / a string -> fails validation -> counts as invalid
    - empty segments -> still sent; the model should answer is_recipe False
    - failure detail is the last error, cut to 500 chars

    Logging: per-attempt lines are DEBUG only (they carry no recipe id, and error text may
    quote model output). contracts.py logs the one INFO line for this step (§12).
    """
    if call_model is None:
        call_model = _default_call_model
    invalid_errors = _invalid_output_errors()

    error: str | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        user_text = build_user_message(segments, previous_error=error)
        started = time.monotonic()
        try:
            raw = call_model(EXTRACT_PROMPT, user_text)
            draft = raw if isinstance(raw, DraftRecipe) else DraftRecipe.model_validate(raw)
        except invalid_errors as exc:
            error = f"{type(exc).__name__}: {exc}"
            draft = None
        finally:
            log.debug("step=extract attempt=%d duration=%.2fs", attempt, time.monotonic() - started)

        if draft is not None:
            rejection = accept(draft) if accept is not None else None
            if not rejection:
                return draft
            error = rejection
        log.debug("extract attempt %d invalid: %s", attempt, error)

    return Failure(reason="model_output_invalid", detail=(error or "invalid model output")[:500])
