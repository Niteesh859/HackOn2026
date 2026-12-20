"""Generate the test clips: one TTS call per turn, joined with 300 ms silence (spec section 6).

  python evals/dataset/generate.py --clips C01          # do the first clip, then listen (spec 10.2)
  python evals/dataset/generate.py                      # all clips not yet generated
  python evals/dataset/generate.py --dry-run            # show the requests, no API calls, no key needed
  python evals/dataset/generate.py --clips C05 --redo T3 T7   # reviewer asked to redo some turns
  python evals/dataset/generate.py --replace-tag chuckle=laugh  # if <chuckle> gets spoken as a word

One take only: a finished clip (out/audio/Cxx.wav) is skipped unless --force.
Each turn's audio is cached in out/turns/ first, so a crash or rate limit never re-bills a finished turn.
Writes out/audio/Cxx.wav (24 kHz mono 16-bit), out/manifests/Cxx.json, and appends out/usage.jsonl.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import threading
import urllib.error
import urllib.request
import wave
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from clips import Clip, Turn, load
from common import (OPENROUTER_MODEL, OPENROUTER_URL, HTTPFailure, provider, AUDIO_DIR, CHANNELS, GAP_MS, MANIFEST_DIR, MODEL, OUT, SAMPLE_RATE, SAMPLE_WIDTH,
                    TURN_DIR, USAGE_FILE, VOICES_FILE, make_client, with_retry)

B64_RE = re.compile(rb"[A-Za-z0-9+/=\r\n]+")
REQUEST_TIMEOUT_S = 90  # hard wall-clock limit per TTS call; a hung call is abandoned and retried
WORKERS = int(os.environ.get("TTS_WORKERS", "8"))  # turns generated in parallel per clip
_USAGE_LOCK = threading.Lock()


def request_body(voice_id: str, style: str, text: str) -> dict:
    return dict(
        model=MODEL,
        input=[{
            "type": "user_input",
            "content": [{
                "type": "text",
                "text": text,
                "annotations": [{"type": "speech_metadata", "style": style}],
            }],
        }],
        response_format={"type": "audio", "mime_type": "audio/l16", "sample_rate": SAMPLE_RATE},
        generation_config={"speech_config": [{"voice": voice_id}]},
    )


def to_pcm(data) -> bytes:
    """Normalise the returned audio to raw 24 kHz mono 16-bit PCM.

    Cases: base64 str -> decode; base64 bytes -> decode; raw PCM bytes -> as is;
    WAV (RIFF header) -> strip header, but only if 24 kHz mono 16-bit, else ValueError;
    empty -> ValueError.
    """
    if isinstance(data, str):
        data = base64.b64decode(data)
    elif B64_RE.fullmatch(bytes(data[:4096])):
        data = base64.b64decode(data)
    data = bytes(data)
    if data[:4] == b"RIFF":
        with wave.open(io.BytesIO(data)) as w:
            got = (w.getframerate(), w.getnchannels(), w.getsampwidth())
            if got != (SAMPLE_RATE, CHANNELS, SAMPLE_WIDTH):
                raise ValueError(f"unexpected WAV format {got}")
            data = w.readframes(w.getnframes())
    if not data:
        raise ValueError("empty audio")
    return data[: len(data) - len(data) % SAMPLE_WIDTH]


def usage_of(interaction):
    u = getattr(interaction, "usage", None) or getattr(interaction, "usage_metadata", None)
    if u is None:
        return None
    return u.model_dump(exclude_none=True, mode="json") if hasattr(u, "model_dump") else str(u)


def openrouter_tts(voice_id: str, style: str, text: str) -> tuple[bytes, dict]:
    """One TTS call through OpenRouter's /audio/speech (Gemini 3.8 Flash TTS). Returns (pcm, info).

    Cases: audio body (wav/pcm) -> PCM; JSON body with base64 'audio' or a 'url' -> fetched and decoded;
    HTTP error -> HTTPFailure(code, provider message) (429/5xx retried by with_retry); no key -> SystemExit.
    """
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY is not set (repo-root .env)")
    body = {"model": OPENROUTER_MODEL, "input": text, "voice": voice_id, "instructions": style, "response_format": "wav"}
    req = urllib.request.Request(OPENROUTER_URL, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_S) as r:
            ctype, data, gen = r.headers.get("Content-Type", ""), r.read(), r.headers.get("X-Generation-Id")
    except urllib.error.HTTPError as exc:
        raise HTTPFailure(exc.code, exc.read().decode("utf-8", "replace")[:500]) from None
    if "json" in ctype:
        j = json.loads(data)
        if j.get("url"):
            with urllib.request.urlopen(j["url"], timeout=REQUEST_TIMEOUT_S) as r:
                data = r.read()
        elif j.get("audio"):
            data = j["audio"]
        else:
            raise RuntimeError(f"OpenRouter returned JSON without audio: {str(j)[:300]}")
    return to_pcm(data), {"provider": "openrouter", "generation_id": gen, "content_type": ctype}


class TTSTimeout(TimeoutError):
    """A TTS call passed REQUEST_TIMEOUT_S; with_retry retries it (class name contains 'Timeout')."""


def gemini_tts(client, voice_id: str, style: str, text: str):
    """One direct Gemini TTS call with automatic continuation OFF and a hard time limit.

    Cases: completed -> interaction; status not 'completed' (e.g. requires_continuation, a runaway
    generation) -> HTTPFailure(503) so it is retried as a fresh call; no reply within REQUEST_TIMEOUT_S ->
    TTSTimeout (retried; the stuck call is abandoned in a daemon thread); API error -> raised as is.
    The SDK's own timeout is not relied on: with continuation on it kept re-polling for minutes.
    """
    box: dict = {}

    def call():
        try:
            box["ok"] = client.interactions.create(**request_body(voice_id, style, text), automatic_continuation=False)
        except BaseException as exc:
            box["err"] = exc

    th = threading.Thread(target=call, daemon=True)
    th.start()
    th.join(REQUEST_TIMEOUT_S)
    if th.is_alive():
        raise TTSTimeout(f"no reply in {REQUEST_TIMEOUT_S}s")
    if "err" in box:
        raise box["err"]
    it = box["ok"]
    status = getattr(it, "status", None)
    if status not in (None, "completed"):
        raise HTTPFailure(503, f"interaction status {status!r}, retrying as a fresh call")
    return it


def tts_client():
    """Google client for the direct API; None for OpenRouter (plain HTTPS, no SDK)."""
    if provider() == "openrouter":
        if not os.environ.get("OPENROUTER_API_KEY"):
            raise SystemExit("OPENROUTER_API_KEY is not set (repo-root .env)")
        return None
    return make_client()


def speak(client, clip: Clip, turn: Turn, voice_id: str, text: str) -> bytes:
    """Return PCM for one turn, from cache if this exact request was already made."""
    pcm_path = TURN_DIR / f"{clip.id}_{turn.id}.pcm"
    meta_path = pcm_path.with_suffix(".json")
    via_or = provider() == "openrouter"
    meta = {"voice": voice_id, "style": turn.style, "text": text, "model": OPENROUTER_MODEL if via_or else MODEL}
    if pcm_path.exists() and meta_path.exists() and json.loads(meta_path.read_text()) == meta:
        return pcm_path.read_bytes()

    if via_or:
        pcm, usage = with_retry(lambda: openrouter_tts(voice_id, turn.style, text), what=f"{clip.id} {turn.id}")
    else:
        interaction = with_retry(lambda: gemini_tts(client, voice_id, turn.style, text), what=f"{clip.id} {turn.id}")
        out = getattr(interaction, "output_audio", None)
        if out is None or not getattr(out, "data", None):
            raise RuntimeError(f"{clip.id} {turn.id}: response has no output_audio.data")
        pcm, usage = to_pcm(out.data), usage_of(interaction)

    TURN_DIR.mkdir(parents=True, exist_ok=True)
    pcm_path.write_bytes(pcm)
    meta_path.write_text(json.dumps(meta, indent=2))
    with _USAGE_LOCK, USAGE_FILE.open("a") as f:
        f.write(json.dumps({"clip": clip.id, "turn": turn.id, "audio_s": round(len(pcm) / SAMPLE_WIDTH / SAMPLE_RATE, 3),
                            "text_chars": len(text) + len(turn.style), "usage": usage,
                            "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n")
    return pcm


def build_clip(client, clip: Clip, voice_ids: dict[str, str], tag_map: dict[str, str]) -> None:
    gap = b"\x00" * (SAMPLE_RATE * GAP_MS // 1000 * SAMPLE_WIDTH)
    pcm_all = bytearray()
    turns = []
    texts = [apply_tags(t.text, tag_map) for t in clip.turns]

    def one(i: int) -> bytes:
        turn, text = clip.turns[i], texts[i]
        pcm = speak(client, clip, turn, voice_ids[turn.speaker], text)
        print(f"  {turn.id} {turn.speaker:4} done [{turn.style}] {text[:50]}{'...' if len(text) > 50 else ''}")
        return pcm

    # All turns of the clip in parallel (TTS_WORKERS); joined below in script order.
    print(f"  {len(clip.turns)} turns, {min(WORKERS, len(clip.turns))} in parallel")
    with ThreadPoolExecutor(max_workers=max(1, WORKERS)) as pool:
        pcms = list(pool.map(one, range(len(clip.turns))))

    for i, (turn, text, pcm) in enumerate(zip(clip.turns, texts, pcms)):
        if i:
            pcm_all += gap
        start = len(pcm_all) / SAMPLE_WIDTH / SAMPLE_RATE
        pcm_all += pcm
        end = len(pcm_all) / SAMPLE_WIDTH / SAMPLE_RATE
        turns.append({"turn": turn.id, "speaker": turn.speaker, "voice_id": voice_ids[turn.speaker],
                      "style": turn.style, "text": text, "script_text": turn.text, "start_s": round(start, 3), "end_s": round(end, 3)})

    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    with wave.open(str(AUDIO_DIR / f"{clip.id}.wav"), "wb") as w:
        w.setnchannels(CHANNELS)
        w.setsampwidth(SAMPLE_WIDTH)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(bytes(pcm_all))
    duration = len(pcm_all) / SAMPLE_WIDTH / SAMPLE_RATE
    manifest = {"clip": clip.id, "dish": clip.dish, "variant": clip.variant, "model": MODEL,
                "sample_rate": SAMPLE_RATE, "gap_ms": GAP_MS, "duration_s": round(duration, 3),
                "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "turns": turns}
    (MANIFEST_DIR / f"{clip.id}.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(f"  -> out/audio/{clip.id}.wav  {duration:.1f} s")


def apply_tags(text: str, tag_map: dict[str, str]) -> str:
    for old, new in tag_map.items():
        text = text.replace(f"<{old}>", f"<{new}>")
    return text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--clips", nargs="+", metavar="CXX", help="only these clips (default: all)")
    ap.add_argument("--force", action="store_true", help="rebuild finished clips (cached turns are reused)")
    ap.add_argument("--redo", nargs="+", default=[], metavar="TN", help="re-generate these turns (one clip only)")
    ap.add_argument("--replace-tag", action="append", default=[], metavar="OLD=NEW", help="e.g. chuckle=laugh")
    ap.add_argument("--dry-run", action="store_true", help="print what would be sent, call nothing")
    args = ap.parse_args()

    _, clips, _, _ = load()
    known = {c.id for c in clips}
    if args.clips:
        wanted = {c.upper() for c in args.clips}
        if bad := wanted - known:
            raise SystemExit(f"unknown clip(s): {', '.join(sorted(bad))}")
        clips = [c for c in clips if c.id in wanted]
    if args.redo and len(clips) != 1:
        raise SystemExit("--redo needs exactly one clip: --clips CXX --redo T3")
    tag_map = dict(pair.split("=", 1) for pair in args.replace_tag)

    if args.dry_run:
        for c in clips:
            print(f"{c.id} ({c.dish}, {c.variant}): {len(c.turns)} calls")
            for t in c.turns:
                print(json.dumps(request_body(f"<{t.speaker} voice id>", t.style, apply_tags(t.text, tag_map)),
                                 ensure_ascii=False))
        return

    if not VOICES_FILE.exists():
        raise SystemExit("out/voices.json not found. Run create_voices.py first.")
    voice_ids = json.loads(VOICES_FILE.read_text())
    if missing := {t.speaker for c in clips for t in c.turns} - voice_ids.keys():
        raise SystemExit(f"no voice id for {', '.join(missing)} in out/voices.json")

    client = tts_client()
    for c in clips:
        wav = AUDIO_DIR / f"{c.id}.wav"
        if wav.exists() and not (args.force or args.redo):
            print(f"{c.id}: already generated (one take only). Use --force to rebuild.")
            continue
        for tn in args.redo:
            for suffix in (".pcm", ".json"):
                (TURN_DIR / f"{c.id}_{tn.upper()}{suffix}").unlink(missing_ok=True)
        print(f"{c.id}: {c.dish}, {c.variant}")
        build_clip(client, c, voice_ids, tag_map)
    print(f"\nDone. Check with: python evals/dataset/validate_audio.py   (outputs in {OUT.relative_to(OUT.parent.parent.parent)})")


if __name__ == "__main__":
    main()
