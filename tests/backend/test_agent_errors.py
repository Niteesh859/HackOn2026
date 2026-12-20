"""A4: an agent failure's error_code reaches the recipe row (NO_SPEECH, NOT_A_RECIPE added 2026-12-20)."""
import pytest
from backend.shared import jobs, recipes
from backend.shared.recipes_table import Memory

META = {"fileSize": 3, "contentType": "audio/mpeg"}


class Coded(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.error_code = code


def run(agent):
    db = Memory()
    row = recipes.create("a", META)
    db.save(row)
    jobs.process(db, row["recipeId"], agent)
    return db.get(row["recipeId"])


def raising(exc):
    def agent(**_):
        raise exc
    return agent


@pytest.mark.parametrize("code", ["NO_SPEECH", "NOT_A_RECIPE", "INVALID_AGENT_OUTPUT"])
def test_known_agent_code_is_recorded(code):
    row = run(raising(Coded(code)))
    assert row["status"] == "FAILED" and row["errorCode"] == code


@pytest.mark.parametrize("code", ["PROCESSING_FAILED", "INVALID_UPLOAD", "DROP_TABLE", None, 7])
def test_unknown_or_reserved_code_is_processing_failed(code):
    row = run(raising(Coded(code)))
    assert row["errorCode"] == "PROCESSING_FAILED"


def test_plain_exception_is_still_processing_failed():
    assert run(raising(RuntimeError("bug")))["errorCode"] == "PROCESSING_FAILED"


def test_failed_with_agent_code_can_be_retried():
    db = Memory()
    row = recipes.create("a", META)
    db.save(row)
    rid = row["recipeId"]
    jobs.process(db, rid, raising(Coded("NO_SPEECH")))
    sample = {"title": "T", "ingredients": [], "highlights": [], "questions": [],
              "steps": [{"id": "s1", "text": "Boil."}]}
    jobs.process(db, rid, lambda **_: sample, retry=True)
    row = db.get(rid)
    assert row["status"] == "READY" and "errorCode" not in row


def test_real_agent_error_class_maps_through():
    AgentError = pytest.importorskip("agent.pipeline").AgentError  # skipped without agent deps
    assert run(raising(AgentError("not_a_recipe")))["errorCode"] == "NOT_A_RECIPE"
    assert run(raising(AgentError("transcription_failed")))["errorCode"] == "PROCESSING_FAILED"
