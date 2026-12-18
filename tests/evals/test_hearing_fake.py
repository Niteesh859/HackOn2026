"""evals/hearing/fake.py: the perfect hypothesis has prepare's exact shape (may import agent internals)."""

import json
from pathlib import Path

import pytest

from agent.prepare import prepare
from agent.schema import Segment
from evals.hearing.fake import perfect_hypothesis, split_token

CASES = Path(__file__).resolve().parents[2] / "evals" / "hearing" / "cases"
ALL = sorted(p.stem for p in CASES.glob("C*.json"))


def ref(cid):
    return json.loads((CASES / f"{cid}.json").read_text(encoding="utf-8"))


def words(raw):
    return [i for i in raw["results"]["items"] if i["type"] == "pronunciation"]


@pytest.mark.parametrize("cid", ALL)
def test_segments_are_valid_and_equal_what_prepare_makes_of_raw(cid):
    hyp = perfect_hypothesis(ref(cid))
    segs = [Segment.model_validate(s) for s in hyp["segments"]]
    assert [s.model_dump() for s in prepare(hyp["raw"])] == hyp["segments"]
    n_words = sum(len(t["text"].split()) for t in ref(cid)["turns"])
    assert len(words(hyp["raw"])) == n_words == sum(len(s.text.split()) for s in segs)


def test_speakers_punctuation_and_text_round_trip():
    r = ref("C01")
    hyp = perfect_hypothesis(r)
    labels = {i["speaker_label"] for i in words(hyp["raw"])}
    assert labels == {"spk_0", "spk_1"}
    assert all(w["alternatives"][0]["confidence"] == "0.99" for w in words(hyp["raw"]))
    assert any(i["type"] == "punctuation" for i in hyp["raw"]["results"]["items"])
    assert " ".join(s["text"] for s in hyp["segments"]) == " ".join(t["text"] for t in r["turns"])
    solo = perfect_hypothesis(ref("C04"))
    assert {i["speaker_label"] for i in words(solo["raw"])} == {"spk_0"}


def test_devanagari_variant_writes_known_words_in_devanagari():
    hyp = perfect_hypothesis(ref("C01"), devanagari=True)
    contents = [w["alternatives"][0]["content"] for w in words(hyp["raw"])]
    assert "अदरक" in contents and "पानी" in contents and "adrak" not in contents
    assert [s.model_dump() for s in prepare(hyp["raw"])] == hyp["segments"]


def test_split_token_cases():
    assert split_token("Chalo,") == ("Chalo", [","])
    assert split_token("thi...") == ("thi", [".", ".", "."])
    assert split_token("non-stop,") == ("non-stop", [","])
    assert split_token("...") == ("", [".", ".", "."])


def test_no_words_gives_empty_items_and_segments():
    r = {"id": "CX", "duration_s": 1.0, "turns": [{"n": 1, "speaker": "Dadi", "role": "main",
                                                   "start": 0.0, "end": 1.0, "text": " "}]}
    hyp = perfect_hypothesis(r)
    assert hyp["segments"] == [] and hyp["raw"]["results"]["items"] == [] and prepare(hyp["raw"]) == []
