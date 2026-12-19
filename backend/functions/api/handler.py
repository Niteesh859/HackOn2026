"""A1–A5 HTTP boundary. Demo mode must be explicitly selected."""
import json
from pathlib import Path
from flask import Flask, request, g, Response, url_for
from werkzeug.exceptions import HTTPException
from botocore.exceptions import BotoCoreError, ClientError
from backend.shared import recipes as rules, jobs, config, auth, storage
from backend.shared.recipes import Problem, require
from backend.shared.recipes_table import Memory


def body():
    data = request.get_json()
    require(isinstance(data, dict))
    return data


def create_app(demo=False):
    app = Flask(__name__)
    if demo:
        db, bucket = Memory(), None
        recordings = {}
        origin = "http://localhost:5173"
        app.config["TRUSTED_HOSTS"] = ["localhost", "127.0.0.1"]
        fixture = Path(__file__).resolve().parents[3] / "tests/fixtures/sample-recipe.json"
    else:
        client_id, origin = config.settings()
        db, bucket = config.resources()

    @app.before_request
    def authenticate():
        if request.method == "OPTIONS":
            return
        request.max_content_length = 25 * 1024 * 1024 if request.endpoint == "upload" else 300000
        header = request.headers.get("Authorization", "")
        require(header.startswith("Bearer ") and header[7:], "INVALID_TOKEN", 401)
        token = header[7:]
        if demo:
            require(token in ("demo-a", "demo-b"), "INVALID_TOKEN", 401)
            g.user = token
        else:
            g.user = auth.identity(token, client_id)

    @app.after_request
    def headers(response):
        response.headers.update({"Cache-Control": "no-store", "Access-Control-Allow-Origin": origin,
                                 "Access-Control-Allow-Headers": "Authorization, Content-Type, If-None-Match",
                                 "Access-Control-Allow-Methods": "GET, POST, PATCH, DELETE, PUT, OPTIONS"})
        return response

    @app.errorhandler(Problem)
    def problem(exc):
        return {"error": {"code": exc.code}}, exc.status

    @app.errorhandler(BotoCoreError)
    @app.errorhandler(ClientError)
    def service_error(exc):
        code = getattr(exc, "response", {}).get("Error", {}).get("Code")
        app.logger.warning("AWS request failed (%s)", code or type(exc).__name__)
        if code in {"ThrottlingException", "TooManyRequestsException"}:
            return {"error": {"code": "RATE_LIMITED"}}, 429
        return {"error": {"code": "SERVICE_UNAVAILABLE"}}, 503

    @app.errorhandler(HTTPException)
    def http_error(exc):
        return {"error": {"code": exc.name.upper().replace(" ", "_")}}, exc.code

    def load(rid, write=False):
        row = db.get(rid)
        rules.authorize(row, g.user, write)
        return row

    def upload_details(row):
        """A3 cases: initial link or renewed link for the same pending upload."""
        rid = row["recipeId"]
        url = (url_for("upload", rid=rid, _external=True) if demo
               else storage.link(bucket, row, True))
        required = {"Content-Type": row["contentType"]}
        if not demo:
            required["If-None-Match"] = "*"
        return dict(uploadUrl=url, uploadMethod="PUT", requiredHeaders=required)

    @app.post("/recipes")
    def create():
        row = rules.create(g.user, body())
        details = upload_details(row)
        db.save(row)
        return {"data": rules.view(row, g.user) | details}, 201

    @app.post("/recipes/<rid>/upload-url")
    def renew(rid):
        row = load(rid, True)
        require(row["status"] == "AWAITING_UPLOAD", "INVALID_STATE", 409)
        return {"data": rules.view(row, g.user) | upload_details(row)}

    if demo:
        @app.put("/local/audio/<rid>")
        def upload(rid):
            row = load(rid, True)
            require(row["status"] == "AWAITING_UPLOAD", "INVALID_STATE", 409)
            require(request.content_type == row["contentType"] and
                    request.content_length == row["fileSize"], "INVALID_UPLOAD")
            recordings[rid] = request.get_data()
            jobs.process(db, rid, lambda **_: json.loads(fixture.read_text(encoding="utf8")))
            return "", 204

    @app.get("/recipes", defaults={"public": False})
    @app.get("/recipes/public", defaults={"public": True})
    def listing(public):
        rows = db.listing(g.user, public)
        if not public:
            rows = [jobs.recover_timeout(db, row) for row in rows]
            rows = [row for row in rows if row and row["status"] != "DELETING"]
        rows.sort(key=lambda r: r["publishedAt" if public else "createdAt"], reverse=True)
        return {"data": [rules.view(r, g.user, True) for r in rows]}

    @app.get("/recipes/<rid>")
    def detail(rid):
        row = jobs.recover_timeout(db, load(rid))
        rules.authorize(row, g.user)
        return {"data": rules.view(row, g.user)}

    @app.get("/recipes/<rid>/audio")
    def playback(rid):
        row = load(rid, True)
        require(row["status"] != "AWAITING_UPLOAD", "AUDIO_NOT_READY", 409)
        if demo:
            return Response(recordings[rid], mimetype=row["contentType"])
        return {"data": {"audioUrl": storage.link(bucket, row, False)}}

    @app.patch("/recipes/<rid>")
    @app.post("/recipes/<rid>/answers")
    def update(rid):
        row, data = load(rid, True), body()
        require(type(data.get("version")) is int and data["version"] == row["version"],
                "VERSION_CONFLICT", 409)
        operation = rules.answer if request.method == "POST" else rules.edit
        operation(row, data)
        db.save(row)
        return {"data": rules.view(row, g.user)}

    @app.delete("/recipes/<rid>")
    def delete(rid):
        row = db.get(rid)
        if not (row and row["status"] == "DELETING" and row["ownerId"] == g.user):
            rules.authorize(row, g.user, True)
            row.update(status="DELETING", visibility="private")
            db.save(row)
        if demo:
            recordings.pop(rid, None)
        else:
            storage.remove(bucket, row)
        db.remove(rid)
        return "", 204

    return app
