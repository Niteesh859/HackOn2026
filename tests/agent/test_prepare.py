"""Tests for agent/prepare.py (context/extraction-pipeline.md §3 step 2, §11)."""
import json
from pathlib import Path

import pytest

from agent import schema
from agent.prepare import prepare

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def load_fixture():
    return json.loads((FIXTURES / "transcribe_result.json").read_text(encoding="utf-8"))


def word(content, start, end, speaker="spk_0", confidence="0.99"):
    item = {
        "type": "pronunciation",
        "start_time": start,
        "end_time": end,
        "alternatives": [{"confidence": confidence, "content": content}],
    }
    if speaker is not None:
        item["speaker_label"] = speaker
    return item


def punct(content, speaker="spk_0"):
    return {"type": "punctuation", "speaker_label": speaker,
            "alternatives": [{"confidence": "0.0", "content": content}]}


def raw_with(items):
    return {"status": "COMPLETED", "results": {"transcripts": [{"transcript": ""}], "items": items}}


# ---------- the fixture, end to end ----------

def test_fixture_gives_expected_segments():
    segments = prepare(load_fixture())
    assert all(isinstance(s, schema.Segment) for s in segments)
    assert [s.model_dump() for s in segments] == [
        {"id": 1, "speaker": "main", "start": 0.5, "end": 1.9,
         "text": "Pehle pani boil karo.", "low_confidence_words": []},
        {"id": 2, "speaker": "other", "start": 2.1, "end": 2.8,
         "text": "Kitna pani?", "low_confidence_words": []},
        {"id": 3, "speaker": "main", "start": 3.0, "end": 3.7,
         "text": "Do cup.", "low_confidence_words": []},
        {"id": 4, "speaker": "main", "start": 5.2, "end": 8.1,
         "text": "Phir अदरक kootke daal do.", "low_confidence_words": ["kootke"]},
    ]


# ---------- segment boundaries ----------

def test_speaker_change_starts_new_segment():
    segments = prepare(raw_with([
        word("namak", "0.0", "0.4", "spk_0"),
        word("daalo", "0.4", "0.8", "spk_0"),
        word("kitna", "0.9", "1.2", "spk_1"),
    ]))
    assert [s.text for s in segments] == ["namak daalo", "kitna"]
    assert [s.id for s in segments] == [1, 2]


def test_pause_longer_than_one_second_splits():
    segments = prepare(raw_with([
        word("haldi", "0.0", "0.5"),
        word("daalo", "1.51", "2.0"),
    ]))
    assert [s.text for s in segments] == ["haldi", "daalo"]
    assert (segments[1].start, segments[1].end) == (1.51, 2.0)


def test_pause_of_exactly_one_second_does_not_split():
    # 2.14 - 1.14 in floats is 1.0000000000000002; the gap must still count as exactly 1 s
    segments = prepare(raw_with([
        word("haldi", "0.50", "1.14"),
        word("daalo", "2.14", "2.50"),
    ]))
    assert [s.text for s in segments] == ["haldi daalo"]


def test_pause_seconds_parameter_is_used():
    items = [word("a", "0.0", "0.1"), word("b", "0.6", "0.7")]
    assert len(prepare(raw_with(items), pause_seconds=0.4)) == 2
    assert len(prepare(raw_with(items))) == 1


# ---------- main speaker ----------

def test_speaker_with_most_words_is_main_even_if_not_first():
    segments = prepare(raw_with([
        word("haan", "0.0", "0.3", "spk_1"),
        word("pehle", "0.5", "0.8", "spk_0"),
        word("tel", "0.8", "1.0", "spk_0"),
        word("garam", "1.0", "1.3", "spk_0"),
    ]))
    assert [s.speaker for s in segments] == ["other", "main"]


def test_tie_in_word_count_goes_to_first_speaker():
    segments = prepare(raw_with([
        word("ek", "0.0", "0.3", "spk_1"),
        word("do", "0.5", "0.8", "spk_0"),
    ]))
    assert [s.speaker for s in segments] == ["main", "other"]


def test_no_speaker_labels_means_everything_is_main():
    segments = prepare(raw_with([
        word("pani", "0.0", "0.4", speaker=None),
        word("ubalo", "0.4", "0.9", speaker=None),
        word("phir", "3.0", "3.3", speaker=None),
    ]))
    assert [s.speaker for s in segments] == ["main", "main"]
    assert [s.text for s in segments] == ["pani ubalo", "phir"]


def test_speaker_taken_from_speaker_labels_when_items_have_none():
    raw = load_fixture()
    for item in raw["results"]["items"]:
        item.pop("speaker_label", None)
    assert [s.speaker for s in prepare(raw)] == ["main", "other", "main", "main"]


# ---------- low confidence ----------

def test_low_confidence_marking_uses_strict_threshold():
    segments = prepare(raw_with([
        word("kootke", "0.0", "0.4", confidence="0.59"),
        word("daal", "0.4", "0.8", confidence="0.6"),
        word("kootke", "0.8", "1.2", confidence=0.3),
        word("do", "1.2", "1.5"),
    ]))
    assert segments[0].low_confidence_words == ["kootke"]


def test_punctuation_confidence_zero_is_not_low_confidence():
    segments = prepare(raw_with([word("bas", "0.0", "0.4"), punct(".")]))
    assert segments[0].low_confidence_words == []


def test_missing_confidence_is_not_low_confidence():
    item = word("adrak", "0.0", "0.4")
    del item["alternatives"][0]["confidence"]
    assert prepare(raw_with([item]))[0].low_confidence_words == []


def test_low_confidence_word_is_listed_without_glued_punctuation():
    segments = prepare(raw_with([word("elaichi", "0.0", "0.4", confidence="0.2"), punct(",")]))
    assert segments[0].text == "elaichi,"
    assert segments[0].low_confidence_words == ["elaichi"]


# ---------- punctuation ----------

def test_punctuation_attaches_to_previous_word():
    segments = prepare(raw_with([
        word("Chai", "0.0", "0.3"), punct(","),
        word("bas", "0.4", "0.7"), punct("."),
    ]))
    assert segments[0].text == "Chai, bas."


def test_punctuation_first_is_dropped():
    segments = prepare(raw_with([punct("."), word("chai", "0.0", "0.3")]))
    assert segments[0].text == "chai"


def test_punctuation_after_pause_stays_with_previous_segment():
    segments = prepare(raw_with([word("ruko", "0.0", "0.3"), punct("."), word("ab", "3.0", "3.2")]))
    assert [s.text for s in segments] == ["ruko.", "ab"]


# ---------- empty and malformed ----------

def test_no_items_gives_no_segments():
    assert prepare(raw_with([])) == []


def test_only_punctuation_gives_no_segments():
    assert prepare(raw_with([punct(".")])) == []


def test_devanagari_passes_through_unchanged():
    segments = prepare(raw_with([word("नमक", "0.0", "0.4"), word("डालो", "0.4", "0.8"), punct("।")]))
    assert segments[0].text == "नमक डालो।"


def test_unknown_top_level_and_result_keys_are_ignored():
    raw = raw_with([word("chai", "0.0", "0.3")])
    raw["_note"] = "hand-made"
    raw["results"]["language_codes"] = [{"language_code": "hi-IN", "duration_in_seconds": 1.0}]
    assert prepare(raw)[0].text == "chai"


@pytest.mark.parametrize("raw, message", [
    ({}, "results"),
    ({"results": None}, "results"),
    ({"results": {"transcripts": []}}, "results.items"),
    ({"status": "FAILED", "results": {"items": []}}, "status"),
    ([], "JSON object"),
])
def test_malformed_input_raises_value_error(raw, message):
    with pytest.raises(ValueError, match=message):
        prepare(raw)


def test_word_without_times_raises_value_error():
    item = word("chai", "0.0", "0.3")
    del item["start_time"]
    with pytest.raises(ValueError, match="start_time"):
        prepare(raw_with([item]))


def test_word_ending_before_it_starts_raises_value_error():
    with pytest.raises(ValueError, match="bad times"):
        prepare(raw_with([word("chai", "1.0", "0.5")]))
