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
    out = sh.build(tmp_path, clips)
    page = out.read_text(encoding="utf-8")
    assert page.startswith("<!DOCTYPE html>") and 'id="C01"' in page and "Answer key" in page


def test_build_without_samples_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        sh.build(tmp_path)
    assert sh.main([str(tmp_path)]) == 2
