"""Step 1, hear (Fish Audio variant): send the audio to Fish Audio's speech-to-text API in one
request and return a Transcribe-shaped raw result, so prepare.prepare works unchanged.

Spec: context/extraction-pipeline.md §3 (step 1), §8 (transcription_failed), §12 (no retries,
one log line, no transcript text in logs).

Fish Audio facts this module relies on (looked up 2026-12-19):
- https://docs.fish.audio/api-reference/endpoint/openapi-v1/speech-to-text
  POST https://api.fish.audio/v1/asr (beta), synchronous, one file per request.
  Auth `Authorization: Bearer <key>`. Model chosen by a `model` HTTP header: transcribe-2-pro
  (recommended), transcribe-1-pro, transcribe-1 (deprecated; retiring 2026-12-31). A missing or
  inexact header is served and billed as transcribe-1 without an error.
  Body multipart/form-data (or msgpack; JSON with base64 audio is rejected). Fields: `audio`
  (file, format detected from contents), `language` (optional hint; ISO 639-1 such as "hi"),
  `ignore_timestamps` (default true; false gives `segments` and `speaker_turns`),
  `tag_audio_events` (default true; false drops cues like [laughter]), `diarize` auto|true|false.
  Each field at most once. 200 response: `text` (full transcript, Pro models put inline
  `<|speaker:N|>` markers in it), `duration` (seconds), `segments` [{text, start, end}] word-level
  timing (one word per segment, no punctuation, may be normalised), `speaker_turns`
  [{speaker "speaker:N", text (with punctuation), start, end}], `language`, `language_code`,
  `request_id`. No confidence scores are documented.
  Limits: Pro models up to 60 min per request (400 audio_too_long), ~55 MiB for an hour of
  128 kbps MP3 (413 when too large); processing can take minutes (docs suggest ~15 min client
  timeout). Formats: WAV, MP3, AAC (M4A/MP4), FLAC, Ogg, WebM, MOV; not AMR/AIFF/CAF/WMA.
  Errors: 400 invalid_request|invalid_parameter|invalid_audio|audio_too_long|audio_too_short,
  401 bad key, 402 insufficient credit, 413, 415, 429 concurrency, 5xx. Errors are not billed.
- https://docs.fish.audio/features/speech-to-text.md: Hindi is a supported language; without a
  hint the language is auto-detected; mixed-language recordings are not specially handled.
- https://docs.fish.audio/developer-guide/models-pricing/pricing-and-rate-limits: ASR is paid
  per audio hour (transcribe-2-pro $0.06 until 2026-12-31, $0.16 from 2027-01-01); no free ASR
  allowance is listed.

Only the standard library is used; no network on import.
"""

from __future__ import annotations

import json
import logging
import re
import socket
import time
import unicodedata
import urllib.error
import urllib.request
import uuid

from .hear import HearError

log = logging.getLogger(__name__)

ASR_URL = "https://api.fish.audio/v1/asr"
# Fallback only: contracts passes config.Settings.fish_asr_model (FISH_ASR_MODEL) explicitly.
DEFAULT_MODEL = "transcribe-2-pro"

_SPEAKER_MARKER = re.compile(r"<\|speaker:(\d+)\|>")
_AUDIO_EVENT = re.compile(r"\[[^\]]*\]")
_LOOKAHEAD = 3  # how many transcript tokens ahead a timed word may be matched
_MAX_PIECES = 8  # most segments one transcript word may be split into


# --------------------------------------------------------------------------- HTTP


def _encode_multipart(fields: list[tuple[str, str]], file_field: str, filename: str,
                      content: bytes) -> tuple[bytes, str]:
    """Encode text fields and one file as multipart/form-data.

    Cases:
    - any number of text fields (zero, one, many), each sent once, in order -> one part each
    - the file part last, with filename and application/octet-stream (Fish detects the format)
    - quotes / CR / LF in the filename -> replaced, so the header cannot be broken
    Returns (body, content_type header value with the boundary).
    """
    boundary = "andaazse" + uuid.uuid4().hex
    safe_name = re.sub(r'["\r\n\\]', "_", filename) or "audio"
    out = bytearray()
    for name, value in fields:
        out += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n".encode()
        out += value.encode("utf-8") + b"\r\n"
    out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; "
            f"filename=\"{safe_name}\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode("utf-8")
    out += content + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


def _urllib_post(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, bytes]:
    """Default transport: one POST with urllib.

    Cases:
    - any HTTP status (2xx or an HTTPError 4xx/5xx) -> (status, response bytes)
    - timeout, DNS failure, refused connection -> the exception propagates (caller maps it)
    """
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (fixed https URL)
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read() or b""


def _error_detail(status: int, body: bytes) -> str:
    """Short HearError text for a non-2xx response; never includes a transcript.

    Cases:
    - JSON body with `code` (Pro models) -> "Fish ASR HTTP 400 invalid_audio"
    - JSON body without `code` (platform errors) or non-JSON body -> "Fish ASR HTTP 401"
    - 401 / 402 / 429 -> a hint appended (bad key / no credit / concurrency limit)
    """
    code = None
    try:
        parsed = json.loads(body)
        if isinstance(parsed, dict) and isinstance(parsed.get("code"), str):
            code = parsed["code"][:60]
    except ValueError:
        pass
    detail = f"Fish ASR HTTP {status}" + (f" {code}" if code else "")
    hint = {401: "missing or invalid API key", 402: "insufficient credit",
            429: "concurrency limit reached"}.get(status)
    return f"{detail} ({hint})" if hint else detail


# --------------------------------------------------------------------------- conversion


def _is_punct(ch: str) -> bool:
    return unicodedata.category(ch).startswith("P")


def _split_token(token: str) -> tuple[str, str]:
    """Split a transcript token into (word, trailing punctuation); leading punctuation dropped.

    Cases:
    - "pani?" -> ("pani", "?"); "अदरक।" -> ("अदरक", "।"); "don't," -> ("don't", ",")
    - "..." (punctuation only) -> ("", "...")
    - "word" -> ("word", "")
    - Devanagari vowel signs are marks (category M), not punctuation -> kept in the word
    """
    end = len(token)
    while end > 0 and _is_punct(token[end - 1]):
        end -= 1
    start = 0
    while start < end and _is_punct(token[start]):
        start += 1
    return token[start:end], token[end:]


def _norm(word: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFC", word).casefold() if not _is_punct(ch))


def _clean(text: str) -> str:
    """Remove speaker markers and audio-event cues from Fish text.

    Cases: "<|speaker:0|> Hi [laughter] there" -> " Hi  there" (callers split on whitespace)
    """
    return _AUDIO_EVENT.sub(" ", _SPEAKER_MARKER.sub(" ", text))


def _number(value: object, what: str) -> float:
    """A JSON number from the response.

    Cases: int/float >= 0 -> float; bool, string, None, negative, NaN -> HearError
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not value >= 0:
        raise HearError(f"Fish ASR response has a bad {what}")
    return float(value)


def _fmt(t: float) -> str:
    return f"{t:.3f}"


def _word_item(content: str, start: float, end: float, speaker: str | None) -> dict:
    item = {"type": "pronunciation", "start_time": _fmt(start), "end_time": _fmt(end),
            # Fish gives no confidence: omitted, prepare treats it as unknown (never low).
            "alternatives": [{"content": content}]}
    if speaker is not None:
        item["speaker_label"] = speaker
    return item


def _punct_item(content: str, speaker: str | None) -> dict:
    item = {"type": "punctuation", "alternatives": [{"content": content}]}
    if speaker is not None:
        item["speaker_label"] = speaker
    return item


def _turns(payload: dict) -> list[tuple[str, float, float, str]]:
    """Parsed speaker_turns as (label, start, end, text), label "spk_N".

    Cases:
    - missing / null / empty -> []
    - not a list, a turn not an object, bad times, end < start, text not a string -> HearError
    - speaker "speaker:3" -> "spk_3"; any other speaker string -> used as is; missing -> "spk_0"
    """
    raw = payload.get("speaker_turns")
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise HearError("Fish ASR response has bad speaker_turns")
    turns = []
    for t in raw:
        if not isinstance(t, dict) or not isinstance(t.get("text", ""), str):
            raise HearError("Fish ASR response has a bad speaker turn")
        start, end = _number(t.get("start"), "turn start"), _number(t.get("end"), "turn end")
        if end < start:
            raise HearError("Fish ASR response has a turn ending before it starts")
        speaker = str(t.get("speaker") or "speaker:0")
        label = "spk_" + speaker.split(":", 1)[1] if speaker.startswith("speaker:") else speaker
        turns.append((label, start, end, t.get("text", "")))
    return turns


def _speaker_at(turns: list[tuple[str, float, float, str]], start: float, end: float) -> str | None:
    """Speaker of the turn containing the word's midpoint, else the nearest turn.

    Cases: no turns -> None; midpoint inside a turn -> that turn; between turns -> nearest edge
    """
    if not turns:
        return None
    mid = (start + end) / 2
    for label, ts, te, _ in turns:
        if ts <= mid <= te:
            return label
    return min(turns, key=lambda t: min(abs(mid - t[1]), abs(mid - t[2])))[0]


def _skeleton(word: str) -> str:
    """Letters and digits only: NFD, casefolded, without marks (category M) or punctuation (P).

    Fish's word-level segments drop Devanagari vowel signs and split words where they were
    ("बनाना" -> "बन", "न"), while its transcript text keeps them. Skeletons compare the two.

    Cases: "बनाना," -> "बनन"; "अंडे" -> "अड"; "3.5" -> "35"; "Bowl" -> "bowl"; "..." -> ""
    """
    return "".join(ch for ch in unicodedata.normalize("NFD", word).casefold()
                   if not unicodedata.category(ch)[0] in "MPZ")


def _parse_segments(segments: list) -> list[tuple[str, float, float, str]]:
    """Fish segments as (text, start, end, skeleton); blank ones skipped.

    Cases: not an object, text not a string, bad / negative times, end < start -> HearError
    """
    out = []
    for seg in segments:
        if not isinstance(seg, dict) or not isinstance(seg.get("text"), str):
            raise HearError("Fish ASR response has a bad segment")
        start, end = _number(seg.get("start"), "segment start"), _number(seg.get("end"), "segment end")
        if end < start:
            raise HearError("Fish ASR response has a segment ending before it starts")
        word = seg["text"].strip()
        if word:
            out.append((word, start, end, _skeleton(word)))
    return out


def _pieces_for(segs: list, i: int, target: str) -> int | None:
    """Index j such that segs[i..j] skeletons concatenate to exactly `target`, else None.

    Cases: one segment equal -> i; "बन"+"न" for "बनन" -> i+1; overshoot / mismatch / empty target -> None
    """
    if not target:
        return None
    acc = ""
    for j in range(i, min(i + _MAX_PIECES, len(segs))):
        acc += segs[j][3]
        if acc == target:
            return j
        if not target.startswith(acc):
            return None
    return None


def _from_segments(segments: list, turns: list, text: str) -> list[dict]:
    """Items from Fish's word-level segments (exact timing), word text from the transcript.

    Fish's segments can lose characters (Devanagari vowel signs, "3.5" -> "35") and split one word
    into pieces; its transcript (turn texts, or `text` without markers) is exact. Each transcript
    word (looking up to _LOOKAHEAD words ahead) is matched to the run of segments whose skeletons
    concatenate to its skeleton (_skeleton); the item takes the transcript word's text, the first
    piece's start and the last piece's end, followed by the word's trailing punctuation.

    Cases:
    - segment not an object, text not a string, bad / negative times, end < start -> HearError
    - segment with blank text -> skipped
    - "बन" + "न" (0.3-0.5, 0.5-0.7) for transcript "बनाना," -> one word "बनाना" 0.3-0.7, then ","
    - "35" for transcript "3.5" -> word "3.5"
    - segment matching no transcript word nearby -> kept as Fish gave it, no punctuation
    - transcript words never matched (Fish skipped them) -> dropped (they have no timing)
    - speaker_turns present -> each word gets the speaker of the turn containing its midpoint;
      absent -> no speaker_label
    """
    source = " ".join(t[3] for t in turns) if turns else text
    tokens = [(w, p, _skeleton(w)) for w, p in (_split_token(tok) for tok in _clean(source).split()) if w]
    segs = _parse_segments(segments)
    pos, i = 0, 0
    items: list[dict] = []
    while i < len(segs):
        match = None
        for k in range(pos, min(pos + _LOOKAHEAD, len(tokens))):
            j = _pieces_for(segs, i, tokens[k][2])
            if j is not None:
                match = (k, j)
                break
        if match is None:
            word, start, end, _ = segs[i]
            items.append(_word_item(word, start, end, _speaker_at(turns, start, end)))
            i += 1
            continue
        k, j = match
        start, end = segs[i][1], segs[j][2]
        speaker = _speaker_at(turns, start, end)
        items.append(_word_item(tokens[k][0], start, end, speaker))
        if tokens[k][1]:
            items.append(_punct_item(tokens[k][1], speaker))
        pos, i = k + 1, j + 1
    return items


def _spread(text: str, start: float, end: float, speaker: str | None) -> list[dict]:
    """Items for a stretch of text with only start/end known: words spread evenly.

    Cases:
    - no words (blank, only markers / cues) -> []
    - n words -> n equal slots in [start, end], each word followed by its trailing punctuation
    - punctuation-only token -> attached after the previous word (dropped if first)
    - start == end -> every word gets zero length at that time
    """
    tokens = [_split_token(tok) for tok in _clean(text).split()]
    words = sum(1 for w, _ in tokens if w)
    if not words:
        return []
    step = (end - start) / words
    items: list[dict] = []
    i = 0
    for w, p in tokens:
        if w:
            items.append(_word_item(w, start + i * step, start + (i + 1) * step, speaker))
            i += 1
        if p and items:
            items.append(_punct_item(p, speaker))
    return items


def to_transcribe_shape(payload: object, *, model: str = DEFAULT_MODEL) -> dict:
    """Convert a Fish ASR 200 response to the Transcribe-shaped raw dict prepare consumes.

    Output: {"status": "COMPLETED", "source": "fish_audio", "model", "word_timing": "exact" |
    "estimated" | "none", "speakers": "diarized" | "none", "duration", "language_code",
    "results": {"transcripts": [{"transcript"}], "items": [...]}}.

    Cases:
    - payload not a JSON object, `text` not a string, `segments` not a list -> HearError
    - word-level `segments` present -> exact word times (word_timing "exact")
    - no segments but speaker_turns -> words spread evenly in each turn ("estimated")
    - no segments, no turns, but text -> words spread evenly over [0, duration] ("estimated");
      duration missing or bad -> HearError
    - empty transcript (no words anywhere) -> items [] (prepare returns [] -> no_speech),
      word_timing "none"
    - speaker_turns present -> speaker_label "spk_N" per word, speakers "diarized";
      absent -> no speaker_label (prepare: one speaker, all "main"), speakers "none"
    - no confidence from Fish -> omitted on every item
    - Devanagari / any script -> passed through unchanged
    """
    if not isinstance(payload, dict):
        raise HearError("Fish ASR response is not a JSON object")
    text = payload.get("text") or ""
    segments = payload.get("segments") or []
    if not isinstance(text, str):
        raise HearError("Fish ASR response has a bad text field")
    if not isinstance(segments, list):
        raise HearError("Fish ASR response has bad segments")
    turns = _turns(payload)

    if segments:
        items, timing = _from_segments(segments, turns, text), "exact"
    elif turns:
        items = [it for label, ts, te, t in turns for it in _spread(t, ts, te, label)]
        timing = "estimated"
    elif _clean(text).strip():
        duration = _number(payload.get("duration"), "duration")
        items, timing = _spread(text, 0.0, duration, None), "estimated"
    else:
        items, timing = [], "none"
    if not any(it["type"] == "pronunciation" for it in items):
        items, timing = [], "none"

    duration = payload.get("duration")
    return {
        "status": "COMPLETED",
        "source": "fish_audio",
        "model": model,
        "word_timing": timing,
        "speakers": "diarized" if turns else "none",
        "duration": duration if isinstance(duration, (int, float)) and not isinstance(duration, bool) else None,
        "language_code": payload.get("language_code"),
        "results": {"transcripts": [{"transcript": " ".join(_clean(text).split())}], "items": items},
    }


# --------------------------------------------------------------------------- entry point


def transcribe_bytes(audio: bytes, *, filename: str, api_key: str, language: str | None = None,
                     post=None, timeout: float = 300.0, model: str = DEFAULT_MODEL,
                     clock=time.monotonic) -> dict:
    """Transcribe one recording with Fish Audio ASR; return a Transcribe-shaped raw dict.

    One HTTP request, no retries (§12). Request: POST ASR_URL, headers Authorization Bearer,
    `model`, multipart fields language (only when given), ignore_timestamps=false (we need word
    times), tag_audio_events=false (no [laughter] cues in recipe text), diarize=true, then audio.
    `post(url, headers, body, timeout) -> (status, bytes)` is injectable for tests; the default
    uses urllib.

    Cases:
    - api_key missing / blank / not a string -> ValueError (setup error), no request
    - audio not bytes -> TypeError; audio empty -> HearError (nothing to hear), no request
    - language None or blank -> no language field (Fish auto-detects); "hi" -> sent as is
    - 2xx with a valid body -> to_transcribe_shape(...)
    - 4xx / 5xx (401 bad key, 402 no credit, 429 concurrency, 500 ...) -> HearError
      "Fish ASR HTTP <status> [code] (hint)"; no transcript text in the detail
    - timeout (socket.timeout / TimeoutError) -> HearError "timed out after <n>s"
    - network error (URLError / OSError) -> HearError with the exception type
    - 2xx body not UTF-8 JSON, or wrong shape -> HearError
    - empty transcript -> raw with no items
    Logging: one DEBUG line `step=hear provider=fish outcome=... duration=...`; never text.
    """
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("Fish Audio API key is missing (set it before transcribing)")
    if not isinstance(audio, (bytes, bytearray)):
        raise TypeError(f"audio must be bytes, got {type(audio).__name__}")
    started = clock()
    outcome = "error"
    try:
        if not audio:
            raise HearError("audio is empty")
        fields = []
        if language and language.strip():
            fields.append(("language", language.strip()))
        fields += [("ignore_timestamps", "false"), ("tag_audio_events", "false"), ("diarize", "true")]
        body, content_type = _encode_multipart(fields, "audio", filename, bytes(audio))
        headers = {"Authorization": f"Bearer {api_key.strip()}", "model": model,
                   "Content-Type": content_type, "Accept": "application/json"}
        send = post or _urllib_post
        try:
            status, resp = send(ASR_URL, headers, body, timeout)
        except (socket.timeout, TimeoutError) as exc:
            raise HearError(f"Fish ASR timed out after {timeout:g}s") from exc
        except (urllib.error.URLError, OSError) as exc:
            if isinstance(getattr(exc, "reason", None), TimeoutError):  # urllib wraps connect timeouts
                raise HearError(f"Fish ASR timed out after {timeout:g}s") from exc
            raise HearError(f"Fish ASR request failed: {type(exc).__name__}") from exc
        if not 200 <= status < 300:
            raise HearError(_error_detail(status, resp))
        try:
            payload = json.loads(resp.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, AttributeError) as exc:
            raise HearError("Fish ASR response is not valid JSON") from exc
        result = to_transcribe_shape(payload, model=model)
        outcome = "ok"
        return result
    except HearError:
        outcome = "transcription_failed"
        raise
    finally:
        log.debug("step=hear provider=fish outcome=%s duration=%.2fs", outcome, clock() - started)
