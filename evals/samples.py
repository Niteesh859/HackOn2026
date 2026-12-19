"""End-to-end pipeline samples: real audio -> hear -> prepare -> extract -> check, per clip.

    python -m evals.samples [--split dev|holdout|all] [--cases C01,C05] [--out DIR]

For people to read, not a score: for each clip it writes `<out>/<clip>.json` with the
segments the model saw and the recipe file (or the failure), and `<out>/README.md` with all
recipes rendered as text. Default out: evals/samples/<UTC date>/. Uses the configured
providers (HEAR_PROVIDER must be fish_audio: local files; MODEL_PROVIDER from .env).
Costs: Fish ASR per audio hour; one model call (or two on invalid output) per clip.
Holdout clips are only run with --split holdout|all.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

from evals.run import DEFAULT_WORKERS, positive_int, run_parallel

ROOT = Path(__file__).resolve().parent
CLIPS = ROOT / "dataset" / "release" / "v1" / "clips.jsonl"
AUDIO = ROOT / "dataset" / "release" / "v1"
SPLITS = ("dev", "holdout", "all")


def load_clips(split: str, ids: list[str] | None, path: Path = CLIPS) -> list[dict]:
    """Clips of the split, optionally narrowed to ids.

    Cases: split all -> every clip; dev / holdout -> that split only; an id not in the split
    -> ValueError (holdout ids need --split holdout|all); ids None -> the whole split.
    """
    clips = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    chosen = [c for c in clips if split == "all" or c["split"] == split]
    if ids:
        known = {c["id"] for c in chosen}
        missing = [i for i in ids if i not in known]
        if missing:
            raise ValueError(f"not in split {split!r}: {', '.join(missing)}")
        chosen = [c for c in chosen if c["id"] in ids]
    return chosen


def render(clip_id: str, dish: str, record: dict) -> str:
    """Markdown for one clip's sample.

    Cases: failure -> the reason and detail; recipe -> title, ingredients (amount or 'unknown',
    note), numbered steps (cue, note), notes, questions; empty lists -> '(none)'.
    """
    lines = [f"## {clip_id} · {dish}", ""]
    recipe = record.get("recipe")
    if recipe is None:
        lines += [f"**Failed:** `{record.get('failure')}`: {record.get('failure_detail')}", ""]
        return "\n".join(lines)
    lines += [f"**{recipe['title']}**", "", "Ingredients:"]
    lines += [f"- {i['name']}: {i['amount'] or '_unknown_'}" + (f" ({i['note']})" if i.get("note") else "")
              for i in recipe["ingredients"]] or ["- (none)"]
    lines += ["", "Steps:"]
    for n, s in enumerate(recipe["steps"], 1):
        extra = "".join([f" _cue: {s['cue']}_" if s.get("cue") else "", f" ({s['note']})" if s.get("note") else ""])
        lines.append(f"{n}. {s['text']}{extra}")
    if not recipe["steps"]:
        lines.append("(none)")
    lines += ["", f"Notes: {recipe.get('notes') or '(none)'}", "", "Questions:"]
    lines += [f"- {q['text']}" + (f" _(about {q['about']})_" if q.get("about") else "") for q in recipe["questions"]] or ["- (none)"]
    lines.append("")
    return "\n".join(lines)


def run_clip(clip: dict, *, hear=None, build=None) -> dict:
    """One clip end to end; failures are recorded, never raised (except setup errors).

    Cases:
    - success -> {"clip", "segments", "recipe", "seconds", "timing"}; timing = seconds for
      hear_prepare (Fish + prepare) and extract_check (model call(s) + rules)
    - hearing error (HearError, prepare ValueError) -> failure "transcription_failed"
    - PipelineFailure (no_speech, not_a_recipe, model_output_invalid) -> failure = its reason
    - ConfigError -> propagates (stop the run: keys missing)
    """
    from agent import contracts
    from agent.hear import HearError
    from agent.schema import PipelineFailure

    hear = hear or contracts.transcribe_file_for_eval
    build = build or contracts.build_recipe_from_segments
    out: dict = {"clip": clip["id"], "split": clip["split"], "dish": clip["dish"]}
    t0 = time.monotonic()
    try:
        _raw, segments = hear(AUDIO / clip["audio"]["path"], f"sample-{clip['id']}")
    except (HearError, ValueError) as exc:
        out.update(failure="transcription_failed", failure_detail=getattr(exc, "detail", None) or str(exc))
        out["seconds"] = round(time.monotonic() - t0, 1)
        out["timing"] = {"hear_prepare": out["seconds"]}
        return out
    t1 = time.monotonic()
    out["segments"] = [s.model_dump() for s in segments]
    try:
        recipe = build(segments, f"sample-{clip['id']}")
        out["recipe"] = recipe.model_dump()
    except PipelineFailure as exc:
        out.update(failure=exc.reason, failure_detail=exc.detail)
    t2 = time.monotonic()
    out["seconds"] = round(t2 - t0, 1)
    out["timing"] = {"hear_prepare": round(t1 - t0, 2), "extract_check": round(t2 - t1, 2)}
    return out


def main(argv: list[str] | None = None) -> int:
    """Cases: bad --cases -> exit 2; missing keys -> exit 2 'setup: ...'; else writes files, exit 0."""
    ap = argparse.ArgumentParser(prog="python -m evals.samples")
    ap.add_argument("--split", choices=list(SPLITS), default="dev")
    ap.add_argument("--cases", help="comma-separated clip ids within the split")
    ap.add_argument("--out", help="output folder (default evals/samples/<UTC date>)")
    ap.add_argument("--workers", type=positive_int, default=DEFAULT_WORKERS, help="clips run at once (Fish allows 5)")
    args = ap.parse_args(argv)
    try:
        clips = load_clips(args.split, args.cases.split(",") if args.cases else None)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    from agent import contracts

    try:
        model = contracts.prepare_local_run()
        from agent import config
        if config.load().hear_provider != "fish_audio":
            raise contracts.ConfigError("evals.samples needs HEAR_PROVIDER=fish_audio (local files)")
        config.load().require_fish_key()
    except contracts.ConfigError as exc:
        print(f"setup: {exc}", file=sys.stderr)
        return 2
    out_dir = Path(args.out) if args.out else ROOT / "samples" / dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"model: {model}; {len(clips)} clip(s) -> {out_dir}")
    parts = [f"# Pipeline samples ({dt.date.today().isoformat()}, model `{model}`, hearing Fish Audio)", ""]
    def one(clip: dict) -> dict:
        record = run_clip(clip)
        status = record.get("failure") or f"ok, {len(record['recipe']['questions'])} question(s)"
        print(f"{clip['id']} ({clip['split']}): {status} ({record['seconds']}s)")
        return record

    for clip, record in zip(clips, run_parallel(one, clips, args.workers)):
        (out_dir / f"{clip['id']}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        parts.append(render(clip["id"], clip["dish"], record))
    (out_dir / "README.md").write_text("\n".join(parts), encoding="utf-8")
    print(f"wrote {out_dir / 'README.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
