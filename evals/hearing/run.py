"""Run Amazon Transcribe (pipeline steps 1-2: hear + prepare) on the eval clips and score it.

    python -m evals.hearing.run --mode identify|multi [--split dev|holdout|all] [--cases C01,C03]
                                [--bucket NAME] [--price-per-minute USD] [--offline | --fake]

- --mode: the TRANSCRIBE_LANGUAGE_MODE under test (identify = IdentifyLanguage, multi =
  IdentifyMultipleLanguages; both over hi-IN / en-IN). Set in the environment for each call.
- Default split is dev. Holdout (C06 C07 C09 C12) only confirms a decision; never tune on it.
  --cases picks ids inside the split; holdout ids need --split holdout or all.
- Real run (default): uploads each clip's WAV to s3://<bucket>/audio/eval/<mode>-<clip>-<ver>.wav
  (skipped when already there with the same size and MD5 ETag), calls
  agent.contracts.transcribe_for_eval (job `andaaz-se-<mode>-<clip>-<ver>`; a rerun rejoins the
  existing job, so it is not billed twice), saves evals/hearing/runs/<mode>/<clip>.json. A failing
  clip is recorded, scored at the floor (score_clip(ref, None)) and the run goes on. Needs EVAL_BUCKET (or --bucket) and AWS credentials; the
  repo-root .env is read first (real environment variables win).
- --offline: score the saved hypotheses in runs/<mode>/ only; no AWS.
- --fake: score evals.hearing.fake.perfect_hypothesis per clip; no AWS. Must score perfectly.
- Scores with evals.hearing.score (score_clip, aggregate, format_table), prints the table and
  saves evals/hearing/runs/<UTC stamp>-<mode>[-offline|-fake].json.
Cases must exist: run `python -m evals.hearing.build_cases` first.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import importlib
import json
import math
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
CASES = ROOT / "cases"
RUNS = ROOT / "runs"
AUDIO = REPO / "evals" / "dataset" / "release" / "v1" / "audio"
ENV_FILE = REPO / ".env"
MODES = ("identify", "multi")
SPLITS = ("dev", "holdout", "all")
LANGUAGE_ENV = "TRANSCRIBE_LANGUAGE_MODE"
PRICE_ENV = "TRANSCRIBE_PRICE_PER_MINUTE"


# ---------- setup ----------

def load_env_file(path: Path = ENV_FILE) -> list[str]:
    """Put KEY=value lines from a local .env into os.environ; returns the names set.

    Same rules as agent/config.load_env_file (copied: code outside agent/ imports only agent.contracts).

    Cases:
    - file missing -> [], nothing set
    - blank lines, `# comments`, lines without "=" -> skipped
    - `export KEY=value` -> same as KEY=value
    - value in matching single or double quotes -> quotes removed
    - unquoted value then whitespace + # -> comment dropped (`KEY=   # note` is empty)
    - KEY already in the environment (even blank) -> left as is (real env wins)
    - empty value -> not set
    """
    if not path.is_file():
        return []
    names = []
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, value = (part.strip() for part in line.split("=", 1))
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        elif value.startswith("#"):
            value = ""
        else:
            value = value.split(" #", 1)[0].split("\t#", 1)[0].strip()
        if not key or not value or key in os.environ:
            continue
        os.environ[key] = value
        names.append(key)
    return names


def select_cases(split: str, ids: list[str] | None, cases_dir: Path = CASES) -> list[dict]:
    """Reference cases to run, sorted by id. Exits (SystemExit with a message) on bad input.

    Cases:
    - unknown split -> SystemExit
    - cases dir missing or without C*.json -> SystemExit (run build_cases)
    - no ids: dev / holdout -> that split; all -> every case
    - ids: unknown id -> SystemExit naming it; repeats -> once each
    - ids with a holdout case while split is dev -> SystemExit (holdout guard)
    - selection empty -> SystemExit
    """
    if split not in SPLITS:
        raise SystemExit(f"unknown split {split!r}; use one of {list(SPLITS)}")
    files = sorted(cases_dir.glob("C*.json")) if cases_dir.exists() else []
    if not files:
        raise SystemExit(f"no cases in {cases_dir}; run: python -m evals.hearing.build_cases")
    refs = [json.loads(p.read_text(encoding="utf-8")) for p in files]
    if ids:
        known = {r["id"] for r in refs}
        missing = [i for i in ids if i not in known]
        if missing:
            raise SystemExit(f"unknown cases: {missing}")
        chosen = [r for r in refs if r["id"] in ids]
        held = [r["id"] for r in chosen if r["split"] == "holdout"]
        if held and split == "dev":
            raise SystemExit(f"holdout cases {held} need --split holdout (or all); never tune on them")
        return chosen
    chosen = refs if split == "all" else [r for r in refs if r["split"] == split]
    if not chosen:
        raise SystemExit(f"no cases in split {split!r}")
    return chosen


def recipe_id(mode: str, ref: dict) -> str:
    """'multi', C01 (v1) -> 'multi-C01-v1' (Transcribe job name andaaz-se-multi-C01-v1)."""
    return f"{mode}-{ref['id']}-{ref['dataset_version']}"


def audio_key(mode: str, ref: dict) -> str:
    """S3 key in the shape agent.contracts accepts: audio/<user_id>/<recipe_id>.<ext>, user_id 'eval'."""
    return f"audio/eval/{recipe_id(mode, ref)}.wav"


def price_per_minute(flag: str | None) -> float | None:
    """USD per audio minute from --price-per-minute, else TRANSCRIBE_PRICE_PER_MINUTE, else None.

    Cases: unset/blank -> None; finite number >= 0 -> float; anything else -> SystemExit.
    No price is built in: Amazon Transcribe pricing changes and differs by region.
    """
    raw = flag if flag is not None else os.environ.get(PRICE_ENV, "")
    if not raw.strip():
        return None
    try:
        value = float(raw)
    except ValueError:
        raise SystemExit(f"price per minute must be a number, got {raw!r}") from None
    if not math.isfinite(value) or value < 0:
        raise SystemExit(f"price per minute must be a finite number >= 0, got {raw!r}")
    return value


def cost_line(refs: list[dict], price: float | None) -> str:
    """One line: total audio minutes and, if a price is given, minutes x price.

    Cases: price None -> minutes only plus how to set a price; price given -> the estimate.
    """
    minutes = sum(float(r["duration_s"]) for r in refs) / 60
    head = f"audio: {len(refs)} clip(s), {minutes:.2f} min"
    if price is None:
        return (f"{head}. For a cost estimate set {PRICE_ENV} or --price-per-minute "
                "(check the current Amazon Transcribe batch price for your region first).")
    return (f"{head}; estimated cost {minutes:.2f} min x ${price:g}/min = ${minutes * price:.2f} "
            "(your price; confirm it on the Amazon Transcribe pricing page. Rerunning a clip rejoins its job: no new charge.)")


def _aws_setup(bucket_flag: str | None):
    """Read .env, check bucket + credentials + region; return (bucket, s3 client). SystemExit with a
    setup message when something is missing. boto3 is imported only here."""
    load_env_file()
    bucket = (bucket_flag or os.environ.get("EVAL_BUCKET", "")).strip()
    if not bucket:
        raise SystemExit("setup: no bucket. Set EVAL_BUCKET in the repo-root .env (or pass --bucket NAME); "
                         "see evals/hearing/README.md")
    import boto3  # lazy: --offline / --fake need no AWS

    region = (os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "").strip() or None
    session = boto3.Session(region_name=region)
    if session.get_credentials() is None:
        raise SystemExit("setup: no AWS credentials found (aws login / AWS_PROFILE / env keys); "
                         "see evals/hearing/README.md")
    if not session.region_name:
        raise SystemExit("setup: no AWS region; set AWS_REGION to the bucket's region (Transcribe runs there)")
    return bucket, session.client("s3")


# ---------- transcribing ----------

def _md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_uploaded(s3, bucket: str, key: str, path: Path) -> bool:
    """Upload the local file unless the object is already there with the same bytes. True = uploaded.

    Cases:
    - object missing (head_object 404 / NoSuchKey / NotFound) -> put_object, True
    - same size and ETag == MD5 of the file -> nothing, False
    - different size or ETag (incl. multipart ETags) -> put_object (overwrite), True
    - any other head_object error (403, network) -> propagates (setup problem)
    - local file missing -> FileNotFoundError, no AWS call
    """
    size = path.stat().st_size
    md5 = _md5(path)
    try:
        head = s3.head_object(Bucket=bucket, Key=key)
    except Exception as exc:
        code = str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))
        if code not in ("404", "NoSuchKey", "NotFound"):
            raise
        head = None
    if head is not None and head.get("ContentLength") == size and head.get("ETag", "").strip('"') == md5:
        return False
    with open(path, "rb") as f:
        s3.put_object(Bucket=bucket, Key=key, Body=f.read(), ContentType="audio/wav")
    return True


@contextlib.contextmanager
def language_mode(mode: str):
    """Set TRANSCRIBE_LANGUAGE_MODE for the block (agent config re-reads env per call), then restore it."""
    before = os.environ.get(LANGUAGE_ENV)
    os.environ[LANGUAGE_ENV] = mode
    try:
        yield
    finally:
        if before is None:
            os.environ.pop(LANGUAGE_ENV, None)
        else:
            os.environ[LANGUAGE_ENV] = before


def _transcribe_fn():
    from agent.contracts import transcribe_for_eval  # lazy: --offline / --fake need no agent

    return transcribe_for_eval


def _segment_dict(s) -> dict:
    return s.model_dump() if hasattr(s, "model_dump") else dict(s)


def transcribe_clip(ref: dict, mode: str, bucket: str, s3, transcribe=None) -> dict:
    """Upload (if needed) and transcribe one clip -> hypothesis {"raw", "segments", "meta"}.

    Cases:
    - WAV missing locally -> FileNotFoundError (recorded as a failure by the caller)
    - TRANSCRIBE_LANGUAGE_MODE is `mode` during the call, restored afterwards
    - transcribe raises (HearError, ValueError, AWS error) -> propagates to the caller
    - meta.job_seconds = wall time of the call (near 0 when it rejoins a finished job)
    """
    from agent.contracts import AudioRef  # lazy, as above

    transcribe = transcribe or _transcribe_fn()
    key, rid = audio_key(mode, ref), recipe_id(mode, ref)
    uploaded = ensure_uploaded(s3, bucket, key, AUDIO / f"{ref['id']}.wav")
    t0 = time.monotonic()
    with language_mode(mode):
        raw, segments = transcribe(AudioRef(bucket=bucket, key=key), rid)
    secs = round(time.monotonic() - t0, 2)
    return {"raw": raw, "segments": [_segment_dict(s) for s in segments],
            "meta": {"mode": mode, "clip": ref["id"], "recipe_id": rid, "audio_key": f"s3://{bucket}/{key}",
                     "uploaded": uploaded, "job_seconds": secs, "dataset_version": ref["dataset_version"]}}


def hypothesis_path(mode: str, clip: str, runs_dir: Path = RUNS) -> Path:
    return runs_dir / mode / f"{clip}.json"


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ---------- scoring ----------

def load_scorer():
    """evals.hearing.score, imported lazily. Cases: module missing -> None (caller decides)."""
    try:
        return importlib.import_module("evals.hearing.score")
    except ModuleNotFoundError as exc:
        if exc.name != "evals.hearing.score":
            raise  # score.py exists but one of its imports is missing: a real error
        return None


def main(argv: list[str] | None = None, runs_dir: Path = RUNS) -> int:
    """CLI. Returns 0.

    Cases:
    - --mode missing or not identify|multi, --split not dev|holdout|all, --offline with --fake -> argparse exits 2
    - --cases "C01, C03," -> stripped, blanks dropped; bad selection -> SystemExit (see select_cases)
    - --fake / --offline and evals/hearing/score.py missing -> SystemExit (nothing to do)
    - real run and score.py missing -> hypotheses saved, scoring skipped with a note
    - real run without bucket / credentials / region -> SystemExit with a setup message, no clip run
    - real run: cost line printed before the first clip
    - a clip failing (any Exception) -> recorded with its error, scored as score_clip(ref, None)
      (floor: its terms count as missed, so both modes keep the same denominator), run goes on
    - --offline and no saved hypothesis for any selected clip -> SystemExit with a clear message;
      some missing -> those recorded as failures
    - every clip failed -> all scored at the floor; summary still saved
    """
    ap = argparse.ArgumentParser(description="Score Amazon Transcribe (hear + prepare) on evals/hearing/cases/.")
    ap.add_argument("--mode", required=True, choices=list(MODES))
    ap.add_argument("--split", choices=list(SPLITS), default="dev")
    ap.add_argument("--cases", help="comma-separated clip ids within the split (holdout ids need --split holdout|all)")
    ap.add_argument("--bucket", help="S3 bucket for audio + Transcribe output (default: EVAL_BUCKET)")
    ap.add_argument("--price-per-minute", help=f"USD per audio minute for the cost line (default: {PRICE_ENV})")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--offline", action="store_true", help="score saved hypotheses only; no AWS")
    src.add_argument("--fake", action="store_true", help="score a perfect hypothesis built from the reference; no AWS")
    args = ap.parse_args(argv)

    ids = [c.strip() for c in args.cases.split(",") if c.strip()] if args.cases else None
    refs = select_cases(args.split, ids)
    source = "fake" if args.fake else "offline" if args.offline else "aws"
    scorer = load_scorer()
    if scorer is None and source != "aws":
        raise SystemExit("evals/hearing/score.py is missing; nothing to score")

    if source == "offline":
        saved = [r for r in refs if hypothesis_path(args.mode, r["id"], runs_dir).is_file()]
        if not saved:
            raise SystemExit(f"no saved hypotheses in {runs_dir / args.mode}/ for {[r['id'] for r in refs]}; "
                             f"run without --offline first (needs AWS)")
    if source == "aws":
        price = price_per_minute(args.price_per_minute)
        bucket, s3 = _aws_setup(args.bucket)
        print(f"mode {args.mode}, bucket {bucket}", file=sys.stderr)
        print(cost_line(refs, price), file=sys.stderr)
        transcribe = _transcribe_fn()

    results, scores = [], []
    for ref in refs:
        cid = ref["id"]
        entry = {"clip": cid, "ok": False, "error": None, "job_seconds": None, "score": None}
        try:
            if source == "fake":
                from evals.hearing.fake import perfect_hypothesis
                hyp = perfect_hypothesis(ref)
            elif source == "offline":
                path = hypothesis_path(args.mode, cid, runs_dir)
                if not path.is_file():
                    raise FileNotFoundError(f"no saved hypothesis {path}")
                hyp = json.loads(path.read_text(encoding="utf-8"))
            else:
                hyp = transcribe_clip(ref, args.mode, bucket, s3, transcribe)
                save_json(hypothesis_path(args.mode, cid, runs_dir), hyp)
            entry["ok"] = True
            entry["job_seconds"] = hyp.get("meta", {}).get("job_seconds")
        except Exception as exc:  # one clip failing must not stop the run
            entry["error"] = f"{type(exc).__name__}: {exc}"
            hyp = None  # scored at the floor: both modes keep the same denominator
            print(f"{cid}: FAILED {entry['error']}", file=sys.stderr)
        else:
            print(f"{cid}: ok" + (f" ({entry['job_seconds']}s)" if entry["job_seconds"] is not None else ""),
                  file=sys.stderr)
        if scorer is not None:
            entry["score"] = scorer.score_clip(ref, hyp)
            scores.append(entry["score"])
        results.append(entry)

    agg = scorer.aggregate(scores) if scorer is not None and scores else None
    table = scorer.format_table(agg, scores) if agg is not None else "(nothing scored)"
    failures = [r for r in results if not r["ok"]]
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = runs_dir / f"{stamp}-{args.mode}{'' if source == 'aws' else '-' + source}.json"
    save_json(out, {"created_utc": stamp, "mode": args.mode, "source": source,
                    "split": "custom" if ids else args.split, "cases": [r["id"] for r in refs],
                    "dataset_version": refs[0]["dataset_version"], "aggregate": agg, "results": results,
                    "failures": [{"clip": r["clip"], "error": r["error"]} for r in failures], "table": table})
    print(table)
    if scorer is None:
        print("\nevals/hearing/score.py is missing: hypotheses saved, not scored (rerun with --offline later)")
    if failures:
        print(f"\nfailed: {len(failures)}/{len(refs)}")
        for r in failures:
            print(f"  {r['clip']}: {r['error']}")
    print(f"\nsaved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
