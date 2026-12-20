"""Step 1, hear: run one Amazon Transcribe batch job on the audio and return its result JSON.

Spec: context/extraction-pipeline.md §2-§3 (step 1), §5 (working files), §6 (waits inside one
Lambda invocation), §8 (transcription_failed), §12 (no retries, one log line).

AWS facts this module relies on (looked up 2026-12-18):
- botocore 1.45 service model `botocore/data/transcribe/2017-10-26/service-2.json.gz`:
  StartTranscriptionJob(TranscriptionJobName [0-9a-zA-Z._-]{1,200}, Media.MediaFileUri,
  MediaFormat in mp3|mp4|wav|flac|ogg|amr|webm|m4a, exactly one of LanguageCode /
  IdentifyLanguage / IdentifyMultipleLanguages (+ optional LanguageOptions), OutputBucketName,
  OutputKey (full object key when it ends in .json), Settings.ShowSpeakerLabels needs
  Settings.MaxSpeakerLabels 2..30). A name already used in the account -> ConflictException.
  GetTranscriptionJob -> TranscriptionJob.TranscriptionJobStatus QUEUED | IN_PROGRESS |
  COMPLETED | FAILED, FailureReason when FAILED.
- https://docs.aws.amazon.com/transcribe/latest/dg/lang-id-batch.html: hi-IN and en-IN are both in
  the multi-language identification list; LanguageOptions needs at least two codes; batch
  language identification "in combination with any other Amazon Transcribe feature".
- https://docs.aws.amazon.com/transcribe/latest/dg/how-input.html: batch formats
  AMR, FLAC, M4A, MP3, MP4, Ogg, WebM, WAV.
The result is read back from our own bucket with S3 GetObject (OutputBucketName is set, so the
transcript is not in a service-managed bucket with an expiring URI).

boto3 is imported lazily, so importing this module needs no credentials or network.
"""

from __future__ import annotations

import json
import logging
import re
import time

from botocore.exceptions import BotoCoreError, ClientError

from . import config
from .schema import AudioRef

log = logging.getLogger(__name__)

JOB_PREFIX = "andaaz-se-"
_JOB_NAME = re.compile(r"[0-9a-zA-Z._-]{1,200}")
MEDIA_FORMATS = {"m4a": "m4a", "mp4": "mp4", "wav": "wav", "mp3": "mp3", "flac": "flac",
                 "ogg": "ogg", "webm": "webm", "amr": "amr"}


class HearError(Exception):
    """Transcription failed or timed out. contracts maps it to §8 `transcription_failed`.

    Cases: .detail is the short human-readable reason; str() is the same text.
    """

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


def parse_audio_key(key: str) -> tuple[str, str, str]:
    """Split `audio/{user_id}/{recipe_id}.{ext}` into (user_id, recipe_id, ext).

    The one parser of audio keys; contracts.parse_audio_key wraps it (hear cannot import contracts).

    Cases:
    - `audio/u1/r1.m4a` -> ("u1", "r1", "m4a"); `audio/u1/r.1.wav` -> ("u1", "r.1", "wav")
    - wrong prefix, too few or too many path parts -> ValueError
    - empty user_id, recipe_id or extension, or surrounding whitespace in one -> ValueError
    A bad key is a programming error (the backend builds the key and contracts checks it first),
    so it is ValueError, not HearError.
    """
    parts = key.split("/")
    if len(parts) == 3 and parts[0] == "audio":
        recipe_id, dot, ext = parts[2].rpartition(".")
        values = (parts[1], recipe_id, ext)
        if dot and all(v and v == v.strip() for v in values):
            return values
    raise ValueError(f"audio key must look like audio/<user_id>/<recipe_id>.<ext>, got {key!r}")


def media_format(ext: str) -> str:
    """Transcribe MediaFormat for a file extension.

    Cases: one of m4a/mp4/wav/mp3/flac/ogg/webm/amr in any letter case -> that format;
    anything else -> HearError (the user uploaded audio Transcribe cannot read: an expected failure).
    """
    fmt = MEDIA_FORMATS.get(ext.lower())
    if fmt is None:
        raise HearError(f"unsupported audio format {ext!r}; Transcribe accepts {', '.join(sorted(MEDIA_FORMATS))}")
    return fmt


def job_name(recipe_id: str) -> str:
    """Deterministic Transcribe job name, so a repeated S3 event finds the same job.

    Cases:
    - recipe_id of [0-9a-zA-Z._-] -> "andaaz-se-<recipe_id>"
    - any other character, or a name over 200 chars -> ValueError (recipe ids are backend-made;
      rewriting them could make two recipes share a job)
    """
    name = JOB_PREFIX + recipe_id
    if not _JOB_NAME.fullmatch(name):
        raise ValueError(f"recipe_id {recipe_id!r} cannot form a Transcribe job name ([0-9a-zA-Z._-], max 200)")
    return name


def language_params(mode: str) -> dict:
    """StartTranscriptionJob language parameters for a TRANSCRIBE_LANGUAGE_MODE value.

    Cases:
    - "multi" -> IdentifyMultipleLanguages=True + LanguageOptions [hi-IN, en-IN]
    - "identify" -> IdentifyLanguage=True + LanguageOptions [hi-IN, en-IN]
    - "hi-IN" or "en-IN" -> LanguageCode=<mode>
    - anything else -> ValueError (config.load already rejects it)
    """
    options = list(config.TRANSCRIBE_LANGUAGE_OPTIONS)
    if mode == "multi":
        return {"IdentifyMultipleLanguages": True, "LanguageOptions": options}
    if mode == "identify":
        return {"IdentifyLanguage": True, "LanguageOptions": options}
    if mode in config.TRANSCRIBE_LANGUAGE_OPTIONS:
        return {"LanguageCode": mode}
    raise ValueError(f"unknown Transcribe language mode {mode!r}")


def _client(name: str, region: str | None):
    import boto3  # lazy: no AWS needed to import this module

    return boto3.client(name, region_name=region)


def _aws_detail(action: str, exc: Exception) -> str:
    if isinstance(exc, ClientError):
        err = exc.response.get("Error", {})
        return f"{action} failed: {err.get('Code', 'ClientError')}: {err.get('Message', '')}".rstrip(": ")
    return f"{action} failed: {type(exc).__name__}"


def _is_conflict(exc: ClientError) -> bool:
    return exc.response.get("Error", {}).get("Code") == "ConflictException"


def transcribe(audio: AudioRef, recipe_id: str, *, transcribe_client=None, s3_client=None,
               sleep=time.sleep, clock=time.monotonic) -> dict:
    """Start (or rejoin) the Transcribe job for this recording, wait for it, return the result JSON.

    Writes `transcripts/{user_id}/{recipe_id}/transcribe.json` in the audio's bucket (Transcribe
    writes it; we read it back with S3 GetObject). The returned dict is Transcribe's own output,
    unchanged (word timestamps, confidences and speaker labels kept for prepare.py).

    Request: job name `andaaz-se-<recipe_id>`, Media.MediaFileUri `s3://<bucket>/<key>`,
    MediaFormat from the key extension, language per TRANSCRIBE_LANGUAGE_MODE, ShowSpeakerLabels
    with MaxSpeakerLabels=TRANSCRIBE_MAX_SPEAKERS, OutputBucketName=<bucket>, OutputKey above.

    Cases:
    - key not audio/<user_id>/<recipe_id>.<ext> -> ValueError, no AWS call
    - recipe_id differs from the key's -> ValueError, no AWS call
    - recipe_id not usable in a job name -> ValueError, no AWS call
    - extension not a Transcribe batch format -> HearError, no AWS call
    - bad TRANSCRIBE_* setting -> config.ConfigError, no AWS call
    - start succeeds -> poll GetTranscriptionJob every TRANSCRIBE_POLL_SECONDS
    - start says ConflictException (job name exists: S3 delivered the event twice, or a rerun
      within Transcribe's 90-day job history) -> rejoin that job and poll it, never start another
        - existing job is for different media -> HearError (name clash; we will not read its output)
        - existing job already COMPLETED -> its result is read at once, no sleep
        - existing job FAILED -> HearError with its reason (no restart: no retries, §12)
    - start fails with any other AWS error (ClientError / BotoCoreError) -> HearError
    - QUEUED or IN_PROGRESS -> sleep, poll again
    - COMPLETED -> GetObject the output key, return the parsed JSON
    - FAILED -> HearError with FailureReason (or "no reason given")
    - any other status -> HearError
    - still not done when TRANSCRIBE_TIMEOUT_SECONDS have passed since the call began -> HearError;
      the job is left running (its output lands in the transcripts/ prefix, which is harmless)
    - GetTranscriptionJob or GetObject AWS error -> HearError (no retry)
    - result object not valid JSON or not a JSON object -> HearError
    Clients are built from config (AWS_REGION) only when not injected.
    Logging (§12): one INFO line `recipe=<id> step=hear outcome=<ok|transcription_failed|error> duration=<s>`;
    no transcript text, no failure detail at INFO.
    """
    started = clock()
    outcome = "error"  # ValueError / ConfigError / a bug
    try:
        result = _transcribe(audio, recipe_id, transcribe_client, s3_client, sleep, clock, started)
        outcome = "ok"
        return result
    except HearError:
        outcome = "transcription_failed"
        raise
    finally:
        # DEBUG: contracts.build_recipe writes the one INFO line per step (spec §12)
        log.debug("recipe=%s step=hear outcome=%s duration=%.2fs", recipe_id, outcome, clock() - started)


def _transcribe(audio: AudioRef, recipe_id: str, transcribe_client, s3_client, sleep, clock, started) -> dict:
    user_id, key_recipe_id, ext = parse_audio_key(audio.key)
    if recipe_id != key_recipe_id:
        raise ValueError(f"recipe_id {recipe_id!r} does not match the audio key {audio.key!r}")
    name = job_name(recipe_id)
    fmt = media_format(ext)
    settings = config.load()
    media_uri = f"s3://{audio.bucket}/{audio.key}"
    output_key = f"transcripts/{user_id}/{recipe_id}/transcribe.json"

    tc = transcribe_client or _client("transcribe", settings.aws_region)
    request = {
        "TranscriptionJobName": name,
        "Media": {"MediaFileUri": media_uri},
        "MediaFormat": fmt,
        **language_params(settings.transcribe_language_mode),
        "Settings": {"ShowSpeakerLabels": True, "MaxSpeakerLabels": settings.transcribe_max_speakers},
        "OutputBucketName": audio.bucket,
        "OutputKey": output_key,
    }
    try:
        tc.start_transcription_job(**request)
    except ClientError as exc:
        if not _is_conflict(exc):
            raise HearError(_aws_detail("StartTranscriptionJob", exc)) from exc
        log.debug("recipe=%s transcribe job %s exists; rejoining it", recipe_id, name)
    except BotoCoreError as exc:
        raise HearError(_aws_detail("StartTranscriptionJob", exc)) from exc

    while True:
        try:
            job = tc.get_transcription_job(TranscriptionJobName=name)["TranscriptionJob"]
        except (ClientError, BotoCoreError) as exc:
            raise HearError(_aws_detail("GetTranscriptionJob", exc)) from exc
        existing_uri = job.get("Media", {}).get("MediaFileUri")
        if existing_uri is not None and existing_uri != media_uri:
            raise HearError(f"Transcribe job {name} belongs to other media")
        status = job.get("TranscriptionJobStatus")
        if status == "COMPLETED":
            break
        if status == "FAILED":
            raise HearError(f"Transcribe job failed: {job.get('FailureReason') or 'no reason given'}")
        if status not in ("QUEUED", "IN_PROGRESS"):
            raise HearError(f"Transcribe job in unexpected status {status!r}")
        remaining = settings.transcribe_timeout_seconds - (clock() - started)
        if remaining <= 0:
            raise HearError(f"Transcribe job not finished after {settings.transcribe_timeout_seconds:g}s (status {status})")
        sleep(min(settings.transcribe_poll_seconds, remaining))

    s3 = s3_client or _client("s3", settings.aws_region)
    try:
        body = s3.get_object(Bucket=audio.bucket, Key=output_key)["Body"].read()
    except (ClientError, BotoCoreError) as exc:
        raise HearError(_aws_detail("reading the transcript", exc)) from exc
    try:
        result = json.loads(body)
    except ValueError as exc:
        raise HearError("Transcribe result is not valid JSON") from exc
    if not isinstance(result, dict):
        raise HearError("Transcribe result is not a JSON object")
    return result
