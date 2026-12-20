"""Step 2: prepare. Raw Amazon Transcribe batch result (dict) -> list[Segment]
(context/extraction-pipeline.md §3 step 2, §7).

Pure: imports only schema.py, no I/O, no logging, no network.

Input shape (Amazon Transcribe batch output with ShowSpeakerLabels, looked up 2026-12-18):
- https://docs.aws.amazon.com/transcribe/latest/dg/how-input.html#how-it-works-output
- https://docs.aws.amazon.com/transcribe/latest/dg/diarization-output-batch.html
- https://docs.aws.amazon.com/transcribe/latest/dg/lang-id-batch.html

    {"jobName": ..., "accountId": ..., "status": "COMPLETED",
     "results": {
        "transcripts": [{"transcript": "..."}],
        "speaker_labels": {"speakers": 2, "segments": [{"speaker_label", "start_time",
                           "end_time", "items": [{"speaker_label", "start_time", "end_time"}]}]},
        "items": [
          {"id": 0, "type": "pronunciation", "start_time": "4.87", "end_time": "5.02",
           "speaker_label": "spk_0", "alternatives": [{"confidence": "1.0", "content": "I've"}]},
          {"id": 7, "type": "punctuation", "speaker_label": "spk_0",
           "alternatives": [{"confidence": "0.0", "content": "."}]}],
        "audio_segments": [...],
        "language_codes": [{"language_code": "hi-IN", "duration_in_seconds": 5.3}]}}

Times and confidences are strings. Punctuation items have no times and always carry
confidence "0.0". Only `results.items` is read (plus `speaker_labels` as a fallback for
older outputs whose items carry no speaker_label); every other key is ignored.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .schema import Segment

_MAIN = "main"
_OTHER = "other"


@dataclass
class _Word:
    text: str
    start: float
    end: float
    speaker: str | None
    confidence: float | None


@dataclass
class _Group:
    speaker: str | None
    words: list[_Word] = field(default_factory=list)
    # rendered tokens: a word, possibly with punctuation glued on
    tokens: list[str] = field(default_factory=list)


def _to_float(value: object, what: str, index: int) -> float:
    """Parse a Transcribe number (a string in the documented output; a number is also fine).

    Cases:
    - "4.87" or 4.87 -> 4.87
    - None / missing -> ValueError naming the field and item
    - "abc", a bool, a list -> ValueError
    """
    if isinstance(value, bool) or value is None:
        raise ValueError(f"item {index}: {what} is missing or not a number: {value!r}")
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ValueError(f"item {index}: {what} is not a number: {value!r}") from None


def _results(raw: object) -> dict:
    """Return raw["results"], checking the shape.

    Cases:
    - raw not a dict -> ValueError
    - "status" present and not "COMPLETED" -> ValueError (job did not finish)
    - "results" missing or not a dict -> ValueError
    - "results.items" missing or not a list -> ValueError
    - unknown extra keys anywhere (e.g. "_note", "audio_segments", "language_codes") -> ignored
    """
    if not isinstance(raw, dict):
        raise ValueError(f"transcribe result must be a JSON object, got {type(raw).__name__}")
    status = raw.get("status")
    if status is not None and status != "COMPLETED":
        raise ValueError(f"transcribe result status is {status!r}, not 'COMPLETED'")
    results = raw.get("results")
    if not isinstance(results, dict):
        raise ValueError("transcribe result has no 'results' object")
    if not isinstance(results.get("items"), list):
        raise ValueError("transcribe result has no 'results.items' list")
    return results


def _fallback_speakers(results: dict) -> dict[tuple[str, str], str]:
    """Map (start_time, end_time) -> speaker_label from results.speaker_labels.segments,
    for outputs whose items carry no speaker_label (older Transcribe format).

    Cases:
    - no speaker_labels, or malformed parts -> {} / those parts skipped
    - normal diarized output -> one entry per timed word
    """
    mapping: dict[tuple[str, str], str] = {}
    labels = results.get("speaker_labels")
    if not isinstance(labels, dict):
        return mapping
    for seg in labels.get("segments") or []:
        if not isinstance(seg, dict):
            continue
        for it in seg.get("items") or []:
            if isinstance(it, dict) and it.get("speaker_label") is not None:
                key = (str(it.get("start_time")), str(it.get("end_time")))
                mapping[key] = it["speaker_label"]
    return mapping


def _alternative(item: dict, index: int) -> dict:
    """First alternative of an item.

    Cases:
    - alternatives missing, empty or not a list of objects -> ValueError
    - several alternatives -> the first (Transcribe's best guess)
    """
    alts = item.get("alternatives")
    if not isinstance(alts, list) or not alts or not isinstance(alts[0], dict):
        raise ValueError(f"item {index}: 'alternatives' is missing or empty")
    return alts[0]


def prepare(raw: dict, *, pause_seconds: float = 1.0, low_confidence: float = 0.6) -> list[Segment]:
    """Group Transcribe words into numbered segments (§3 step 2).

    A new segment starts when the speaker changes or the gap between one word's end and
    the next word's start is greater than `pause_seconds` (a gap of exactly
    `pause_seconds` does not split). The speaker with the most words is "main", every
    other speaker is "other". Words with confidence < `low_confidence` go into
    `low_confidence_words`.

    Cases:
    - raw not a dict, status not COMPLETED, no `results`, no `results.items` list
      -> ValueError with a clear message (contracts maps it to transcription_failed)
    - items == [] (silence) -> []
    - only punctuation items -> []
    - item not an object -> ValueError
    - item type other than pronunciation/punctuation -> skipped (forward compatible)
    - pronunciation without start_time/end_time, or with non-numeric times -> ValueError
    - end_time < start_time, or negative time -> ValueError (Segment would reject it too)
    - alternatives missing/empty -> ValueError
    - pronunciation with empty content -> skipped
    - speaker labels on items (current format) -> used
    - no speaker_label on items but results.speaker_labels present (older format)
      -> labels looked up by (start_time, end_time)
    - no speaker labels at all (diarization off) -> one speaker, everything "main"
    - some words labelled and some not -> an unlabelled word keeps the previous word's
      speaker (the first word, if unlabelled, counts as its own unnamed speaker)
    - speaker change -> new segment; gap > pause_seconds -> new segment;
      gap == pause_seconds -> same segment (gap rounded to 1 µs against float noise)
    - tie in word count for main -> the tied speaker who spoke first is "main"
    - punctuation -> glued to the previous word with no space, in the segment of that
      word, whatever its speaker_label; punctuation before any word -> dropped
    - punctuation confidence (always "0.0") -> never marks anything low-confidence
    - confidence as string ("0.41") or number (0.41) -> parsed
    - confidence missing / null -> treated as unknown, not low-confidence
    - confidence not numeric -> ValueError
    - same low-confidence word twice in one segment -> listed once (first occurrence
      order); in different segments -> listed in each
    - low_confidence_words holds the bare word, without glued punctuation
    - Devanagari or any other script -> passed through unchanged
    - pause_seconds < 0 or low_confidence outside [0, 1] -> ValueError
    - ids are 1..N in time order of the items (items are assumed to be in order)
    """
    if pause_seconds < 0:
        raise ValueError(f"pause_seconds must be >= 0, got {pause_seconds}")
    if not 0 <= low_confidence <= 1:
        raise ValueError(f"low_confidence must be between 0 and 1, got {low_confidence}")

    results = _results(raw)
    fallback = _fallback_speakers(results)

    groups: list[_Group] = []
    current: _Group | None = None
    last_speaker: str | None = None

    for index, item in enumerate(results["items"]):
        if not isinstance(item, dict):
            raise ValueError(f"item {index}: must be an object, got {type(item).__name__}")
        kind = item.get("type")
        if kind == "punctuation":
            content = _alternative(item, index).get("content") or ""
            if current is not None and current.tokens and content:
                current.tokens[-1] += content
            continue
        if kind != "pronunciation":
            continue

        alt = _alternative(item, index)
        content = alt.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        start = _to_float(item.get("start_time"), "start_time", index)
        end = _to_float(item.get("end_time"), "end_time", index)
        if start < 0 or end < start:
            raise ValueError(f"item {index}: bad times start={start} end={end}")
        conf_raw = alt.get("confidence")
        confidence = None if conf_raw is None else _to_float(conf_raw, "confidence", index)

        speaker = item.get("speaker_label")
        if speaker is None:
            speaker = fallback.get((str(item.get("start_time")), str(item.get("end_time"))))
        if speaker is None:
            speaker = last_speaker
        last_speaker = speaker

        word = _Word(content.strip(), start, end, speaker, confidence)
        if current is not None:
            gap = round(word.start - current.words[-1].end, 6)
            if speaker != current.speaker or gap > pause_seconds:
                current = None
        if current is None:
            current = _Group(speaker=speaker)
            groups.append(current)
        current.words.append(word)
        current.tokens.append(word.text)

    if not groups:
        return []

    counts: dict[str | None, int] = {}
    for g in groups:  # dict keeps first-spoken order, so max() breaks ties by who spoke first
        counts[g.speaker] = counts.get(g.speaker, 0) + len(g.words)
    main = max(counts, key=lambda s: counts[s])

    segments: list[Segment] = []
    for number, g in enumerate(groups, start=1):
        low: list[str] = []
        for w in g.words:
            if w.confidence is not None and w.confidence < low_confidence and w.text not in low:
                low.append(w.text)
        segments.append(
            Segment(
                id=number,
                speaker=_MAIN if g.speaker == main else _OTHER,
                start=g.words[0].start,
                end=g.words[-1].end,
                text=" ".join(g.tokens),
                low_confidence_words=low,
            )
        )
    return segments
