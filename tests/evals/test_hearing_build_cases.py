"""evals/hearing/build_cases.py: every term and label phrase sits in its turn; --check catches drift."""

import copy
import json
import shutil
from pathlib import Path

import pytest

from evals.hearing import build_cases as bc

CASES = Path(__file__).resolve().parents[2] / "evals" / "hearing" / "cases"


def clips():
    return {c["id"]: c for c in bc.load_clips()}


def terms():
    return bc.load_terms()["clips"]


def test_every_term_occurs_in_its_turn_and_ids_are_unique():
    built = {cid: json.loads(text) for cid, text in bc.build_all().items()}
    assert sorted(built) == [f"C{i:02d}" for i in range(1, 13)]
    for case in built.values():
        text = {t["n"]: t["text"] for t in case["turns"]}
        ids = [t["id"] for t in case["terms"]]
        assert len(ids) == len(set(ids)) and 8 <= len(ids) <= 16
        for t in case["terms"]:
            assert bc.contains(text[t["turn"]], t["text"]) and t["variants"][0] == t["text"]
        for e in case["evidence"]:
            assert bc.contains(text[e["turn"]], e["phrase"])


def test_roles_solo_and_evidence_follow_the_dataset():
    c01 = json.loads(bc.build_all()["C01"])
    assert [t["role"] for t in c01["turns"]][:2] == ["main", "other"] and not c01["solo"]
    assert [e["label_id"] for e in c01["evidence"]] == ["C01-L1", "C01-L2", "C01-L3", "C01-L4"]
    assert json.loads(bc.build_all()["C04"])["solo"]
    assert json.loads(bc.build_all()["C11"])["evidence"] == []


def test_term_not_spoken_in_its_turn_fails_loudly():
    bad = copy.deepcopy(terms()["C01"])
    bad[0]["text"] = "teen cup"  # turn 1 says "dedh cup"
    with pytest.raises(ValueError, match="C01-t1.*does not occur in turn 1"):
        bc.build_case(clips()["C01"], bad)


def test_partial_word_does_not_count_as_spoken():
    bad = [{"turn": 3, "category": "amount", "text": "thod", "variants": []}]  # "thoda" is spoken
    with pytest.raises(ValueError, match="does not occur"):
        bc.build_case(clips()["C01"], bad)


@pytest.mark.parametrize("change,msg", [
    ({"category": "spice"}, "category"),
    ({"turn": 99}, "turn 99"),
    ({"category": "cue"}, "not inside an F label"),
    ({"extra": 1}, "unknown keys"),
])
def test_malformed_terms_are_refused(change, msg):
    bad = copy.deepcopy(terms()["C01"])
    bad[0].update(change)
    with pytest.raises(ValueError, match=msg):
        bc.build_case(clips()["C01"], bad)


def test_check_passes_on_generated_cases_and_fails_on_an_altered_copy(tmp_path):
    built = bc.build_all()
    assert bc.check_cases(built, CASES) == []
    copy_dir = tmp_path / "cases"
    shutil.copytree(CASES, copy_dir)
    p = copy_dir / "C02.json"
    p.write_text(p.read_text(encoding="utf-8").replace("dedh cup", "do cup", 1), encoding="utf-8")
    (copy_dir / "C99.json").write_text("{}", encoding="utf-8")
    problems = bc.check_cases(built, copy_dir)
    assert problems == [f"differs {p}", f"extra {copy_dir / 'C99.json'}"]
    assert bc.main(["--check"], cases_dir=copy_dir) == 1
