"""The backend's entry point into the agent (context/recipe-schema.md, A4 hand-off).

The worker Lambda calls `generate(recipeId=..., audioKey=...)` through AGENT_HANDLER =
`agent.pipeline:generate`. It runs hear -> prepare -> extract -> check, converts the v2
RecipeFile into the backend's recipe shape (tests/fixtures/sample-recipe.json) and returns it.
It writes nothing: the backend validates (`jobs.package`) and stores the result.

Expected failures are raised as AgentError with a backend error code; the backend copies a
known code into the row's errorCode and treats anything else as PROCESSING_FAILED.
"""

from __future__ import annotations

import logging
import os
import re
import time

from . import config
from .contracts import _default_prepare, _fish_bytes_fn, _read_audio, build_recipe_from_segments
from .hear import HearError
from .schema import AudioRef, PipelineFailure, RecipeFile

__all__ = ["generate", "to_backend", "AgentError", "ERROR_CODES"]

log = logging.getLogger(__name__)

# agent failure reason (schema.FailureReason) -> backend errorCode
ERROR_CODES = {
    "no_speech": "NO_SPEECH",
    "not_a_recipe": "NOT_A_RECIPE",
    "model_output_invalid": "INVALID_AGENT_OUTPUT",
    "transcription_failed": "PROCESSING_FAILED",
}

# backend upload content types (backend/shared/recipes.py create) -> file extension for Fish
EXTENSIONS = {"audio/mpeg": "mp3", "audio/wav": "wav", "audio/mp4": "m4a", "audio/webm": "webm"}

_KEY = re.compile(r"audio/[a-f0-9]{32}")


class AgentError(Exception):
    """An expected pipeline failure, for the backend.

    Cases:
    - reason in ERROR_CODES -> .error_code is the backend code, .reason the agent reason
    - unknown reason -> ValueError (programming error)
    - str() never includes the detail (it can quote transcript or model text)
    """

    def __init__(self, reason: str, detail: str = ""):
        if reason not in ERROR_CODES:
            raise ValueError(f"unknown failure reason: {reason}")
        super().__init__(reason)
        self.reason = reason
        self.error_code = ERROR_CODES[reason]
        self.detail = detail


def _template_text(text: str) -> str:
    """Step text safe to put in a template: a literal "{answer}" would make two placeholders.

    Cases: no braces -> unchanged; "{answer}" inside -> becomes "answer".
    """
    return text.replace("{answer}", "answer")


def _nearest_step(steps, segment_ids: list[int]):
    """The step closest to these transcript segments.

    Cases:
    - a step shares a segment, or its segment span covers one -> distance 0
    - otherwise the smallest gap between a segment and a step's span wins
    - ties -> the earlier step (cooking order)
    """
    def distance(step) -> int:
        lo, hi = min(step.from_segments), max(step.from_segments)
        return min(0 if lo <= s <= hi else min(abs(s - lo), abs(s - hi)) for s in segment_ids)
    return min(steps, key=distance)  # min keeps the first of equal distances


def _ingredient_line(ing) -> str:
    """Cases: amount + name; amount null -> name only; note -> appended after " — "."""
    line = f"{ing.amount} {ing.name}" if ing.amount else ing.name
    return f"{line} — {ing.note}" if ing.note else line


def to_backend(recipe: RecipeFile) -> dict:
    """Convert a v2 RecipeFile to the backend shape (title, ingredients, steps, highlights, questions).

    Nothing is dropped:
    - ingredients -> "amount name — note" strings
    - steps -> {id, text}; each step cue and note -> a highlight "Step n: ..."; recipe notes -> last highlight
    - questions -> one per step (the backend allows one):
      - about a step -> that step, template "<step text> ({answer})"
      - about an ingredient -> nearest step by transcript segment, template "<step text> (<name>: {answer})"
      - general (about null) -> first step that has no question yet, else the first step
      - two questions on one step -> merged: prompts joined, the first id kept, template "<step text> ({answer})"

    Cases:
    - no questions -> questions []
    - about id not found (check.py prevents it) -> treated as general
    - step text containing "{answer}" -> made literal so the template keeps exactly one placeholder
    """
    steps = recipe.steps
    by_id = {s.id: s for s in steps}
    ingredients = {i.id: (index, i) for index, i in enumerate(recipe.ingredients)}

    highlights = []
    for n, step in enumerate(steps, 1):
        if step.cue:
            highlights.append(f"Step {n}: {step.cue}")
        if step.note:
            highlights.append(f"Step {n} tip: {step.note}")
    if recipe.notes:
        highlights.append(recipe.notes)

    placed: dict[str, dict] = {}  # step id -> question
    general = []

    def place(step, q, label: str | None, index: int | None = None) -> None:
        text = _template_text(step.text)
        if step.id in placed:
            merged = placed[step.id]
            # One free-text answer to several prompts cannot be split safely.
            merged.pop("ingredientIndex", None)
            merged["prompt"] = f"{merged['prompt']} {q.text}"
            merged["template"] = f"{text} ({{answer}})"
            return
        inner = f"{label}: {{answer}}" if label else "{answer}"
        placed[step.id] = dict(questionId=q.id, stepId=step.id, prompt=q.text, template=f"{text} ({inner})")
        if index is not None:
            placed[step.id]["ingredientIndex"] = index

    for q in recipe.questions:
        if q.about in by_id:
            place(by_id[q.about], q, None)
        elif q.about in ingredients and steps:
            index, ing = ingredients[q.about]
            place(_nearest_step(steps, ing.from_segments), q, ing.name,
                  index if not ing.amount else None)
        else:
            general.append(q)
    for q in general:
        if steps:
            free = next((s for s in steps if s.id not in placed), steps[0])
            place(free, q, None)

    order = {s.id: n for n, s in enumerate(steps)}
    return dict(
        title=recipe.title,
        ingredients=[_ingredient_line(i) for i in recipe.ingredients],
        steps=[dict(id=s.id, text=s.text) for s in steps],
        highlights=highlights,
        questions=sorted(placed.values(), key=lambda q: order[q["stepId"]]),
    )


def _filename(recipe_id: str, content_type: str | None) -> str:
    """Cases: known backend content type -> "<id>.<ext>"; unknown or missing -> "<id>" (Fish sniffs)."""
    ext = EXTENSIONS.get(content_type or "")
    return f"{recipe_id}.{ext}" if ext else recipe_id


def _content_type(s3, bucket: str, key: str) -> str | None:
    """Cases: head works -> ContentType; any error -> None (the read below reports real failures)."""
    try:
        return s3.head_object(Bucket=bucket, Key=key).get("ContentType")
    except Exception:  # noqa: BLE001 - only a filename hint
        return None


def generate(*, recipeId: str, audioKey: str, hear_bytes_fn=None, prepare_fn=None, call_model=None,
             s3_client=None) -> dict:
    """A4 hand-off: the recipe for audio already in AUDIO_BUCKET, in the backend shape.

    Injection points (tests and the local stack pass fakes; None uses the real thing):
    - hear_bytes_fn(data, filename) -> raw transcript dict; default Fish Audio (FISH_AUDIO_API_KEY)
    - prepare_fn(raw) -> list[Segment]; default agent.prepare.prepare
    - call_model: passed to build_recipe_from_segments; default the configured model
    - s3_client: get_object / head_object; default boto3

    Cases:
    - audioKey not "audio/<recipeId>" (32 hex chars) -> ValueError, before any read
    - AUDIO_BUCKET unset -> ConfigError
    - HEAR_PROVIDER=transcribe -> ConfigError (Transcribe needs a file extension the key lacks)
    - FISH_AUDIO_API_KEY missing (real hearing) -> ConfigError
    - audio unreadable in S3, Fish fails, or the transcript is malformed -> AgentError(transcription_failed)
    - fewer than 20 main words -> AgentError(no_speech)
    - model says not a recipe -> AgentError(not_a_recipe)
    - model output invalid twice -> AgentError(model_output_invalid)
    - success -> dict for backend jobs.package (no S3 or DynamoDB writes here)
    """
    if not isinstance(recipeId, str) or audioKey != f"audio/{recipeId}" or not _KEY.fullmatch(audioKey):
        raise ValueError(f"audioKey {audioKey!r} does not match recipeId {recipeId!r}")
    bucket = os.environ.get("AUDIO_BUCKET", "").strip()
    if not bucket:
        raise config.ConfigError("AUDIO_BUCKET is not set")
    settings = config.load()
    if hear_bytes_fn is None:
        if settings.hear_provider != "fish_audio":
            raise config.ConfigError("generate supports HEAR_PROVIDER=fish_audio only")
        hear_bytes_fn = _fish_bytes_fn(settings)
    if s3_client is None:
        import boto3
        s3_client = boto3.client("s3")

    audio = AudioRef(bucket=bucket, key=audioKey)
    t0 = time.monotonic()
    try:
        data = _read_audio(s3_client, audio)
        raw = hear_bytes_fn(data, _filename(recipeId, _content_type(s3_client, bucket, audioKey)))
    except HearError as exc:
        log.info("recipe=%s step=hear outcome=transcription_failed duration=%.2fs", recipeId, time.monotonic() - t0)
        raise AgentError("transcription_failed", getattr(exc, "detail", None) or str(exc)) from exc
    log.info("recipe=%s step=hear outcome=ok duration=%.2fs", recipeId, time.monotonic() - t0)

    try:
        segments = (prepare_fn or _default_prepare())(raw)
    except ValueError as exc:
        raise AgentError("transcription_failed", f"could not read the transcript: {type(exc).__name__}") from exc

    try:
        recipe = build_recipe_from_segments(segments, recipeId, call_model=call_model)
    except PipelineFailure as exc:
        raise AgentError(exc.reason, exc.detail) from exc
    return to_backend(recipe)
