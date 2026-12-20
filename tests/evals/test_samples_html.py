import json

import pytest

from evals import samples_html as sh

RECIPE = {"title": "चाय", "notes": "Serve hot.",
          "ingredients": [{"name": "ginger", "amount": None, "note": "Crushed."},
                          {"name": "water", "amount": "1.5 cups", "note": None}],
          "steps": [{"text": "Boil <water>.", "cue": "जब तक रंग गहरा", "note": None, "start_seconds": 65.4}],
          "questions": [{"text": "How much ginger?", "about": "i1"}]}
REC = {"clip": "C01", "dish": "masala chai", "split": "dev", "timing": {"hear_prepare": 7.2, "extract_check": 90.0},
       "segments": [{"id": 1, "speaker": "main", "start": 0, "end": 5, "text": "पानी", "low_confidence_words": []},
                    {"id": 2, "speaker": "other", "start": 5, "end": 7, "text": "Dadi?", "low_confidence_words": ["Dadi"]}],
       "recipe": RECIPE}
# a full v2 recipe (with ids), as evals/samples.py writes it, for the scoring tests
FULL = {**RECIPE, "ingredients": [{**RECIPE["ingredients"][0], "id": "i1", "from_segments": [2]},
                                  {**RECIPE["ingredients"][1], "id": "i2", "from_segments": [1]}],
        "steps": [{**RECIPE["steps"][0], "id": "s1", "from_segments": [1]}],
        "questions": [{**RECIPE["questions"][0], "id": "q1", "answer": None}]}
CLIP = {"id": "C01", "audio": {"path": "audio/C01.wav"},
        "truth": {"ingredients": [{"item": "water 1.5 cups", "optional": False}, {"item": "tulsi", "optional": True}],
                  "steps": ["boil the water"]},
        "labels": [{"type": "U", "phrase": "thoda sa", "expected_handling": "Ask how much ginger"}]}


def test_fmt_time():
    assert (sh.fmt_time(0), sh.fmt_time(65.4), sh.fmt_time(-3)) == ("0:00", "1:05", "0:00")


def test_input_marks_speakers_and_escapes():
    out = sh.render_input(REC, "../a.wav", "audio-C01")
    assert 'src="../a.wav"' in out and "Dadi (main)" in out and 'class="seg other"' in out
    assert "unsure: Dadi" in out and "पानी" in out


def test_input_without_segments_says_hearing_failed():
    assert "hearing failed" in sh.render_input({"segments": []}, None, "a")


def test_output_unknown_amount_cue_play_button_and_escaping():
    out = sh.render_output(REC, "audio-C01")
    assert '<span class="unknown">unknown</span>' in out and "1.5 cups" in out
    assert 'class="cue">जब तक रंग गहरा' in out and 'data-t="65.4"' in out and "▶ 1:05" in out
    assert "Boil &lt;water&gt;." in out and "❓ How much ginger?" in out and "Serve hot." in out


def test_output_without_audio_has_no_play_button():
    assert "button" not in sh.render_output(REC, None)


def test_output_failure():
    out = sh.render_output({"failure": "no_speech", "failure_detail": "only 3 words"}, None)
    assert "Failed: no_speech" in out and "only 3 words" in out


def test_output_no_questions():
    rec = dict(REC, recipe=dict(RECIPE, questions=[], notes=None))
    out = sh.render_output(rec, None)
    assert "nothing missing" in out and "<b>Notes</b>" not in out


def test_answer_key():
    out = sh.render_key(CLIP)
    assert "tulsi (optional)" in out and "Unsaid amount" in out and "Ask how much ginger" in out
    assert sh.render_key(None) == ""
    assert "clean clip" in sh.render_key(dict(CLIP, labels=[]))


def test_summary_row_ok_and_failed():
    assert "1 ingredients" not in sh.summary_row(REC)  # 2 ingredients
    assert "2 ingredients, 1 steps, 1 questions" in sh.summary_row(REC) and "7.2s" in sh.summary_row(REC)
    failed = sh.summary_row({"clip": "C02", "failure": "not_a_recipe"})
    assert "not_a_recipe" in failed and "–" in failed


def test_build_writes_page(tmp_path):
    (tmp_path / "C01.json").write_text(json.dumps(REC, ensure_ascii=False), encoding="utf-8")
    clips = tmp_path / "clips.jsonl"
    clips.write_text(json.dumps(CLIP), encoding="utf-8")
    out = sh.build(tmp_path, clips, cases_dir=tmp_path / "no-cases", runs_dir=tmp_path / "no-runs")
    page = out.read_text(encoding="utf-8")
    assert page.startswith("<!DOCTYPE html>") and 'id="C01"' in page and "Answer key" in page
    assert "Checks:" not in page  # no case folder -> no Checks table


def test_build_scores_against_real_case(tmp_path):
    # C01 has an answer key in evals/cases/; the page gets a Checks row and a total row
    (tmp_path / "C01.json").write_text(json.dumps({**REC, "recipe": FULL}, ensure_ascii=False), encoding="utf-8")
    page = sh.build(tmp_path, tmp_path / "none.jsonl", runs_dir=tmp_path / "no-runs").read_text(encoding="utf-8")
    assert "Checks: what passed and what failed" in page and 'class="total"' in page


def _score(labels=(), rows=(), false_alarms=(), riya=(), failed=False):
    return {"failed": failed, "failure": "no_output" if failed else None, "labels": list(labels),
            "questions": {"expected": 1, "expected_asked": 0, "false_alarms": list(false_alarms)},
            "ingredients": {"truth": len(rows), "amounts_right": sum(r["right"] for r in rows), "rows": list(rows)},
            "order": {"truth_steps": 3, "matched_steps": 2, "kendall_tau": None}, "riya_violations": list(riya)}


def test_check_counts_splits_pass_look_fail():
    labels = [{"id": "L1", "type": "U", "caught": True, "needs_judge": False, "detail": "asked"},
              {"id": "L2", "type": "F", "caught": False, "needs_judge": True, "detail": "different cue"},
              {"id": "L3", "type": "X", "caught": False, "needs_judge": False, "detail": "no question asked"}]
    rows = [{"truth": "salt", "expected": None, "output": "salt", "got": "1 tsp", "right": False},
            {"truth": "pepper", "expected": "1/4 tsp", "output": None, "got": None, "right": False}]
    c = sh.check_counts(_score(labels, rows, [{"id": "q1", "text": "Why?"}], ["s2"]))
    assert (c["labels"], c["passed"], c["look"], c["fail"]) == (3, 1, 1, 1)
    text = [t for _, t in c["why"]]
    assert ("look", "L2 Feel cue: different cue") in c["why"]
    assert "amount of salt: expected unsaid, got 1 tsp" in text
    assert "amount of pepper: expected 1/4 tsp, got missing" in text
    assert "false alarm question q1: Why?" in text and "s2 uses something only Riya said" in text


def test_check_counts_failed_pipeline_comes_first():
    c = sh.check_counts(_score(failed=True))
    assert c["why"][0] == ("bad", "pipeline failed: no_output") and c["labels"] == 0


def test_score_record_riya_uses_heard_segments():
    case = sh.load_case(sh.CASES / "C01")
    rec = {**REC, "recipe": FULL}
    assert sh.score_record(rec, case)["riya_violations"] == ["i1"]  # segment 2 is "other" in REC
    assert sh.score_record({**rec, "recipe": None, "failure": "hear_failed"}, case)["failed"]


def test_newest_run_skips_fake_and_missing(tmp_path):
    assert sh.newest_run(tmp_path / "nope") is None
    (tmp_path / "20260101T000000Z-fake.json").write_text("{}", encoding="utf-8")
    assert sh.newest_run(tmp_path) is None
    run = {"results": [{"case_id": "C01", "score": {"labels": [{"caught": True}, {"caught": False}]}},
                       {"case_id": "C02", "score": None}]}
    (tmp_path / "20260102T000000Z.json").write_text(json.dumps(run), encoding="utf-8")
    assert sh.newest_run(tmp_path) == {"file": "20260102T000000Z.json", "cases": {"C01": (1, 2)}}


def test_cell_colours():
    assert sh._cell(0, 0) == "<td>–</td>" and 'class="ok">2/2' in sh._cell(2, 2) and 'class="bad">1/2' in sh._cell(1, 2)


def test_render_checks_empty_and_escapes():
    assert sh.render_checks([REC], {}, None) == ""
    sc = _score([{"id": "L1", "type": "F", "caught": False, "needs_judge": False, "detail": "<b>x</b>"}])
    out = sh.render_checks([REC], {"C01": sc}, {"file": "r.json", "cases": {"C01": (3, 4)}})
    assert "&lt;b&gt;x&lt;/b&gt;" in out and 'class="bad">3/4' in out and "r.json" in out


def test_build_without_samples_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        sh.build(tmp_path)
    assert sh.main([str(tmp_path)]) == 2


KEY = [{"id": 1, "start": 0.0, "end": 9.0}, {"id": 2, "start": 9.3, "end": 11.6}, {"id": 3, "start": 12.0, "end": 20.0}]


def test_map_segments_by_time():
    heard = [{"id": 1, "start": 0.0, "end": 9.6},     # runs 0.3 s into key 2: not enough to count
             {"id": 2, "start": 9.6, "end": 20.0},    # covers most of key 2 and key 3
             {"id": 3, "start": 30.0, "end": 31.0},   # after everything -> closest midpoint
             {"id": 4, "start": 5.0, "end": 5.0}]     # zero length -> closest midpoint
    assert sh.map_segments(heard, KEY) == {1: [1], 2: [2, 3], 3: [3], 4: [1]}
    assert sh.map_segments(heard, []) == {}


def test_remap_recipe_rewrites_and_keeps_input():
    rec = {"title": "t", "ingredients": [{"id": "i1", "from_segments": [2, 1, 9]}],
           "steps": [{"id": "s1", "from_segments": None}, {"id": "s2", "from_segments": [2, 2]}]}
    out = sh.remap_recipe(rec, {1: [1], 2: [2, 3]})
    assert out["ingredients"][0]["from_segments"] == [2, 3, 1]   # 9 unknown -> dropped
    assert out["steps"][0]["from_segments"] == [] and out["steps"][1]["from_segments"] == [2, 3]
    assert rec["ingredients"][0]["from_segments"] == [2, 1, 9]    # input untouched
