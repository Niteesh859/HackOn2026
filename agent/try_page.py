"""Try the agent on one recording from your laptop and inspect every output. Not part of the app.

    agent/.venv/bin/python -m agent.try_page          # then open http://127.0.0.1:8078

Pick or record audio; the page shows the raw Fish result, the prepared segments, the recipe file
(v2), the backend shape (agent.pipeline.to_backend) and how long each step took. No AWS, no app:
hearing is Fish Audio (paid per audio minute, FISH_AUDIO_API_KEY), the model is OpenRouter
(OPENROUTER_API_KEY, OPENROUTER_MODEL); both read from the env or the repo .env.
"Transcript only" stops after hearing (no model call).
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from . import config
from .contracts import _default_prepare, _fish_bytes_fn, build_recipe_from_segments
from .hear import HearError
from .pipeline import to_backend
from .schema import PipelineFailure

PAGE = Path(__file__).resolve().parent / "try_page.html"
PORT = 8078
MAX_BYTES = 25 * 1024 * 1024  # the app's upload limit


def run(data: bytes, filename: str, *, transcript_only: bool = False, hear_bytes_fn=None,
        prepare_fn=None, call_model=None) -> dict:
    """One recording through hear -> prepare -> extract -> check, keeping every intermediate output.

    Returns {"ok", "stage", "seconds": {step: s}, "raw", "segments", "recipe", "backend", "error"}.

    Cases:
    - success -> ok True, stage "done", all outputs filled
    - transcript_only -> ok True, stage "transcript", no model call, recipe/backend None
    - Fish fails -> ok False, stage "hear", error = its detail
    - transcript malformed -> ok False, stage "prepare"
    - too little speech / not a recipe / invalid model output twice -> ok False, stage "extract",
      error "<reason>: <detail>", raw and segments still returned
    - FISH_AUDIO_API_KEY or model settings missing -> ConfigError propagates (the page shows it)
    """
    out = dict(ok=False, stage="hear", seconds={}, raw=None, segments=None, recipe=None, backend=None, error=None)
    hear = hear_bytes_fn or _fish_bytes_fn(config.load())
    t = time.monotonic()
    try:
        out["raw"] = hear(data, filename)
    except HearError as exc:
        out["error"] = getattr(exc, "detail", None) or str(exc)
        return out
    finally:
        out["seconds"]["hear"] = round(time.monotonic() - t, 2)

    out["stage"] = "prepare"
    t = time.monotonic()
    try:
        segments = (prepare_fn or _default_prepare())(out["raw"])
    except ValueError as exc:
        out["error"] = f"could not read the transcript: {exc}"
        return out
    finally:
        out["seconds"]["prepare"] = round(time.monotonic() - t, 3)
    out["segments"] = [s.model_dump() for s in segments]
    if transcript_only:
        out.update(ok=True, stage="transcript")
        return out

    out["stage"] = "extract"
    if call_model is None:
        config.load().require_model_id()  # fail before the model call, with the variable's name
    t = time.monotonic()
    try:
        recipe = build_recipe_from_segments(segments, "try", call_model=call_model)
    except PipelineFailure as exc:
        out["error"] = f"{exc.reason}: {exc.detail}"
        return out
    finally:
        out["seconds"]["extract_check"] = round(time.monotonic() - t, 2)
    out.update(ok=True, stage="done", recipe=recipe.model_dump(), backend=to_backend(recipe))
    return out


def make_server(port: int = PORT, runner=run, host: str = "127.0.0.1"):
    """A stdlib HTTP server: GET / -> the page; POST /run?filename=&transcript_only=1, audio as the body.

    Cases: unknown path -> 404; empty body -> 400; over 25 MB -> 413 (body not read);
    setup missing (ConfigError) -> 400 with the message; otherwise 200 with run()'s result
    (failures inside the pipeline are a 200 with ok false).
    """
    import json
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, obj) -> None:
            self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self):
            if urlparse(self.path).path != "/":
                return self._json(404, {"error": "not found"})
            self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")

        def do_POST(self):
            url = urlparse(self.path)
            if url.path != "/run":
                return self._json(404, {"error": "not found"})
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BYTES:
                self.close_connection = True
                return self._json(413, {"error": "over 25 MB"})
            data = self.rfile.read(size) if size else b""
            if not data:
                return self._json(400, {"error": "empty upload"})
            query = parse_qs(url.query)
            filename = (query.get("filename", [""])[0] or "recording").strip() or "recording"
            try:
                result = runner(data, filename, transcript_only=query.get("transcript_only", [""])[0] == "1")
            except config.ConfigError as exc:
                return self._json(400, {"error": f"setup: {exc}"})
            self._json(200, result)

        def log_message(self, fmt, *args):  # one short line per request, no bodies
            print(f"{self.command} {self.path.split('?')[0]} -> {args[1] if len(args) > 1 else ''}", flush=True)

    return ThreadingHTTPServer((host, port), Handler)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=PORT)
    args = ap.parse_args(argv)
    config.load_env_file()
    server = make_server(args.port)
    print(f"\n  Try a recording: http://127.0.0.1:{args.port}   (Ctrl+C to stop)\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
