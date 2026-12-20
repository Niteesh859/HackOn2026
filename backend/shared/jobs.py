"""A4. Agent receives an object key and returns structured recipe data only."""
from datetime import datetime, timedelta, timezone
from .recipes import require, text, Problem, now
from . import storage

# Codes an agent may raise as `exc.error_code` (agent.pipeline.AgentError); any other failure
# is PROCESSING_FAILED. NO_SPEECH and NOT_A_RECIPE added 2026-12-20 (context/decisions.md).
AGENT_ERROR_CODES = ("NO_SPEECH", "NOT_A_RECIPE", "INVALID_AGENT_OUTPUT")


def package(result):
    """Cases: no gaps, mapped gaps, malformed or duplicate targets."""
    require(isinstance(result, dict))
    out = {"title": text(result.get("title"), 120)}
    for field in ("steps", "ingredients", "highlights", "questions"):
        values = result.get(field)
        require(isinstance(values, list) and len(values) <= 50)
        out[field] = [] if field in ("steps", "questions") else [text(v) for v in values]
    ids, targets, questions = set(), set(), set()
    ingredient_targets = set()
    for step in result["steps"]:
        require(isinstance(step, dict))
        sid = text(step.get("id"), 40)
        require(sid not in ids)
        ids.add(sid)
        out["steps"].append(dict(id=sid, text=text(step.get("text"))))
    require(ids)
    for q in result["questions"]:
        require(isinstance(q, dict))
        sid, qid = text(q.get("stepId"), 40), text(q.get("questionId"), 40)
        template = text(q.get("template"))
        require(sid in ids and sid not in targets and qid not in questions
                and template.count("{answer}") == 1)
        targets.add(sid)
        questions.add(qid)
        out["questions"].append(dict(stepId=sid, questionId=qid, template=template,
                                     prompt=text(q.get("prompt")), status="OPEN"))
        if "ingredientIndex" in q:
            index = q["ingredientIndex"]
            require(type(index) is int and 0 <= index < len(out["ingredients"])
                    and index not in ingredient_targets)
            ingredient_targets.add(index)
            out["questions"][-1]["ingredientIndex"] = index
    for step in out["steps"]:
        step["uncertain"] = step["id"] in targets
    import json
    require(len(json.dumps(out, ensure_ascii=False).encode()) <= 200000)
    return out | dict(openQuestionCount=len(targets),
                      status="NEEDS_INPUT" if targets else "READY")


def recover_timeout(db, row):
    """A4 cases: active worker, abandoned claim, concurrent completion."""
    if row["status"] != "PROCESSING" or not row.get("startedAt"):
        return row
    started = datetime.fromisoformat(row["startedAt"])
    if datetime.now(timezone.utc) < started + timedelta(minutes=16):
        return row
    row.update(status="FAILED", errorCode="PROCESSING_TIMEOUT")
    try:
        db.save(row)
    except Problem as exc:
        if exc.code != "VERSION_CONFLICT":
            raise
        return db.get(row["recipeId"])
    return row


def process(db, rid, agent, bucket=None, retry=False, expected_version=None):
    """Cases: duplicate event, deleted record, conditional claim, bad output, success.

    Failure codes: invalid upload -> INVALID_UPLOAD; result fails package() -> INVALID_AGENT_OUTPUT;
    agent raises with error_code in AGENT_ERROR_CODES -> that code; any other exception -> PROCESSING_FAILED.
    """
    row = db.get(rid)
    if not row or row["status"] != ("FAILED" if retry else "AWAITING_UPLOAD"):
        return
    if expected_version is not None and row["version"] != expected_version:
        return
    row["startedAt"] = now()
    row["status"] = "PROCESSING"
    row.pop("errorCode", None)
    db.save(row)
    archived = False
    try:
        if bucket:
            storage.verify(bucket, row)
        result = agent(recipeId=rid, audioKey=storage.key(row))
        validated = package(result)
        if bucket:
            archive_version = storage.archive(bucket, row, validated)
            archived = True
        row.update(validated)
    except Problem as exc:
        row.update(status="FAILED", errorCode=(
            "INVALID_UPLOAD" if exc.code == "INVALID_UPLOAD" else "INVALID_AGENT_OUTPUT"))
    except Exception as exc:
        code = getattr(exc, "error_code", None)
        row.update(status="FAILED",
                   errorCode=code if code in AGENT_ERROR_CODES else "PROCESSING_FAILED")
    try:
        db.save(row)
    except Problem:
        current = db.get(rid)
        if archived and (not current or current["status"] == "DELETING"):
            storage.discard(bucket, storage.result_key(row), archive_version)
        raise
