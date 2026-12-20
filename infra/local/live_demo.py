"""Live demo page on the local stack: record or pick audio, watch the worker Lambda turn it into a recipe.

    python infra/local/live_demo.py            # real hearing (Fish Audio, paid) + real model (OpenRouter free)
    python infra/local/live_demo.py --replay   # no outside calls: a saved clip replays (it_agent), free

Then open http://127.0.0.1:8077. Needs Docker (moto, infra/local/docker-compose.yml).

What runs, all on this machine except Fish and OpenRouter:
- the real Flask API (create_app()) at /api, signed in as one local Cognito user (moto),
- the real worker Lambda ZIP (backend + agent) in a Python 3.12 Lambda container,
- /local/* helpers for the page: the upload goes through the API's presigned S3 URL, then the
  S3 event is delivered to the worker in a background thread (stack.deliver, see stack.py).

Real mode passes FISH_AUDIO_API_KEY, OPENROUTER_API_KEY and OPENROUTER_MODEL (from the env or the
repo .env, nothing else is read) into the local Lambda only. Recordings up to ~3 minutes: moto
stops waiting for a Lambda after 300 s.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
import stack  # noqa: E402

PAGE = HERE / "live_demo.html"
PORT = 8077
USER = "you"
REQUIRED = ("FISH_AUDIO_API_KEY", "OPENROUTER_API_KEY", "OPENROUTER_MODEL")
OPTIONAL = ("FISH_ASR_LANGUAGE", "FISH_ASR_MODEL", "FISH_TIMEOUT_SECONDS", "OPENROUTER_BASE_URL", "MODEL_TEMPERATURE")
REPLAY_CLIPS = ("C01", "C04")

# browser / file types -> the four the backend accepts (backend/shared/recipes.py create)
TYPES = {
    "audio/mpeg": "audio/mpeg", "audio/mp3": "audio/mpeg",
    "audio/wav": "audio/wav", "audio/x-wav": "audio/wav", "audio/wave": "audio/wav", "audio/vnd.wave": "audio/wav",
    "audio/mp4": "audio/mp4", "audio/x-m4a": "audio/mp4", "audio/m4a": "audio/mp4", "video/mp4": "audio/mp4",
    "audio/webm": "audio/webm", "video/webm": "audio/webm",
}
EXTENSIONS = {"mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4", "mp4": "audio/mp4", "webm": "audio/webm"}


def normalise_type(content_type: str | None, filename: str | None = None) -> str | None:
    """The backend content type for an upload, or None if the backend cannot take it.

    Cases:
    - parameters dropped, case ignored ("audio/webm;codecs=opus" -> audio/webm)
    - aliases (audio/x-wav, audio/x-m4a, audio/mp3, video/webm ...) -> the backend's name
    - empty, octet-stream or unknown type -> decided by the filename extension (.mp3 .wav .m4a .mp4 .webm)
    - neither known (e.g. audio/ogg from .ogg) -> None
    """
    base = (content_type or "").split(";")[0].strip().lower()
    if base in TYPES:
        return TYPES[base]
    ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    return EXTENSIONS.get(ext)


class Jobs:
    """Background deliveries of the S3 event to the worker, one per recipe.

    Cases: started -> state running; worker returned -> done; worker or delivery raised -> error
    with the message; unknown recipe -> None.
    """

    def __init__(self, deliver=stack.deliver):
        self._deliver = deliver
        self._jobs: dict[str, dict] = {}
        self._lock = threading.Lock()

    def start(self, rid: str, key: str) -> None:
        job = dict(state="running", started=time.time(), seconds=None, error=None)
        with self._lock:
            self._jobs[rid] = job

        def work():
            try:
                self._deliver(key)
                job["state"] = "done"
            except Exception as exc:  # noqa: BLE001 - shown on the page
                job.update(state="error", error=str(exc)[:500])
            job["seconds"] = round(time.time() - job["started"], 1)
        threading.Thread(target=work, daemon=True).start()

    def get(self, rid: str) -> dict | None:
        with self._lock:
            job = self._jobs.get(rid)
        if job is None:
            return None
        seconds = job["seconds"] if job["seconds"] is not None else round(time.time() - job["started"], 1)
        return dict(state=job["state"], seconds=seconds, error=job["error"])


def worker_log(rid: str) -> list[str]:
    """Lines of every worker invocation whose log mentions this recipe (moto CloudWatch Logs).

    Cases: no log group yet -> []; invocations for other recipes -> left out.
    """
    import boto3
    logs = boto3.client("logs")
    group = f"/aws/lambda/{stack.FUNCTION}"
    try:
        streams = logs.describe_log_streams(logGroupName=group)["logStreams"]
    except logs.exceptions.ResourceNotFoundException:
        return []
    out = []
    for s in streams:
        lines = [e["message"] for e in logs.get_log_events(logGroupName=group, logStreamName=s["logStreamName"])["events"]]
        if any(rid in line for line in lines):
            out += lines
    return out


def make_app(api_app, token: str, mode: str, jobs: Jobs, replay_clip: str = "C01"):
    """The page and its /local/* helpers. api_app is the backend's create_app(), mounted at /api.

    /local/start cases:
    - empty body -> 400; type the backend cannot take -> 415 with the accepted list
    - API refuses (e.g. over 25 MB) -> its status and error passed through
    - otherwise: POST /recipes, PUT to the presigned URL, deliver in the background -> 201 {recipeId}
    - replay mode: the bytes uploaded are the saved clip's scenario (your audio stays on this machine)
    """
    from flask import Flask, jsonify, request, send_file
    from werkzeug.middleware.dispatcher import DispatcherMiddleware

    page = Flask("live_demo")
    api = api_app.test_client()
    auth = {"Authorization": f"Bearer {token}"}

    @page.get("/")
    def index():
        return send_file(PAGE)

    @page.get("/local/session")
    def session():
        return jsonify(token=token, mode=mode, replayClip=replay_clip if mode == "replay" else None)

    @page.post("/local/start")
    def start():
        body = request.get_data()
        if not body:
            return jsonify(error="EMPTY_UPLOAD"), 400
        ctype = normalise_type(request.headers.get("Content-Type"), request.args.get("filename"))
        if ctype is None:
            return jsonify(error="INVALID_FILE_TYPE", accepted=sorted(set(EXTENSIONS))), 415
        if mode == "replay":
            body = f"it:{replay_clip}".encode()
        title = (request.args.get("title") or "").strip()[:120] or "Live demo recording"
        r = api.post("/recipes", headers=auth, json=dict(contentType=ctype, fileSize=len(body), title=title))
        if r.status_code != 201:
            err = (r.json or {}).get("error") or {}
            return jsonify(error=err.get("code", "CREATE_FAILED") if isinstance(err, dict) else str(err)), r.status_code
        created = r.json["data"]
        put = urllib.request.Request(created["uploadUrl"], data=body, method="PUT", headers=created["requiredHeaders"])
        with urllib.request.urlopen(put, timeout=60):
            pass
        rid = created["recipeId"]
        jobs.start(rid, f"audio/{rid}")
        return jsonify(recipeId=rid, contentType=ctype, bytes=len(body)), 201

    @page.get("/local/job/<rid>")
    def job(rid):
        found = jobs.get(rid)
        return (jsonify(found), 200) if found else (jsonify(error="UNKNOWN_JOB"), 404)

    @page.get("/local/log/<rid>")
    def log(rid):
        return jsonify(lines=worker_log(rid))

    page.wsgi_app = DispatcherMiddleware(page.wsgi_app, {"/api": api_app.wsgi_app})
    return page


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--replay", action="store_true", help="no outside calls: a saved clip replays")
    parser.add_argument("--clip", choices=REPLAY_CLIPS, default="C01", help="replay clip (C01 has questions, C04 none)")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args(argv)

    if args.replay:
        mode, handler, lambda_env = "replay", "it_agent:generate", {}
    else:
        keys = stack.read_keys(REQUIRED + OPTIONAL)
        missing = [n for n in REQUIRED if n not in keys]
        if missing:
            sys.exit(f"missing in env or .env: {', '.join(missing)} (or run with --replay)")
        mode, handler, lambda_env = "live", "agent.pipeline:generate", keys

    print("starting moto (Docker) ...", flush=True)
    stack.start()
    stack.reset()
    stack.local_env()  # after reading the keys: this removes them from this process
    print("building the worker ZIP and creating the stack ...", flush=True)
    made = stack.create(agent_handler=handler, lambda_env=lambda_env, with_fakes=args.replay, users=(USER,))

    from backend.functions.api.handler import create_app
    app = make_app(create_app(), made["tokens"][USER], mode, Jobs(), args.clip)
    print(f"\n  Andaaz Se live demo ({mode}): http://127.0.0.1:{args.port}\n", flush=True)
    app.run(host="127.0.0.1", port=args.port, threaded=True)


if __name__ == "__main__":
    main()
