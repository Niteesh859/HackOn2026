"""Local review app: generate the test clips one at a time and approve each in the browser.

  cd evals/dataset && .venv/bin/python review_server.py      # then open http://127.0.0.1:8765

Flow: API key -> create voices -> approve both -> C01 is generated -> approve / redo turns / redo clip /
mark failed -> the next clip is generated after your decision, or use 'Generate all remaining' and review in any order.

No junk: a redo deletes the old take first; a decided clip's per-turn cache is deleted; a rejected voice is
deleted from Google as well; out/review-sheet.md is rewritten after every decision (spec section 11).
Listens on 127.0.0.1 only. The key is written to the repo-root .env (gitignored) and never sent back.
"""
from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import re
import shutil
import threading
import traceback
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import generate
import validate_audio
from clips import load
from common import (AUDIO_DIR, AUDIO_TOKENS_PER_SECOND, HERE, MANIFEST_DIR, OUT, PRICES, REPO_ROOT, SAMPLE_DIR, SPEC,
                    TURN_DIR, USAGE_FILE, VOICES_FILE, current_period, load_env, make_client, provider, provider_key_set, with_retry)
from create_voices import create_voice

PORT = 8765
STATE_FILE = OUT / "review.json"
SHEET_FILE = OUT / "review-sheet.md"
MANUAL_CHECKS = ["phrases_found", "voices_right", "variant_audible", "pronunciation"]

VOICES, CLIPS, _, _ = load()
CLIP_BY_ID = {c.id: c for c in CLIPS}
SPEC_MTIME = SPEC.stat().st_mtime


def reload_spec() -> None:
    """Re-read the spec if it was edited (e.g. Hindi rewritten in Devanagari); a bad edit keeps the old one."""
    global VOICES, CLIPS, CLIP_BY_ID, SPEC_MTIME
    mtime = SPEC.stat().st_mtime
    if mtime == SPEC_MTIME:
        return
    SPEC_MTIME = mtime
    try:
        VOICES, CLIPS, _, _ = load()
    except (SystemExit, ValueError) as exc:
        JOB["error"] = f"spec edit not loaded: {exc}"
        return
    CLIP_BY_ID = {c.id: c for c in CLIPS}
LOCK = threading.Lock()
JOB = {"running": False, "what": "", "log": [], "error": None}


# ---------- state ----------

def read_json(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def load_state() -> dict:
    st = read_json(STATE_FILE, {})
    st.setdefault("voices", {})
    st.setdefault("clips", {})
    for name in VOICES:
        st["voices"].setdefault(name, {"status": "missing"})
    for cid in [k for k in st["clips"] if k not in {c.id for c in CLIPS}]:
        del st["clips"][cid]  # clip removed from the spec: drop its state, no junk
    for c in CLIPS:
        st["clips"].setdefault(c.id, {"status": "not_started", "takes": 0, "review": {}, "history": []})
        if st["clips"][c.id]["status"] == "generating":  # server stopped mid-job; cached turns are reused
            st["clips"][c.id]["status"] = "not_started"
    ids = read_json(VOICES_FILE, {})
    for name, v in st["voices"].items():
        if name not in ids:
            v["status"] = "missing"
        elif v["status"] == "missing":
            v["status"] = "pending"
    return st


def save_state(st: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(st, indent=2, ensure_ascii=False) + "\n")


STATE = load_state()


def next_clip_id() -> str | None:
    for c in CLIPS:
        if STATE["clips"][c.id]["status"] not in ("approved", "failed"):
            return c.id
    return None


def voices_approved() -> bool:
    return all(v["status"] == "approved" for v in STATE["voices"].values())


def any_clip_started() -> bool:
    return any(s["status"] != "not_started" or s["takes"] for s in STATE["clips"].values())


def cost() -> dict:
    tin = tout = calls = 0
    if USAGE_FILE.exists():
        for line in USAGE_FILE.read_text().splitlines():
            row = json.loads(line)
            u = row.get("usage") if isinstance(row.get("usage"), dict) else {}
            tin += u.get("total_input_tokens") or round(row.get("text_chars", 0) / 3)
            tout += u.get("total_output_tokens") or round(row.get("audio_s", 0) * AUDIO_TOKENS_PER_SECOND)
            calls += 1
    p = PRICES["standard"][current_period()]
    return {"calls": calls, "input_tokens": tin, "output_tokens": tout,
            "usd": round(tin * p["input"] / 1e6 + tout * p["output"] / 1e6, 4)}


def key_set() -> bool:
    return provider_key_set()


def snapshot() -> dict:
    reload_spec()
    ids = read_json(VOICES_FILE, {})
    clips = []
    for c in CLIPS:
        st = STATE["clips"][c.id]
        man = read_json(MANIFEST_DIR / f"{c.id}.json", None)
        clips.append({
            "id": c.id, "dish": c.dish, "variant": c.variant, "pack": sorted(c.pack), "yield": c.yield_,
            "words": c.words, "expected_questions": c.expected_questions,
            "turns": [{"id": t.id, "speaker": t.speaker, "style": t.style, "text": t.text} for t in c.turns],
            "labels": [vars(lb) for lb in c.labels],
            "status": st["status"], "takes": st["takes"], "review": st["review"], "history": st["history"],
            "checks": st.get("checks"), "duration": man and man["duration_s"],
            "timeline": man and [{"turn": t["turn"], "start": t["start_s"], "end": t["end_s"]} for t in man["turns"]],
            "audio": (AUDIO_DIR / f"{c.id}.wav").exists(),
        })
    voices = [{"name": n, "status": STATE["voices"][n]["status"], "id": ids.get(n),
               "prompt": v.fields.get("Prompt"), "display_name": v.fields.get("display_name"),
               "sample": (SAMPLE_DIR / f"{n.lower()}.wav").exists(), "attempts": STATE["voices"][n].get("attempts", 0)}
              for n, v in VOICES.items()]
    junk = sorted(p.name for p in TURN_DIR.glob("*")) if TURN_DIR.exists() else []
    return {"provider": provider(), "key_set": key_set(), "voices": voices, "voices_approved": voices_approved(), "clips": clips,
            "next": next_clip_id(), "job": JOB, "cost": cost(), "turn_cache_files": len(junk),
            "clips_started": any_clip_started(),
            "not_started": [c.id for c in CLIPS if STATE["clips"][c.id]["status"] == "not_started"]}


def write_sheet() -> None:
    rows = ["| Clip | Duration (s) | Turns match | Phrases found | Voices right | Variant audible | Pronunciation | Pass | Notes |",
            "|---|---|---|---|---|---|---|---|---|"]
    yn = {True: "Yes", False: "No", None: ""}
    for c in CLIPS:
        st = STATE["clips"][c.id]
        r = st["review"]
        man = read_json(MANIFEST_DIR / f"{c.id}.json", None)
        dur = f"{man['duration_s']:.1f}" if man else ""
        turns_ok = yn[(len(man["turns"]) == len(c.turns))] if man else ""
        passed = {"approved": "Yes", "failed": "No"}.get(st["status"], "")
        notes = (r.get("notes") or "").replace("|", "/").replace("\n", " ")
        if st["takes"] > 1:
            notes = f"{notes} (take {st['takes']})".strip()
        rows.append(f"| {c.id} | {dur} | {turns_ok} | " + " | ".join(yn[r.get(k)] for k in MANUAL_CHECKS)
                    + f" | {passed} | {notes} |")
    SHEET_FILE.write_text("# Review sheet (spec section 11)\n\nWritten by review_server.py. One row per clip.\n\n"
                          + "\n".join(rows) + "\n")


def drop_turn_cache(cid: str, turns: list[str] | None = None) -> None:
    for p in TURN_DIR.glob(f"{cid}_*"):
        if turns is None or p.stem.split("_", 1)[1] in turns:
            p.unlink()
    if TURN_DIR.exists() and not any(TURN_DIR.iterdir()):
        TURN_DIR.rmdir()


# ---------- background jobs (one at a time) ----------

class _LogWriter(io.TextIOBase):
    def write(self, s):
        for line in s.splitlines():
            if line.strip():
                JOB["log"].append(line.rstrip())
        del JOB["log"][:-200]
        return len(s)


def start_job(what: str, fn) -> str | None:
    with LOCK:
        if JOB["running"]:
            return f"busy: {JOB['what']}"
        JOB.update(running=True, what=what, log=[], error=None)

    def run():
        try:
            with contextlib.redirect_stdout(_LogWriter()):
                fn()
        except BaseException as exc:  # includes SystemExit (e.g. missing key), so the job never hangs
            JOB["error"] = f"{type(exc).__name__}: {exc}"
            JOB["log"].extend(traceback.format_exc().splitlines()[-6:])
        finally:
            with LOCK:
                save_state(STATE)
                JOB["running"] = False

    threading.Thread(target=run, daemon=True).start()
    return None


def job_create_voice(name: str, replace: bool) -> None:
    client = make_client()
    ids = read_json(VOICES_FILE, {})
    if replace and name in ids:
        print(f"Deleting rejected voice {name} ({ids[name]}) from Google ...")
        try:
            with_retry(lambda: client.voices.delete(ids[name]), what=f"delete {name}")
        except Exception as exc:
            print(f"  delete failed, continuing: {exc}")
        ids.pop(name)
        VOICES_FILE.write_text(json.dumps(ids, indent=2) + "\n")
        (SAMPLE_DIR / f"{name.lower()}.wav").unlink(missing_ok=True)
    fields = VOICES[name].fields
    print(f"Creating voice {name} ...")
    try:
        created = with_retry(lambda: create_voice(client, fields, True), what=name)
    except Exception as exc:
        if getattr(exc, "code", None) == 400 and "language" in str(exc).lower():
            print(f"  language_code {fields.get('language_code')} rejected; retrying without it")
            created = with_retry(lambda: create_voice(client, fields, False), what=name)
        else:
            raise
    ids[name] = created.id
    OUT.mkdir(parents=True, exist_ok=True)
    VOICES_FILE.write_text(json.dumps(ids, indent=2) + "\n")
    sample = getattr(created, "sample_audio", None)
    if sample is not None and getattr(sample, "data", None):
        SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
        data = sample.data
        (SAMPLE_DIR / f"{name.lower()}.wav").write_bytes(base64.b64decode(data) if isinstance(data, str) else data)
        print("  sample saved")
    else:
        print("  no sample returned; approve by generating C01 or try another voice")
    v = STATE["voices"][name]
    v.update(status="pending", attempts=v.get("attempts", 0) + 1)
    print(f"  {name}: {created.id}")


def job_generate(cid: str, redo: list[str] | None) -> None:
    reload_spec()
    clip = CLIP_BY_ID[cid]
    st = STATE["clips"][cid]
    st["status"] = "generating"
    (AUDIO_DIR / f"{cid}.wav").unlink(missing_ok=True)       # old take never lingers
    (MANIFEST_DIR / f"{cid}.json").unlink(missing_ok=True)
    if redo is not None:
        drop_turn_cache(cid, redo or None)                     # [] means whole clip
    try:
        generate.build_clip(generate.tts_client(), clip, read_json(VOICES_FILE, {}), {})
    except Exception:
        st["status"] = "not_started"
        raise
    _, fails = validate_audio.check(clip, read_json(VOICES_FILE, {}))
    st["checks"] = fails
    st["takes"] += 1
    st["status"] = "ready"
    st["history"].append({"take": st["takes"], "redo": redo, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})


# ---------- actions ----------

def act(path: str, body: dict) -> tuple[int, dict]:
    if path == "/api/key":
        key = (body.get("key") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_\-\.]{20,200}", key):
            return 400, {"error": "that does not look like an API key"}
        env = REPO_ROOT / ".env"
        lines = [l for l in (env.read_text().splitlines() if env.exists() else []) if not l.startswith("GEMINI_API_KEY=")]
        env.write_text("\n".join(lines + [f"GEMINI_API_KEY={key}"]) + "\n")
        env.chmod(0o600)
        os.environ["GEMINI_API_KEY"] = key
        return 200, {}

    if m := re.fullmatch(r"/api/voices/(\w+)/(create|retry|approve)", path):
        name, action = m.groups()
        if name not in VOICES:
            return 404, {"error": "unknown voice"}
        if action == "approve":
            if STATE["voices"][name]["status"] != "pending":
                return 409, {"error": "voice is not waiting for approval"}
            STATE["voices"][name]["status"] = "approved"
            save_state(STATE)
            return 200, {}
        if any_clip_started():
            return 409, {"error": "clips already use this voice; changing it now would mix two voices in the set"}
        if not key_set():
            return 409, {"error": "set the API key first"}
        err = start_job(f"{'retry' if action == 'retry' else 'create'} voice {name}",
                        lambda: job_create_voice(name, action == "retry"))
        return (409, {"error": err}) if err else (200, {})

    if path == "/api/generate-all":
        if not voices_approved():
            return 409, {"error": "approve both voices first"}
        todo = [c.id for c in CLIPS if STATE["clips"][c.id]["status"] == "not_started"]
        if not todo:
            return 409, {"error": "every clip is already generated"}

        def run_all():
            for i, cid in enumerate(todo, 1):
                print(f"[{i}/{len(todo)}] {cid}")
                try:
                    job_generate(cid, None)
                except Exception as exc:  # keep going; the failed clip stays not_started
                    print(f"  {cid} FAILED: {exc}")
                save_state(STATE)
        err = start_job(f"generate all remaining ({len(todo)} clips)", run_all)
        return (409, {"error": err}) if err else (200, {})

    if m := re.fullmatch(r"/api/clips/(C\d\d)/(generate|approve|fail|redo)", path):
        cid, action = m.groups()
        if cid not in CLIP_BY_ID:
            return 404, {"error": "unknown clip"}
        st = STATE["clips"][cid]
        if st["status"] in ("approved", "failed"):
            return 409, {"error": f"{cid} is already decided"}
        if not voices_approved():
            return 409, {"error": "approve both voices first"}
        if action == "generate":
            if st["status"] != "not_started":
                return 409, {"error": "already generated; approve, redo or mark failed"}
            err = start_job(f"generate {cid}", lambda: job_generate(cid, None))
            return (409, {"error": err}) if err else (200, {})
        if action == "redo":
            if st["status"] != "ready":
                return 409, {"error": "nothing to redo yet"}
            turns = [t.upper() for t in body.get("turns") or []]
            if bad := set(turns) - {t.id for t in CLIP_BY_ID[cid].turns}:
                return 400, {"error": f"unknown turns {sorted(bad)}"}
            st["review"] = {"notes": body.get("notes", "")}
            err = start_job(f"redo {cid} {' '.join(turns) or 'whole clip'}", lambda: job_generate(cid, turns))
            return (409, {"error": err}) if err else (200, {})
        # approve / fail
        if st["status"] != "ready" or JOB["running"]:
            return 409, {"error": "clip is not ready for a decision"}
        st["review"] = {k: bool(body.get(k)) for k in MANUAL_CHECKS} | {"notes": body.get("notes", "")}
        st["status"] = "approved" if action == "approve" else "failed"
        st["decided_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        drop_turn_cache(cid)
        save_state(STATE)
        write_sheet()
        nxt = next(((c.id) for c in CLIPS if STATE["clips"][c.id]["status"] == "not_started"), None)
        if nxt and body.get("auto_next", True) and not JOB["running"]:
            start_job(f"generate {nxt}", lambda: job_generate(nxt, None))
        return 200, {}

    return 404, {"error": "unknown action"}


# ---------- HTTP ----------

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the terminal quiet
        pass

    def _send(self, code, body: bytes, ctype: str, extra: dict | None = None):
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):  # browser cancelled (normal while seeking audio)
            pass

    def _send_audio(self, data: bytes):
        """Serve WAV with HTTP Range support, so the page can seek to a turn."""
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if not m or not (m.group(1) or m.group(2)):
            return self._send(200, data, "audio/wav", {"Accept-Ranges": "bytes"})
        size = len(data)
        if m.group(1):
            start, end = int(m.group(1)), int(m.group(2) or size - 1)
        else:
            start, end = max(0, size - int(m.group(2))), size - 1
        end = min(end, size - 1)
        if start > end:
            return self._send(416, b"", "audio/wav", {"Content-Range": f"bytes */{size}"})
        self._send(206, data[start:end + 1], "audio/wav",
                   {"Accept-Ranges": "bytes", "Content-Range": f"bytes {start}-{end}/{size}"})

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json")

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            return self._send(200, (HERE / "review.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/api/state":
            with LOCK:
                return self._json(200, snapshot())
        if m := re.fullmatch(r"/audio/(clip|voice)/(\w+)\.wav", path):
            kind, name = m.groups()
            f = AUDIO_DIR / f"{name}.wav" if kind == "clip" else SAMPLE_DIR / f"{name.lower()}.wav"
            if f.exists():
                return self._send_audio(f.read_bytes())
        self._json(404, {"error": "not found"})

    def do_POST(self):
        if self.headers.get("Origin") not in (None, f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"):
            return self._json(403, {"error": "bad origin"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except json.JSONDecodeError:
            return self._json(400, {"error": "bad json"})
        code, obj = act(self.path, body)
        self._json(code, obj)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    save_state(STATE)
    write_sheet()
    print(f"Review app: http://127.0.0.1:{PORT}   (Ctrl+C to stop; progress is saved in out/review.json)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
