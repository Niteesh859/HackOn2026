"""Tests for agent/hear_fish.py (Fish Audio ASR -> Transcribe-shaped raw). Fakes only, no network."""
import json
import socket
import urllib.error
from email.parser import BytesParser
from email.policy import HTTP

import pytest

from agent import hear_fish
from agent.hear import HearError
from agent.hear_fish import ASR_URL, to_transcribe_shape, transcribe_bytes
from agent.prepare import prepare

KEY = "test-key"


class FakePost:
    def __init__(self, status=200, payload=None, body=None, exc=None):
        self.status, self.exc = status, exc
        self.body = body if body is not None else json.dumps(payload or {}).encode()
        self.calls = []

    def __call__(self, url, headers, body, timeout):
        self.calls.append((url, headers, body, timeout))
        if self.exc:
            raise self.exc
        return self.status, self.body


def parts(headers, body):
    """Decode a multipart body into {name: (filename, bytes)}."""
    raw = f"Content-Type: {headers['Content-Type']}\r\n\r\n".encode() + body
    msg = BytesParser(policy=HTTP).parsebytes(raw)
    return {p.get_param("name", header="content-disposition"):
            (p.get_filename(), p.get_payload(decode=True)) for p in msg.iter_parts()}


def seg(text, start, end):
    return {"text": text, "start": start, "end": end}


WORD_LEVEL = {
    "text": "<|speaker:0|> Pehle pani boil karo. <|speaker:1|> Kitna pani? <|speaker:0|> Do cup. Phir अदरक daal do।",
    "duration": 8.0,
    "segments": [seg("Pehle", 0.5, 0.9), seg("pani", 0.9, 1.2), seg("boil", 1.2, 1.6), seg("karo", 1.6, 1.9),
                 seg("Kitna", 2.1, 2.4), seg("pani", 2.4, 2.8),
                 seg("Do", 3.0, 3.2), seg("cup", 3.2, 3.5),
                 seg("Phir", 5.0, 5.3), seg("अदरक", 5.3, 5.8), seg("daal", 5.8, 6.1), seg("do", 6.1, 6.3)],
    "speaker_turns": [
        {"speaker": "speaker:0", "text": "Pehle pani boil karo.", "start": 0.5, "end": 1.9},
        {"speaker": "speaker:1", "text": "Kitna pani?", "start": 2.1, "end": 2.8},
        {"speaker": "speaker:0", "text": "Do cup. Phir अदरक daal do।", "start": 3.0, "end": 6.3},
    ],
    "language_code": "hi",
}


def words(raw):
    return [i for i in raw["results"]["items"] if i["type"] == "pronunciation"]


def test_request_shape():
    fake = FakePost(payload={"text": "", "duration": 1.0, "segments": []})
    transcribe_bytes(b"RIFFdata", filename="r1.m4a", api_key=KEY, language="hi", post=fake, timeout=42)
    url, headers, body, timeout = fake.calls[0]
    assert url == ASR_URL == "https://api.fish.audio/v1/asr"
    assert headers["Authorization"] == "Bearer test-key"
    assert headers["model"] == "transcribe-2-pro"
    assert headers["Content-Type"].startswith("multipart/form-data; boundary=")
    assert timeout == 42
    p = parts(headers, body)
    assert p["audio"] == ("r1.m4a", b"RIFFdata")
    assert p["language"][1] == b"hi"
    assert p["ignore_timestamps"][1] == b"false"
    assert p["tag_audio_events"][1] == b"false"
    assert p["diarize"][1] == b"true"


def test_no_language_field_when_not_given():
    fake = FakePost(payload={"text": "", "segments": []})
    transcribe_bytes(b"x", filename="a.wav", api_key=KEY, post=fake)
    assert "language" not in parts(fake.calls[0][1], fake.calls[0][2])


def test_word_level_response_used_as_is_with_speakers_and_punctuation():
    raw = transcribe_bytes(b"x", filename="a.wav", api_key=KEY, post=FakePost(payload=WORD_LEVEL))
    assert raw["status"] == "COMPLETED" and raw["source"] == "fish_audio"
    assert raw["word_timing"] == "exact" and raw["speakers"] == "diarized"
    w = words(raw)
    assert [x["start_time"] for x in w[:2]] == ["0.500", "0.900"]
    assert w[4]["speaker_label"] == "spk_1" and w[0]["speaker_label"] == "spk_0"
    assert all("confidence" not in x["alternatives"][0] for x in w)

    segments = prepare(raw)
    assert [(s.speaker, s.text) for s in segments] == [
        ("main", "Pehle pani boil karo."),
        ("other", "Kitna pani?"),
        ("main", "Do cup."),
        ("main", "Phir अदरक daal do।"),  # 1.5 s pause splits; Devanagari passes through
    ]
    assert all(s.low_confidence_words == [] for s in segments)


def test_normalised_number_takes_the_transcript_text():
    # regression: Fish segments say "35" for "3.5"; the old adapter kept "35" (a wrong amount)
    payload = {"text": "Add 3.5 cups.", "segments": [seg("Add", 0, 0.3), seg("35", 0.3, 0.6), seg("cups", 0.6, 1.0)]}
    raw = to_transcribe_shape(payload)
    assert [s.text for s in prepare(raw)] == ["Add 3.5 cups."]
    assert raw["speakers"] == "none" and all("speaker_label" not in i for i in raw["results"]["items"])


def test_devanagari_words_rebuilt_from_split_segments_without_vowel_signs():
    # regression from a real Fish response (clip C05): segments drop vowel signs and split words,
    # "बनाना" -> "बन", "न"; "है" -> "ह"; "अंडे" -> "अ", "ड". Text must come from the transcript.
    turns = [{"speaker": "speaker:0", "start": 0.0, "end": 3.0,
              "text": "Omelette बनाना है, 2 अंडे तोड़ो। जल्दी-जल्दी!"}]
    segs = [seg("Omelette", 0.0, 0.32), seg("बन", 0.32, 0.56), seg("न", 0.56, 0.72), seg("ह", 0.72, 1.12),
            seg("2", 1.12, 1.2), seg("अ", 1.2, 1.3), seg("ड", 1.3, 1.5), seg("त", 1.5, 1.6), seg("ड", 1.6, 1.8),
            seg("जल", 1.8, 2.0), seg("द", 2.0, 2.2), seg("जल", 2.2, 2.4), seg("द", 2.4, 2.6)]
    raw = to_transcribe_shape({"text": "", "segments": segs, "speaker_turns": turns})
    words = [(i["alternatives"][0]["content"], i.get("start_time"), i.get("end_time"))
             for i in raw["results"]["items"]]
    assert words == [("Omelette", "0.000", "0.320"), ("बनाना", "0.320", "0.720"), ("है", "0.720", "1.120"),
                     (",", None, None), ("2", "1.120", "1.200"), ("अंडे", "1.200", "1.500"),
                     ("तोड़ो", "1.500", "1.800"), ("।", None, None), ("जल्दी-जल्दी", "1.800", "2.600"),
                     ("!", None, None)]
    assert [s.text for s in prepare(raw)] == ["Omelette बनाना है, 2 अंडे तोड़ो। जल्दी-जल्दी!"]


def test_segment_matching_no_transcript_word_is_kept_as_given():
    payload = {"text": "hello world", "segments": [seg("hello", 0, 0.5), seg("zzz", 0.5, 0.7), seg("world", 0.7, 1.0)]}
    words = [i["alternatives"][0]["content"] for i in to_transcribe_shape(payload)["results"]["items"]]
    assert words == ["hello", "zzz", "world"]


def test_transcript_word_fish_did_not_time_is_dropped():
    payload = {"text": "one two three", "segments": [seg("one", 0, 0.3), seg("three", 0.6, 1.0)]}
    words = [i["alternatives"][0]["content"] for i in to_transcribe_shape(payload)["results"]["items"]]
    assert words == ["one", "three"]


def test_segment_level_turns_spread_evenly():
    payload = {"text": "x", "duration": 5.0, "segments": [],
               "speaker_turns": [{"speaker": "speaker:0", "text": "Pani garam karo, phir chai.", "start": 1.0, "end": 3.0},
                                 {"speaker": "speaker:1", "text": "Kitni?", "start": 3.5, "end": 4.0}]}
    raw = to_transcribe_shape(payload)
    assert raw["word_timing"] == "estimated"
    w = words(raw)
    assert [(x["start_time"], x["end_time"]) for x in w[:5]] == [
        ("1.000", "1.400"), ("1.400", "1.800"), ("1.800", "2.200"), ("2.200", "2.600"), ("2.600", "3.000")]
    assert w[5]["speaker_label"] == "spk_1"
    segs = prepare(raw)
    assert [(s.speaker, s.text, s.start, s.end) for s in segs] == [
        ("main", "Pani garam karo, phir chai.", 1.0, 3.0), ("other", "Kitni?", 3.5, 4.0)]


def test_text_only_spread_over_duration():
    raw = to_transcribe_shape({"text": "Do cup.", "duration": 2.0})
    assert raw["word_timing"] == "estimated"
    assert [(s.text, s.start, s.end) for s in prepare(raw)] == [("Do cup.", 0.0, 2.0)]


@pytest.mark.parametrize("payload", [{"text": "", "duration": 3.0, "segments": []}, {"text": "  <|speaker:0|> "}])
def test_empty_transcript(payload):
    raw = transcribe_bytes(b"x", filename="a.wav", api_key=KEY, post=FakePost(payload=payload))
    assert raw["results"]["items"] == [] and raw["word_timing"] == "none"
    assert prepare(raw) == []


@pytest.mark.parametrize("status,body,expect", [
    (401, b'{"status":401,"message":"bad key"}', "HTTP 401 (missing or invalid API key)"),
    (402, b'{"status":402,"message":"no credit"}', "HTTP 402 (insufficient credit)"),
    (429, b"", "HTTP 429 (concurrency limit reached)"),
    (500, b'{"status":500,"code":"internal_error","message":"x"}', "HTTP 500 internal_error"),
    (400, b"<html>", "HTTP 400"),
])
def test_http_errors(status, body, expect):
    with pytest.raises(HearError) as e:
        transcribe_bytes(b"x", filename="a.wav", api_key=KEY, post=FakePost(status=status, body=body))
    assert expect in e.value.detail


@pytest.mark.parametrize("exc", [TimeoutError(), socket.timeout(), urllib.error.URLError(TimeoutError())])
def test_timeout(exc):
    with pytest.raises(HearError, match="timed out after 300s"):
        transcribe_bytes(b"x", filename="a.wav", api_key=KEY, post=FakePost(exc=exc))


def test_network_error():
    with pytest.raises(HearError, match="request failed: URLError"):
        transcribe_bytes(b"x", filename="a.wav", api_key=KEY, post=FakePost(exc=urllib.error.URLError("dns")))


@pytest.mark.parametrize("body", [b"not json", b"\xff\xfe", b"[1, 2]", b'{"text": 5}', b'{"segments": "x"}',
                                  b'{"text": "a", "segments": [{"text": "a", "start": 2, "end": 1}]}',
                                  b'{"text": "a b"}'])
def test_malformed_response(body):
    with pytest.raises(HearError):
        transcribe_bytes(b"x", filename="a.wav", api_key=KEY, post=FakePost(body=body))


@pytest.mark.parametrize("key", ["", "   ", None])
def test_blank_key_is_setup_error(key):
    fake = FakePost()
    with pytest.raises(ValueError):
        transcribe_bytes(b"x", filename="a.wav", api_key=key, post=fake)
    assert fake.calls == []


def test_empty_audio_no_request():
    fake = FakePost()
    with pytest.raises(HearError, match="empty"):
        transcribe_bytes(b"", filename="a.wav", api_key=KEY, post=fake)
    assert fake.calls == []


def test_transcript_never_logged(caplog):
    caplog.set_level("DEBUG", logger=hear_fish.__name__)
    transcribe_bytes(b"x", filename="a.wav", api_key=KEY, post=FakePost(payload=WORD_LEVEL))
    assert len(caplog.records) == 1 and "outcome=ok" in caplog.text and "pani" not in caplog.text
