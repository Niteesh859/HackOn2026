"""evals/hearing/score.py: five hearing metrics on hand-built Transcribe results.
No network, no files."""

import copy

from evals.hearing import score as hearing_score

import pytest

from evals.hearing.normalise import norm_tokens
from evals.hearing.score import (
    aggregate,
    format_table,
    hyp_words,
    rates,
    score_clip,
)

REF = {
    "id": "T01", "split": "dev", "solo": False, "dataset_version": "v1", "duration_s": 20.0,
    "turns": [
        {"n": 1, "speaker": "Dadi", "role": "main", "start": 0.0, "end": 3.0,
         "text": "Pehle dedh cup pani garam karo."},
        {"n": 2, "speaker": "Riya", "role": "other", "start": 4.5, "end": 6.0,
         "text": "Kitna pani, Dadi?"},
        {"n": 3, "speaker": "Dadi", "role": "main", "start": 7.5, "end": 12.0,
         "text": "Phir thoda sa adrak kootke daal do, dhimi aanch pe."},
    ],
    "terms": [
        {"id": "T01-t1", "category": "amount", "turn": 1, "text": "dedh cup",
         "variants": ["dedh cup", "derh cup", "dedh kap"]},
        {"id": "T01-t2", "category": "ingredient", "turn": 3, "text": "adrak",
         "variants": ["adrak", "adarak"]},
        {"id": "T01-t3", "category": "cue", "turn": 3, "text": "dhimi aanch",
         "variants": ["dhimi aanch", "dheemi aanch"]},
    ],
    "evidence": [
        {"label_id": "T01-L1", "type": "U", "turn": 3, "phrase": "thoda sa"},
        {"label_id": "T01-L2", "type": "F", "turn": 1, "phrase": "dedh cup pani"},
    ],
}


def fake_hyp(ref, words_by_turn=None, labels=None, conf=None):
    """Perfect-hearing Transcribe result built from the reference: reference tokens,
    evenly spread inside each turn, confidence 0.99, spk_0 main / spk_1 other, plus one
    prepare-like segment per turn. `words_by_turn` {n: [tokens]} replaces a turn's words,
    `labels` {n: spk} its speaker label, `conf` {(n, i): confidence} single confidences."""
    words_by_turn, labels, conf = words_by_turn or {}, labels or {}, conf or {}
    items, segments = [], []
    for t in ref["turns"]:
        tokens = words_by_turn.get(t["n"], norm_tokens(t["text"]))
        spk = labels.get(t["n"], "spk_0" if t["role"] == "main" else "spk_1")
        step = (t["end"] - t["start"]) / max(len(tokens), 1)
        for i, tok in enumerate(tokens):
            s = t["start"] + i * step
            items.append({"id": len(items), "type": "pronunciation", "start_time": f"{s:.3f}",
                          "end_time": f"{s + step * 0.9:.3f}", "speaker_label": spk,
                          "alternatives": [{"content": tok,
                                            "confidence": str(conf.get((t["n"], i), 0.99))}]})
        items.append({"id": len(items), "type": "punctuation", "speaker_label": spk,
                      "alternatives": [{"content": ".", "confidence": "0.0"}]})
        if tokens:
            segments.append({"id": len(segments) + 1,
                             "speaker": "main" if spk == "spk_0" else "other",
                             "start": float(items[-2]["start_time"]) if len(tokens) == 1 else t["start"],
                             "end": float(items[-2]["end_time"]), "text": " ".join(tokens),
                             "low_confidence_words": []})
    raw = {"status": "COMPLETED", "results": {"items": items}}
    return {"raw": raw, "segments": segments}


def test_perfect_hearing_scores_perfectly():
    r = rates(score_clip(REF, fake_hyp(REF)))
    for key in ("term_amount", "term_ingredient", "term_cue", "term_all", "evidence_U",
                "evidence_F", "evidence_all", "speaker_accuracy", "boundary_recall"):
        assert r[key] == 1.0, key
    assert r["other_as_main"] == 0.0 and r["main_as_other"] == 0.0
    assert r["flag_recall"] is None and r["flag_precision"] is None  # nothing wrong, no flags
    assert r["deleted_share"] == 0.0
    assert r["onset_max_s"] == pytest.approx(0.0, abs=1e-3)
    assert r["evidence_O"] is None  # no O evidence in this clip: n/a, not 0%


def test_devanagari_words_still_match():
    words = {3: ["फिर", "थोड़ा", "सा", "अदरक", "कूट", "के", "डाल", "दो", "धीमी", "आंच", "पे"]}
    res = score_clip(REF, fake_hyp(REF, words_by_turn=words))
    assert res["terms"]["found"] == 3
    assert res["evidence"]["by_type"]["U"]["survived"] == 1
    assert hyp_words(fake_hyp(REF, words_by_turn=words))[-11]["roman"] == "phir"


def test_dropped_amount_word_lowers_term_recall():
    words = {1: ["pehle", "cup", "pani", "garam", "karo"]}  # "dedh" not heard
    res = score_clip(REF, fake_hyp(REF, words_by_turn=words))
    assert res["terms"]["by_category"]["amount"] == {"found": 0, "n": 1}
    assert res["terms"]["by_category"]["ingredient"] == {"found": 1, "n": 1}
    assert res["evidence"]["labels"][1]["fraction"] == pytest.approx(2 / 3)
    assert res["evidence"]["labels"][1]["survived"] is False


def test_term_allows_one_extra_token_not_two():
    one = score_clip(REF, fake_hyp(REF, words_by_turn={3: ["dhimi", "si", "aanch"]}))
    two = score_clip(REF, fake_hyp(REF, words_by_turn={3: ["dhimi", "si", "si", "aanch"]}))
    assert one["terms"]["terms"][2]["found"] is True
    assert two["terms"]["terms"][2]["found"] is False


def test_riya_labelled_main_is_other_as_main():
    res = score_clip(REF, fake_hyp(REF, labels={2: "spk_0"}))
    spk = res["speaker"]
    assert spk["ref_other"] == 3 and spk["other_as_main"] == 3
    assert rates(res)["other_as_main"] == 1.0
    assert rates(res)["main_as_other"] == 0.0


def test_low_confidence_wrong_word_is_a_true_flag():
    words = {1: ["pehle", "dal", "cup", "pani", "garam", "karo"]}  # "dal" instead of "dedh"
    hyp = fake_hyp(REF, words_by_turn=words, conf={(1, 1): 0.3, (1, 4): 0.4})  # garam right
    f = score_clip(REF, hyp)["flags"]
    assert (f["tp"], f["fp"], f["fn"]) == (1, 1, 0)
    assert f["deleted"] == 0


def test_missing_confidence_is_unknown_not_a_flag():
    hyp = fake_hyp(REF)
    del hyp["raw"]["results"]["items"][0]["alternatives"][0]["confidence"]
    assert hyp_words(hyp)[0]["confidence"] is None
    f = score_clip(REF, hyp)["flags"]
    assert f["no_confidence"] == 1 and f["tp"] + f["fp"] == 0


@pytest.mark.parametrize("hyp", [None, {}, {"raw": {"results": {"items": []}}, "segments": []}])
def test_empty_hyp_is_floor_and_na(hyp):
    res = score_clip(REF, hyp)
    r = rates(res)
    assert r["term_all"] == 0.0 and r["evidence_all"] == 0.0
    assert r["speaker_accuracy"] is None and r["flag_precision"] is None
    assert res["flags"]["deleted"] == res["flags"]["ref_tokens"] > 0
    assert res["timing"]["missed_turns"] == 3 and r["onset_mean_s"] is None


def test_turn_with_no_words_is_missed_and_boundary_counts():
    res = score_clip(REF, fake_hyp(REF, words_by_turn={2: []}))
    assert res["timing"]["missed_turns"] == 1
    assert res["timing"]["boundary_hits"] == 2


def test_late_onset_is_measured():
    hyp = fake_hyp(REF)
    first = hyp["raw"]["results"]["items"][0]
    first["start_time"], first["end_time"] = "0.250", "0.500"
    hyp["segments"][0]["start"] = 0.25
    assert score_clip(REF, hyp)["timing"]["max"] == pytest.approx(0.25)


def test_solo_clip_counts_other_segments():
    solo = copy.deepcopy(REF)
    solo["solo"] = True
    solo["turns"][1].update(speaker="Dadi", role="main")
    clean = score_clip(solo, fake_hyp(solo))
    split = score_clip(solo, fake_hyp(solo, labels={3: "spk_1"}))
    assert clean["speaker"]["other_segments"] == 0
    assert split["speaker"]["other_segments"] == 1
    assert rates(split)["other_as_main"] is None
    assert score_clip(REF, fake_hyp(REF))["speaker"]["other_segments"] is None


def test_zero_terms_of_a_category_is_na():
    ref = copy.deepcopy(REF)
    ref["terms"] = [t for t in ref["terms"] if t["category"] != "cue"]
    res = score_clip(ref, fake_hyp(ref))
    assert rates(res)["term_cue"] is None
    assert "n/a" in format_table(aggregate([res]), [res])


def test_term_on_missing_turn_is_an_error():
    ref = copy.deepcopy(REF)
    ref["terms"][0]["turn"] = 9
    with pytest.raises(ValueError):
        score_clip(ref, fake_hyp(REF))


def test_aggregate_sums_counts():
    good = score_clip(REF, fake_hyp(REF))
    bad = score_clip(REF, None)
    agg = aggregate([good, bad, good])
    assert agg["terms"]["found"] == 6 and agg["terms"]["n"] == 9
    assert agg["timing"]["boundary_n"] == 9
    assert aggregate([])["terms"]["n"] == 0
    table = format_table(agg, [good, bad, good])
    assert "TOTAL" in table and "67% (6/9)" in table
    total = next(line for line in table.splitlines() if line.startswith("TOTAL"))
    assert total.split()[17] == "n/a"  # solo other segs: no solo clip -> n/a, not 0


def test_boundary_recall_ignores_turns_prepare_merges_by_design():
    # regression: perfect hearing scored 73% boundary recall because same-speaker turns
    # < 1 s apart (merged by prepare on purpose) were counted as misses
    ref = {"turns": [
        {"n": 1, "speaker": "Dadi", "role": "main", "start": 0.0, "end": 2.0, "text": "a"},
        {"n": 2, "speaker": "Dadi", "role": "main", "start": 2.3, "end": 4.0, "text": "b"},
        {"n": 3, "speaker": "Riya", "role": "other", "start": 4.3, "end": 5.0, "text": "c"},
        {"n": 4, "speaker": "Riya", "role": "other", "start": 6.5, "end": 7.0, "text": "d"},
    ]}
    segments = [{"start": 0.0}, {"start": 4.3}, {"start": 6.5}]
    t = hearing_score.timing(ref, [], segments)
    assert (t["boundary_hits"], t["boundary_n"]) == (3, 3)
    t = hearing_score.timing(ref, [], [{"start": 0.0}])
    assert (t["boundary_hits"], t["boundary_n"]) == (1, 3)
