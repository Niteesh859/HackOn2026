"""The ONLY module code outside agent/ may import (context/extraction-pipeline.md §5).

`build_recipe_from_segments` wires steps 3 and 4; `build_recipe` runs the full pipeline
(Transcribe via hear.py, prepare.py, then steps 3-4) and writes the recipe file to S3.
"""

from __future__ import annotations

import importlib
import json
import logging
import time

from . import check, config, extract
from .hear import parse_audio_key as _parse_key  # the one audio-key parser; hear needs no credentials to import
from .schema import AudioRef, Failure, PipelineFailure, PipelineResult, RecipeFile, Segment

__all__ = ["build_recipe", "build_recipe_from_segments", "transcribe_for_eval", "transcribe_file_for_eval", "prepare_local_run",
           "ConfigError", "AudioRef", "PipelineResult", "RecipeFile", "Segment", "PipelineFailure"]

log = logging.getLogger(__name__)

MIN_MAIN_WORDS = 20  # §8 no_speech

ConfigError = config.ConfigError


def prepare_local_run() -> str:
    """For laptop runs (run_local, evals): read the repo-root .env, then check the model is set.

    Returns the model id. Never called on Lambda, where settings come from the environment.

    Cases:
    - model id for the active MODEL_PROVIDER (OPENROUTER_MODEL or BEDROCK_MODEL_ID) in env or .env -> returned
    - missing everywhere -> ConfigError naming the right variable (fail fast, before any case runs)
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


def parse_audio_key(key: str) -> tuple[str, str]:
    """Split `audio/{user_id}/{recipe_id}.{ext}` into (user_id, recipe_id).

    Cases:
    - `audio/u1/r1.m4a` -> ("u1", "r1")
    - recipe_id containing dots (`audio/u1/r.1.m4a`) -> ("u1", "r.1"); only the last dot splits the extension
    - wrong prefix, too few or too many path parts -> ValueError
    - empty user_id, empty recipe_id or no/empty extension -> ValueError
    - surrounding whitespace in any part -> ValueError (keys are used verbatim, never trimmed)
    """
    user_id, recipe_id, _ext = _parse_key(key)
    return user_id, recipe_id


def _transcription_errors() -> tuple[type[BaseException], ...]:
    """The exception classes that mean "Transcribe failed" (§8 transcription_failed).

    Resolved at call time from `agent.hear` through sys.modules, so this module imports before
    hear.py exists and tests can install a stand-in module. hear.py missing -> () (nothing is
    mapped; any error from an injected hear_fn propagates as a programming error).
    """
    try:
        hear = importlib.import_module(f"{__package__}.hear")
    except ModuleNotFoundError as exc:
        if exc.name != f"{__package__}.hear":
            raise  # hear.py exists but one of its own imports is missing: a real bug
        return ()
    return (hear.HearError,)


def _read_audio(s3, audio: AudioRef) -> bytes:
    """The audio bytes from S3, for hear providers that take bytes (Fish Audio).

    Cases: object read -> bytes; S3/botocore error (missing object, no access) -> hear.HearError.
    """
    from botocore.exceptions import BotoCoreError, ClientError

    from .hear import HearError

    try:
        return s3.get_object(Bucket=audio.bucket, Key=audio.key)["Body"].read()
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "ClientError")
        raise HearError(f"could not read the audio from S3: {code}") from exc
    except BotoCoreError as exc:
        raise HearError(f"could not read the audio from S3: {type(exc).__name__}") from exc


def _fish_bytes_fn(settings):
    """hear_bytes(data, filename) -> raw, bound to the Fish settings (key checked now, ConfigError if missing)."""
    from . import hear_fish

    key = settings.require_fish_key()

    def hear_bytes(data: bytes, filename: str) -> dict:
        return hear_fish.transcribe_bytes(data, filename=filename, api_key=key,
                                          language=settings.fish_asr_language,
                                          model=settings.fish_asr_model,
                                          timeout=settings.fish_timeout_seconds)
    return hear_bytes


def _default_hear(get_s3):
    """hear_fn(audio, recipe_id) -> raw dict for the configured HEAR_PROVIDER.

    Cases:
    - transcribe -> agent.hear.transcribe (Transcribe reads the audio from S3 itself)
    - fish_audio -> read the audio bytes from S3 (get_s3() called lazily), send them to Fish
    - fish_audio without FISH_AUDIO_API_KEY -> ConfigError (setup error, propagates)
    """
    settings = config.load()
    if settings.hear_provider == "transcribe":
        return importlib.import_module(f"{__package__}.hear").transcribe
    hear_bytes = _fish_bytes_fn(settings)

    def fish(audio: AudioRef, recipe_id: str) -> dict:
        return hear_bytes(_read_audio(get_s3(), audio), audio.key.rsplit("/", 1)[-1])
    return fish


def _default_prepare():
    return importlib.import_module(f"{__package__}.prepare").prepare


def _default_s3_client():
    import boto3  # lazy: no AWS needed to import this module

    return boto3.client("s3", region_name=config.load().aws_region)


def _put_json(s3, bucket: str, key: str, body: str) -> None:
    s3.put_object(Bucket=bucket, Key=key, Body=body.encode("utf-8"), ContentType="application/json")


def _failed(reason: str, detail: str) -> PipelineResult:
    return PipelineResult(ok=False, failure_reason=reason, failure_detail=detail)


def build_recipe(audio: AudioRef, recipe_id: str, *, hear_fn=None, prepare_fn=None,
                 call_model=None, s3_client=None) -> PipelineResult:
    """Full pipeline: hear -> prepare -> extract -> check, then write the recipe file to S3 (§5).

    Injection points (tests pass fakes; None uses the real thing, resolved lazily):
    - hear_fn(audio, recipe_id) -> raw Transcribe-shaped dict; default by HEAR_PROVIDER: fish_audio
      (audio bytes read from S3, sent to Fish) or transcribe (agent.hear.transcribe)
    - prepare_fn(raw) -> list[Segment]; default agent.prepare.prepare
    - call_model: passed to build_recipe_from_segments
    - s3_client: put_object(Bucket, Key, Body, ContentType) and get_object (Fish); default boto3 s3 client

    Writes (same bucket as the audio):
    - recipes/{user_id}/{recipe_id}.json: the recipe file, only on success (§8: never on failure)
    - transcripts/{user_id}/{recipe_id}/segments.json: debug copy of the segments (§5), written
      right after prepare so it exists for failed runs too. Best effort: an S3 error writing it is
      logged at WARNING and the pipeline goes on (the backend ignores that prefix).

    Cases:
    - key not audio/<user_id>/<recipe_id>.<ext> -> ValueError, before any hear call
    - recipe_id argument differs from the one in the key (incl. blank) -> ValueError, before any hear call
    - hear raises hear.HearError (Transcribe or Fish failure, audio unreadable in S3) -> ok=False
      transcription_failed, detail = its .detail
    - FISH_AUDIO_API_KEY missing (fish_audio) -> ConfigError propagates (setup error, not a §8 code)
    - prepare raises ValueError (malformed Transcribe result) -> ok=False transcription_failed
    - fewer than 20 main words -> ok=False no_speech
    - model says no cooking instructions -> ok=False not_a_recipe
    - model output invalid twice -> ok=False model_output_invalid
    - any other exception (hear/prepare/model bug, missing credentials) -> propagates
    - debug segments write fails with an S3 error -> WARNING, pipeline continues
    - recipe write fails -> propagates (no §8 code fits; the Lambda fails and is visible)
    - success with 0 questions -> ok=True, question_count=0 (backend sets FINAL)
    - success with N questions -> ok=True, recipe_key, question_count=N

    Logging (§12): one INFO line per step, `recipe=<id> step=<hear|prepare|write> outcome=<ok|reason>
    duration=<s>` (extract and check log their own lines). No transcript text or failure detail at INFO.
    """
    user_id, key_recipe_id = parse_audio_key(audio.key)
    if recipe_id != key_recipe_id:
        raise ValueError(f"recipe_id {recipe_id!r} does not match the audio key {audio.key!r}")
    s3_holder: list = []

    def get_s3():
        if not s3_holder:
            s3_holder.append(s3_client or _default_s3_client())
        return s3_holder[0]

    hear_fn = hear_fn or _default_hear(get_s3)
    prepare_fn = prepare_fn or _default_prepare()
    hear_errors = _transcription_errors()

    t0 = time.monotonic()
    try:
        raw = hear_fn(audio, recipe_id)
    except hear_errors as exc:
        log.info("recipe=%s step=hear outcome=transcription_failed duration=%.2fs", recipe_id, time.monotonic() - t0)
        return _failed("transcription_failed", getattr(exc, "detail", None) or str(exc) or type(exc).__name__)
    log.info("recipe=%s step=hear outcome=ok duration=%.2fs", recipe_id, time.monotonic() - t0)

    t1 = time.monotonic()
    try:
        segments = prepare_fn(raw)
    except ValueError as exc:
        log.info("recipe=%s step=prepare outcome=transcription_failed duration=%.3fs", recipe_id, time.monotonic() - t1)
        return _failed("transcription_failed", f"could not read the transcript: {type(exc).__name__}")
    log.info("recipe=%s step=prepare outcome=ok duration=%.3fs", recipe_id, time.monotonic() - t1)

    s3 = get_s3()
    _write_debug_segments(s3, audio.bucket, f"transcripts/{user_id}/{recipe_id}/segments.json", segments, recipe_id)

    try:
        recipe = build_recipe_from_segments(segments, recipe_id, call_model=call_model)
    except PipelineFailure as exc:
        return _failed(exc.reason, exc.detail)

    recipe_key = f"recipes/{user_id}/{recipe_id}.json"
    t2 = time.monotonic()
    _put_json(s3, audio.bucket, recipe_key, recipe.model_dump_json(indent=2))
    log.info("recipe=%s step=write outcome=ok duration=%.3fs", recipe_id, time.monotonic() - t2)
    return PipelineResult(ok=True, recipe_key=recipe_key, question_count=len(recipe.questions))


def transcribe_for_eval(audio: AudioRef, recipe_id: str, *, hear_fn=None,
                        prepare_fn=None) -> tuple[dict, list[Segment]]:
    """Steps 1 and 2 only (hear -> prepare), for the hearing eval (evals/hearing/run.py).

    No model call and no writes of our own (Transcribe itself writes its output under
    transcripts/{user_id}/{recipe_id}/ in the audio's bucket, as in build_recipe). Unlike
    build_recipe, failures are raised, not mapped to a PipelineResult: the eval records them.
    The language mode comes from TRANSCRIBE_LANGUAGE_MODE at call time (config.load()).

    Injection points: hear_fn(audio, recipe_id) -> raw dict (default agent.hear.transcribe);
    prepare_fn(raw) -> list[Segment] (default agent.prepare.prepare).

    Cases:
    - key not audio/<user_id>/<recipe_id>.<ext> -> ValueError, before any hear call
    - recipe_id argument differs from the one in the key (incl. blank) -> ValueError, before any hear call
    - hear raises (HearError, ConfigError, a bug) -> propagates unchanged
    - prepare raises ValueError (malformed Transcribe result) -> propagates
    - silence (prepare gives []) -> (raw, []); no no_speech check here, that is step 3's rule
    - success -> (raw dict exactly as hear returned it, segments)
    """
    _user_id, key_recipe_id = parse_audio_key(audio.key)
    if recipe_id != key_recipe_id:
        raise ValueError(f"recipe_id {recipe_id!r} does not match the audio key {audio.key!r}")
    hear_fn = hear_fn or _default_hear(_default_s3_client)
    prepare_fn = prepare_fn or _default_prepare()
    raw = hear_fn(audio, recipe_id)
    return raw, prepare_fn(raw)


def transcribe_file_for_eval(path, recipe_id: str, *, hear_bytes_fn=None,
                             prepare_fn=None) -> tuple[dict, list[Segment]]:
    """Hear + prepare on a LOCAL audio file with Fish Audio (evals/hearing/run.py; no S3, no AWS).

    Settings from agent.config (FISH_AUDIO_API_KEY, FISH_ASR_LANGUAGE, FISH_ASR_MODEL,
    FISH_TIMEOUT_SECONDS); the caller loads .env first. Failures are raised for the eval to record.

    Injection points: hear_bytes_fn(data, filename) -> raw dict (default: Fish with the settings);
    prepare_fn(raw) -> list[Segment] (default agent.prepare.prepare).

    Cases:
    - blank recipe_id -> ValueError, before reading the file (it labels logs and eval runs)
    - file missing or unreadable -> OSError propagates, no request
    - FISH_AUDIO_API_KEY missing (default hear) -> ConfigError, no request
    - Fish failure -> hear.HearError propagates
    - prepare raises ValueError -> propagates
    - success -> (raw dict as Fish's adapter returned it, segments)
    """
    from pathlib import Path

    if not recipe_id or not recipe_id.strip():
        raise ValueError("recipe_id must be a non-empty string")
    path = Path(path)
    hear_bytes_fn = hear_bytes_fn or _fish_bytes_fn(config.load())
    prepare_fn = prepare_fn or _default_prepare()
    t0 = time.monotonic()
    raw = hear_bytes_fn(path.read_bytes(), path.name)
    log.debug("recipe=%s step=hear provider=fish_audio duration=%.2fs", recipe_id, time.monotonic() - t0)
    return raw, prepare_fn(raw)


def _write_debug_segments(s3, bucket: str, key: str, segments: list[Segment], recipe_id: str) -> None:
    """Best-effort debug copy. Cases: written -> nothing logged; S3/botocore error -> WARNING, no raise;
    any other exception (a bug, e.g. unserialisable segments) -> propagates."""
    from botocore.exceptions import BotoCoreError, ClientError

    body = json.dumps([s.model_dump() for s in segments], ensure_ascii=False)
    try:
        _put_json(s3, bucket, key, body)
    except (BotoCoreError, ClientError) as exc:
        log.warning("recipe=%s debug segments not written: %s", recipe_id, type(exc).__name__)
