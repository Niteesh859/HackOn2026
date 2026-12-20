"""A2 and A5. Mutate a private snapshot, commit once after validation."""
from datetime import datetime, timezone
from uuid import uuid4


class Problem(Exception):
    def __init__(self, code, status=422):
        self.code, self.status = code, status


def require(condition, code="INVALID_INPUT", status=422):
    if not condition:
        raise Problem(code, status)


def now():
    return datetime.now(timezone.utc).isoformat()


def text(value, limit=500):
    require(isinstance(value, str) and 0 < len(value.strip()) <= limit)
    require(not any(0xD800 <= ord(c) <= 0xDFFF for c in value))
    return value.strip()


def create(owner, body):
    """A2 cases: supported audio, invalid metadata, missing optional title."""
    require(set(body) <= {"title", "contentType", "fileSize", "fileName"})
    mime = body.get("contentType")
    require(mime in ("audio/mpeg", "audio/wav", "audio/mp4", "audio/webm"),
            "INVALID_FILE_TYPE", 415)
    size = body.get("fileSize")
    require(type(size) is int and size > 0)
    require(size <= 25 * 1024 * 1024, "FILE_TOO_LARGE", 413)
    return dict(recipeId=uuid4().hex, ownerId=owner, version=1, createdAt=now(),
                title=text(body.get("title", "Untitled recipe"), 120),
                contentType=mime, fileSize=size, status="AWAITING_UPLOAD",
                visibility="private", openQuestionCount=0)


def authorize(row, user, write=False):
    """A1 cases: missing, owner, public reader, forbidden write, hidden private."""
    require(row and row["status"] != "DELETING", "RECIPE_NOT_FOUND", 404)
    if row["ownerId"] != user:
        require(row["visibility"] == "public", "RECIPE_NOT_FOUND", 404)
        require(not write, "ACCESS_DENIED", 403)


def view(row, user, summary=False):
    keys = "recipeId title status visibility createdAt publishedAt version".split()
    if not summary:
        keys += ["steps", "ingredients", "highlights"]
    if row["ownerId"] == user:
        keys += ["openQuestionCount", "errorCode"]
        if not summary:
            keys.append("questions")
    result = {k: row[k] for k in keys if k in row} | {"isOwner": row["ownerId"] == user}
    if "questions" in result:
        result["questions"] = [{k: v for k, v in q.items() if k != "ingredientIndex"}
                               for q in result["questions"]]
    return result


def answer(row, body):
    """A5 cases: unknown, resolved, invalid, skipped, answered, last question."""
    require(set(body) <= {"version", "questionId", "action", "answer"})
    q = next((q for q in row.get("questions", [])
              if q["questionId"] == body.get("questionId")), None)
    require(q, "QUESTION_NOT_FOUND", 404)
    require(q["status"] == "OPEN", "QUESTION_ALREADY_RESOLVED", 409)
    require(row["status"] == "NEEDS_INPUT", "INVALID_STATE", 409)
    line = next(s for s in row["steps"] if s["id"] == q["stepId"])
    if body.get("action") == "skip":
        require("answer" not in body or body["answer"] is None or
                isinstance(body["answer"], str))
        q["status"] = "SKIPPED"
        line["uncertain"] = True
    else:
        require(body.get("action") == "answer")
        value = text(body.get("answer"), 160)
        if "ingredientIndex" in q:
            # DynamoDB reads numeric attributes as Decimal. A4 validated this index.
            index = int(q["ingredientIndex"])
            row["ingredients"][index] = text(f"{value} {row['ingredients'][index]}")
        q.update(status="ANSWERED", answer=value)
        line["text"] = q["template"].replace("{answer}", value)
        line["uncertain"] = False
    row["openQuestionCount"] -= 1
    if not row["openQuestionCount"]:
        row["status"] = "READY"


def edit(row, body):
    """A2 cases: edit reviewed content, finalise, publish, hide, invalid state."""
    fields = set(body) - {"version"}
    state = row["status"]
    if fields == {"visibility"}:
        require(state == "FINALISED", "INVALID_STATE", 409)
        visibility = body["visibility"]
        require(visibility in ("private", "public"))
        row["visibility"] = visibility
        if visibility == "public":
            row.setdefault("publishedAt", now())
        else:
            row.pop("publishedAt", None)
    elif fields == {"finalise"} and body["finalise"] is True:
        require(state == "READY", "INVALID_STATE", 409)
        row["status"] = "FINALISED"
    else:
        require(state in ("READY", "FINALISED"), "INVALID_STATE", 409)
        require(fields and fields <= {"title", "ingredients", "highlights", "steps"})
        for key in fields:
            value = body[key]
            if key == "title":
                row[key] = text(value, 120)
            elif key == "steps":
                require(isinstance(value, dict) and value and
                        set(value) <= {s["id"] for s in row["steps"]})
                for step in row["steps"]:
                    if step["id"] in value:
                        step["text"] = text(value[step["id"]])
            else:
                require(isinstance(value, list) and len(value) <= 50)
                row[key] = [text(v) for v in value]
        row.update(status="READY", visibility="private")
        row.pop("publishedAt", None)
