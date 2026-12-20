"""evals/build_cases.py: real v1 clips (read-only) and small synthetic clips. No network."""

import json
import shutil
from pathlib import Path

import pytest

from evals import build_cases

REPO = Path(__file__).resolve().parents[2]
REAL_CASES = REPO / "evals" / "cases"
SOLO = ["C04", "C05", "C08", "C09"]


def synthetic_clip():
    """Three turns (Dadi, Riya, Dadi), two ingredients, two steps, one ask_question label."""
    return {
        "id": "Z01", "version": "v1", "split": "dev", "dish": "test chai", "roles": [],
        "turns": [
            {"turn": "T1", "speaker": "Dadi", "spoken_text": "Ek cup paani ubalo.", "start_s": 0.0, "end_s": 2.0},
            {"turn": "T2", "speaker": "Riya", "spoken_text": "Kitni cheeni?", "start_s": 2.3, "end_s": 3.0},
            {"turn": "T3", "speaker": "Dadi", "spoken_text": "Thodi cheeni daalo.", "start_s": 3.3, "end_s": 5.0},
        ],
        "truth": {
            "yield": "1 cup",
            "ingredients": [{"item": "water 1 cup", "optional": False}, {"item": "sugar 2 tsp", "optional": False}],
            "steps": ["Boil the water.", "Add the sugar."],
        },
        "labels": [{"id": "Z01-L1", "type": "U", "type_name": "underspecified", "action": "ask_question",
                    "turn": "T3", "phrase": "thodi cheeni", "hides": "amount", "expected_handling": "ask"}],
        "expected_questions": ["How much sugar?"],
        "fixed_questions_excluded": [],
    }


def synthetic_annotation():
    return {"steps": [[1], [3]], "labels": {"Z01-L1": {"ingredient": "sugar", "hidden_amount": True}}}


# ---------- parse_item / turn_number ----------

def test_parse_item_name_and_amount():
    assert build_cases.parse_item("water 1.5 cups") == ("water", "1.5 cups", None)


def test_parse_item_with_prep():
    assert build_cases.parse_item("ginger 1 inch piece, crushed") == ("ginger", "1 inch piece", "crushed")


def test_parse_item_override():
    assert build_cases.parse_item("a few tulsi leaves") == ("tulsi leaves", "a few", None)


def test_parse_item_without_amount_fails():
    with pytest.raises(ValueError):
        build_cases.parse_item("salt to taste")


def test_turn_number():
    assert build_cases.turn_number("T7") == 7
    for bad in ["7", "t7", "T", "T7a", ""]:
        with pytest.raises(ValueError):
            build_cases.turn_number(bad)


# ---------- build_case on the real v1 clips ----------

@pytest.fixture(scope="module")
def real():
    clips = {c["id"]: c for c in build_cases.load_clips()}
    return clips, {cid: build_cases.build_case(c) for cid, c in clips.items()}


def test_segment_id_is_turn_number_and_speaker_maps(real):
    clips, built = real
    for cid, clip in clips.items():
        segs = built[cid]["segments.json"]
        assert [s["id"] for s in segs] == [build_cases.turn_number(t["turn"]) for t in clip["turns"]]
        for s, t in zip(segs, clip["turns"]):
            assert s["speaker"] == ("main" if t["speaker"] == "Dadi" else "other")
            assert s["text"] == t["spoken_text"] and s["low_confidence_words"] == []


def test_solo_clips_have_no_other_segments(real):
    _, built = real
    for cid in SOLO:
        assert {s["speaker"] for s in built[cid]["segments.json"]} == {"main"}
    assert "other" in {s["speaker"] for s in built["C01"]["segments.json"]}


def test_labels_point_at_main_segment_of_their_turn(real):
    clips, built = real
    for cid in clips:
        main_ids = {s["id"] for s in built[cid]["segments.json"] if s["speaker"] == "main"}
        for l in built[cid]["labels.json"]["labels"]:
            assert l["segment_id"] == build_cases.turn_number(l["turn"])
            assert l["segment_id"] in main_ids


def test_ask_labels_pair_with_expected_questions_in_order(real):
    clips, built = real
    asked = []
    for cid, clip in clips.items():
        labels = built[cid]["labels.json"]["labels"]
        pairs = [l["expected_question"] for l in labels if l["action"] == "ask_question"]
        assert pairs == clip["expected_questions"]
        asked += pairs
    assert len(asked) == 13


def test_clean_control_has_no_labels(real):
    _, built = real
    assert built["C11"]["labels.json"]["labels"] == []
    assert built["C11"]["labels.json"]["expected_questions"] == []


def test_hidden_amount_gives_null_expected_amount(real):
    _, built = real
    ings = {i["name"]: i for i in built["C01"]["truth.json"]["ingredients"]}
    assert ings["ginger"]["expected_amount"] is None          # C01-L1 hides it
    assert ings["water"]["expected_amount"] == ings["water"]["amount"]


# ---------- build_case on synthetic clips ----------

def test_synthetic_clip_builds(monkeypatch):
    monkeypatch.setitem(build_cases.ANNOTATIONS, "Z01", synthetic_annotation())
    out = build_cases.build_case(synthetic_clip())
    assert [s["speaker"] for s in out["segments.json"]] == ["main", "other", "main"]
    assert out["labels.json"]["labels"][0]["expected_question"] == "How much sugar?"
    sugar = out["truth.json"]["ingredients"][1]
    assert sugar["name"] == "sugar" and sugar["expected_amount"] is None


def test_clip_without_annotation_fails():
    with pytest.raises(ValueError, match="no harness annotation"):
        build_cases.build_case(synthetic_clip())


def test_turns_out_of_order_fail(monkeypatch):
    monkeypatch.setitem(build_cases.ANNOTATIONS, "Z01", synthetic_annotation())
    clip = synthetic_clip()
    clip["turns"][1]["turn"] = "T5"
    with pytest.raises(ValueError, match="T1..Tn"):
        build_cases.build_case(clip)


def test_label_on_other_turn_fails(monkeypatch):
    monkeypatch.setitem(build_cases.ANNOTATIONS, "Z01", synthetic_annotation())
    clip = synthetic_clip()
    clip["labels"][0]["turn"] = "T2"
    with pytest.raises(ValueError, match="not a main-speaker turn"):
        build_cases.build_case(clip)


def test_label_on_missing_turn_fails(monkeypatch):
    monkeypatch.setitem(build_cases.ANNOTATIONS, "Z01", synthetic_annotation())
    clip = synthetic_clip()
    clip["labels"][0]["turn"] = "T9"
    with pytest.raises(ValueError):
        build_cases.build_case(clip)


def test_step_on_other_segment_fails(monkeypatch):
    ann = synthetic_annotation()
    ann["steps"] = [[1, 2], [3]]
    monkeypatch.setitem(build_cases.ANNOTATIONS, "Z01", ann)
    with pytest.raises(ValueError, match="non-main"):
        build_cases.build_case(synthetic_clip())


def test_step_count_mismatch_fails(monkeypatch):
    ann = synthetic_annotation()
    ann["steps"] = [[1]]
    monkeypatch.setitem(build_cases.ANNOTATIONS, "Z01", ann)
    with pytest.raises(ValueError, match="step annotations"):
        build_cases.build_case(synthetic_clip())


def test_ask_count_mismatch_fails(monkeypatch):
    monkeypatch.setitem(build_cases.ANNOTATIONS, "Z01", synthetic_annotation())
    clip = synthetic_clip()
    clip["expected_questions"] = []
    with pytest.raises(ValueError, match="expected questions"):
        build_cases.build_case(clip)


def test_annotated_labels_must_match_dataset(monkeypatch):
    ann = synthetic_annotation()
    ann["labels"]["Z01-L2"] = {"step": 0}
    monkeypatch.setitem(build_cases.ANNOTATIONS, "Z01", ann)
    with pytest.raises(ValueError, match="annotated labels"):
        build_cases.build_case(synthetic_clip())


def test_unknown_ingredient_alias_fails(monkeypatch):
    monkeypatch.setitem(build_cases.ANNOTATIONS, "Z01", synthetic_annotation())
    clip = synthetic_clip()
    clip["truth"]["ingredients"][0]["item"] = "unobtainium 1 cup"
    with pytest.raises(ValueError, match="no aliases"):
        build_cases.build_case(clip)


def test_label_ingredient_not_in_truth_fails(monkeypatch):
    ann = synthetic_annotation()
    ann["labels"]["Z01-L1"]["ingredient"] = "ghee"
    monkeypatch.setitem(build_cases.ANNOTATIONS, "Z01", ann)
    with pytest.raises(ValueError, match="not in truth"):
        build_cases.build_case(synthetic_clip())


def test_repeated_label_ids_fail(monkeypatch):
    # regression: set comparison hid a label id given twice in the dataset
    monkeypatch.setitem(build_cases.ANNOTATIONS, "Z01", synthetic_annotation())
    clip = synthetic_clip()
    clip["labels"].append(dict(clip["labels"][0]))
    with pytest.raises(ValueError, match="repeated label ids"):
        build_cases.build_case(clip)


def test_order_correction_after_step_out_of_range_fails(monkeypatch):
    # regression: after_step was never range-checked
    ann = synthetic_annotation()
    ann["labels"]["Z01-L1"] = {"correction": {"kind": "order", "ingredient": "sugar", "after_step": 5}}
    monkeypatch.setitem(build_cases.ANNOTATIONS, "Z01", ann)
    clip = synthetic_clip()
    clip["labels"][0]["action"] = "keep_correction_only"
    clip["expected_questions"] = []
    with pytest.raises(ValueError, match="after_step"):
        build_cases.build_case(clip)


def test_unknown_correction_kind_fails(monkeypatch):
    ann = synthetic_annotation()
    ann["labels"]["Z01-L1"] = {"correction": {"kind": "rename", "ingredient": "sugar"}}
    monkeypatch.setitem(build_cases.ANNOTATIONS, "Z01", ann)
    clip = synthetic_clip()
    clip["labels"][0]["action"] = "keep_correction_only"
    clip["expected_questions"] = []
    with pytest.raises(ValueError, match="correction kind"):
        build_cases.build_case(clip)


# ---------- build_all: missing / extra / repeated clips ----------

def test_build_all_missing_clip_fails(tmp_path):
    lines = build_cases.DATASET.read_text(encoding="utf-8").splitlines()
    path = tmp_path / "clips.jsonl"
    path.write_text("\n".join(lines[1:]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="annotated clips"):
        build_cases.build_all(path)


def test_build_all_extra_clip_fails(tmp_path):
    lines = build_cases.DATASET.read_text(encoding="utf-8").splitlines()
    path = tmp_path / "clips.jsonl"
    path.write_text("\n".join(lines + [json.dumps(synthetic_clip())]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="annotated clips"):
        build_cases.build_all(path)


def test_build_all_repeated_clip_fails(tmp_path):
    # regression: a clip given twice passed the set check and one copy was silently dropped
    lines = build_cases.DATASET.read_text(encoding="utf-8").splitlines()
    path = tmp_path / "clips.jsonl"
    path.write_text("\n".join(lines + lines[:1]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="repeated clip ids"):
        build_cases.build_all(path)


def test_build_all_skips_blank_lines_and_is_deterministic(tmp_path):
    lines = build_cases.DATASET.read_text(encoding="utf-8").splitlines()
    path = tmp_path / "clips.jsonl"
    path.write_text("\n\n".join(lines) + "\n\n", encoding="utf-8")
    assert build_cases.build_all(path) == build_cases.build_all()


# ---------- --check ----------

def test_check_passes_on_committed_cases(capsys):
    assert build_cases.main(["--check"]) == 0
    assert "0 problem(s)" in capsys.readouterr().out


def test_check_finds_altered_missing_and_extra_files(tmp_path):
    copy = tmp_path / "cases"
    shutil.copytree(REAL_CASES, copy)
    built = build_cases.build_all()
    assert build_cases.check_cases(built, copy) == []

    labels = copy / "C03" / "labels.json"
    labels.write_text(labels.read_text(encoding="utf-8") + " ", encoding="utf-8")
    (copy / "C05" / "truth.json").unlink()
    (copy / "C99").mkdir()
    problems = build_cases.check_cases(built, copy)
    assert len(problems) == 3
    assert any(p.startswith("differs") and "C03" in p for p in problems)
    assert any(p.startswith("missing") and "C05" in p for p in problems)
    assert any(p.startswith("extra case folder") and "C99" in p for p in problems)


def test_check_cli_fails_on_altered_copy(tmp_path, monkeypatch, capsys):
    copy = tmp_path / "cases"
    shutil.copytree(REAL_CASES, copy)
    seg = copy / "C01" / "segments.json"
    seg.write_text(seg.read_text(encoding="utf-8").replace('"main"', '"other"', 1), encoding="utf-8")
    monkeypatch.setattr(build_cases, "CASES", copy)
    assert build_cases.main(["--check"]) == 1
    assert "1 problem(s)" in capsys.readouterr().out


def test_check_on_missing_folder_reports_every_file(tmp_path):
    built = build_cases.build_all()
    problems = build_cases.check_cases(built, tmp_path / "nowhere")
    assert len(problems) == 3 * len(built)
    assert all(p.startswith("missing") for p in problems)


def test_write_creates_folders_and_matches_committed(tmp_path, monkeypatch):
    target = tmp_path / "new" / "cases"
    monkeypatch.setattr(build_cases, "CASES", target)
    assert build_cases.main([]) == 0
    for d in sorted(REAL_CASES.iterdir()):
        if d.is_dir() and (d / "truth.json").exists():
            for name in ["segments.json", "truth.json", "labels.json"]:
                assert (target / d.name / name).read_bytes() == (d / name).read_bytes()
