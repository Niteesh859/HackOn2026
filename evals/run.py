"""Run the extraction pipeline on the eval cases and print a score table.

    python -m evals.run [--split dev|holdout|all] [--cases C01,C03] [--out PATH] [--fake]

- Default split is dev. Holdout (C06 C07 C09 C12) is for confirming a change only; never
  tune prompts on it. --cases picks cases inside the split: holdout ids need
  --split holdout or --split all.
- Calls agent.contracts.build_recipe_from_segments (the real model) for each case, unless
  --fake, which scores a 'perfect' recipe built from each case's truth (no model, no network).
- Saves raw outputs + scores to --out (default evals/runs/<UTC timestamp>.json).
Cases must exist: run `python -m evals.build_cases` first.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import traceback
from pathlib import Path

from evals.score import LABEL_TYPES, aggregate, load_case, score_case

ROOT = Path(__file__).resolve().parent
CASES = ROOT / "cases"
SPLITS = ("dev", "holdout", "all")


def _split_of(d: Path) -> str:
    return json.loads((d / "truth.json").read_text(encoding="utf-8"))["split"]


def select_cases(split: str, ids: list[str] | None) -> list[Path]:
    """Case folders to run, sorted by id. Exits (SystemExit with a message) on bad input.

    Cases:
    - unknown split -> SystemExit
    - evals/cases/ missing or holding no case (folder with truth.json) -> SystemExit
    - folders without truth.json (e.g. __pycache__) -> ignored
    - no ids: split dev / holdout -> cases with that split; all -> every case
    - ids given: an unknown id -> SystemExit naming it; repeated ids -> each case once
    - ids given with a holdout case while split is dev (the default) -> SystemExit
      (holdout guard); with split holdout or all -> allowed
    - ids given -> only those ids, whatever the split of the others
    - selection empty -> SystemExit
    """
    if split not in SPLITS:
        raise SystemExit(f"unknown split {split!r}; use one of {list(SPLITS)}")
    dirs = sorted(d for d in CASES.iterdir() if (d / "truth.json").is_file()) if CASES.exists() else []
    if not dirs:
        raise SystemExit("no cases in evals/cases/; run: python -m evals.build_cases")
    if ids:
        known = {d.name for d in dirs}
        missing = [i for i in ids if i not in known]
        if missing:
            raise SystemExit(f"unknown cases: {missing}")
        chosen = [d for d in dirs if d.name in ids]
        held = [d.name for d in chosen if _split_of(d) == "holdout"]
        if held and split == "dev":
            raise SystemExit(f"holdout cases {held} need --split holdout (or all); never tune on them")
        return chosen
    chosen = dirs if split == "all" else [d for d in dirs if _split_of(d) == split]
    if not chosen:
        raise SystemExit(f"no cases in split {split!r}")
    return chosen


DEFAULT_WORKERS = 4  # OpenRouter free: 20 requests/min; Fish: 5 concurrent requests


def positive_int(text: str) -> int:
    """argparse type. Cases: "1".."N" -> int; "0", "-1", "x" -> ArgumentTypeError."""
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be a whole number >= 1, got {text!r}")
    return value


def run_parallel(fn, items: list, workers: int) -> list:
    """fn over items with up to `workers` threads; results in input order.

    Cases: workers 1 -> plain loop (same thread); workers > 1 -> thread pool, order kept;
    fn raises -> the exception propagates (per-item failures are caught inside fn).
    """
    if workers <= 1 or len(items) <= 1:
        return [fn(x) for x in items]
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fn, items))


def run_pipeline(case: dict) -> tuple[dict | None, str | None, str | None]:
    """-> (recipe dict, failure reason, error detail). Imports the agent lazily.

    Cases:
    - pipeline returns a RecipeFile -> (recipe.model_dump(), None, None)
    - PipelineFailure -> (None, e.reason, e.detail)
    - any other Exception -> (None, "crash", "<Type>: <message>"); the run goes on
    - KeyboardInterrupt / SystemExit -> not caught, the run stops
    - agent.contracts cannot be imported, or a segment is invalid -> raises (setup error,
      not a per-case failure)
    """
    from agent.contracts import build_recipe_from_segments  # lazy: needs model config
    from agent.schema import PipelineFailure, Segment

    segments = [Segment.model_validate(s) for s in case["segments"]]
    try:
        recipe = build_recipe_from_segments(segments, recipe_id=case["id"])
        return recipe.model_dump(), None, None
    except PipelineFailure as e:
        return None, e.reason, e.detail
    except Exception as e:  # a crash is a failure too, but keep the trace for the run file
        return None, "crash", "".join(traceback.format_exception_only(e)).strip()


def _pct(n: int, d: int) -> str:
    """'3/4 (75%)'; '0/0' when d is 0 (no division)."""
    return f"{n}/{d}" + (f" ({100 * n / d:.0f}%)" if d else "")


def format_table(agg: dict, scores: list[dict]) -> str:
    """The printed table: per label type, the measures, then one row per case.

    Cases:
    - no comparable step pairs (pair_fraction None) -> order shown as counts only / "-"
    - zero denominators -> "0/0" without a percentage
    - failed case -> "FAILED <reason>", missed labels not listed
    - missed labels -> "missed L1,L3?" (? = needs judge)
    """
    lines = [f"{'type':<6}{'caught':>8}{'missed':>8}{'judge?':>8}{'total':>7}"]
    for t in LABEL_TYPES:
        b = agg["by_type"][t]
        lines.append(f"{t:<6}{b['caught']:>8}{b['missed']:>8}{b['needs_judge']:>8}{b['total']:>7}")
    lines.append(f"{'all':<6}{agg['labels_caught']:>8}{agg['labels_total'] - agg['labels_caught']:>8}"
                 f"{sum(b['needs_judge'] for b in agg['by_type'].values()):>8}{agg['labels_total']:>7}")
    lines.append("")
    pf = agg["order_pair_fraction"]
    tau = agg["kendall_tau"]
    lines += [
        f"expected questions asked : {_pct(agg['questions_expected_asked'], agg['questions_expected'])}",
        f"false alarms             : {agg['false_alarms']} (clean control: {agg['false_alarms_clean_control']}; "
        f"excused {agg['excused_questions']}, fixed-topic {agg['fixed_topic_questions']}, "
        f"questions total {agg['questions_total']})",
        f"ingredients found        : {_pct(agg['ingredients_found'], agg['ingredients_truth'])}",
        f"amounts right            : {_pct(agg['amounts_right'], agg['ingredients_truth'])}",
        f"steps matched            : {_pct(agg['steps_matched'], agg['steps_truth'])}",
        f"order right (pairs)      : {agg['order_concordant']}/{agg['order_concordant'] + agg['order_discordant']}"
        + (f" ({100 * pf:.0f}%), kendall tau {tau:.2f}" if pf is not None else ""),
        f"riya violations          : {agg['riya_violations']}",
        f"failures                 : {agg['failures']}/{agg['cases']}",
        f"needs judge              : {agg['needs_judge']}",
        "",
        f"{'case':<5}{'split':<8}{'labels':>8}{'asked':>7}{'FA':>4}{'amounts':>9}{'steps':>7}{'order':>7}  status",
    ]
    for s in scores:
        caught = sum(r["caught"] for r in s["labels"])
        o = s["order"]
        order = f"{o['pair_fraction']:.2f}" if o["pair_fraction"] is not None else "-"
        status = f"FAILED {s['failure']}" if s["failed"] else "ok"
        missed = [r["id"].split("-")[-1] + ("?" if r["needs_judge"] else "") for r in s["labels"] if not r["caught"]]
        if missed and not s["failed"]:
            status += " missed " + ",".join(missed)
        lines.append(
            f"{s['case_id']:<5}{s['split']:<8}{caught:>4}/{len(s['labels']):<3}"
            f"{s['questions']['expected_asked']:>3}/{s['questions']['expected']:<3}"
            f"{len(s['questions']['false_alarms']):>4}"
            f"{s['ingredients']['amounts_right']:>5}/{s['ingredients']['truth']:<3}"
            f"{o['matched_steps']:>3}/{o['truth_steps']:<3}{order:>7}  {status}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI: select cases, run the pipeline (or --fake), score, print, save. Returns 0.

    Cases:
    - --split outside dev/holdout/all -> argparse exits 2
    - --cases "C01, C03," -> ids stripped, blanks dropped; "--cases ," -> treated as no ids
    - bad selection (see select_cases) -> SystemExit with a message
    - --fake -> fake_recipe per case, no agent import, no model
    - real run with the model id for MODEL_PROVIDER missing (env and .env) -> SystemExit with a setup message before any case runs
    - a case failing (PipelineFailure or crash) -> recorded and scored as failed; run goes on
    - --out in a missing folder -> parents created; default evals/runs/<UTC stamp>[-fake].json
    """
    ap = argparse.ArgumentParser(description="Score the extraction pipeline on evals/cases/.")
    ap.add_argument("--split", choices=list(SPLITS), default="dev")
    ap.add_argument("--cases", help="comma-separated case ids within the split (holdout ids need --split holdout|all)")
    ap.add_argument("--out", help="run file (default evals/runs/<timestamp>.json)")
    ap.add_argument("--fake", action="store_true", help="score a perfect recipe built from truth; no model")
    ap.add_argument("--workers", type=positive_int, default=DEFAULT_WORKERS,
                    help=f"cases run at once (default {DEFAULT_WORKERS}; OpenRouter free allows 20 requests/min)")
    args = ap.parse_args(argv)

    ids = [c.strip() for c in args.cases.split(",") if c.strip()] if args.cases else None
    dirs = select_cases(args.split, ids)
    if not args.fake:
        from agent.contracts import ConfigError, prepare_local_run  # lazy: --fake needs no agent
        try:
            model_id = prepare_local_run()
        except ConfigError as e:
            raise SystemExit(f"setup: {e}")
        print(f"model: {model_id}", file=sys.stderr)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) if args.out else ROOT / "runs" / f"{stamp}{'-fake' if args.fake else ''}.json"

    def one(d: Path) -> dict:
        case = load_case(d)
        t0 = time.monotonic()
        if args.fake:
            from evals.fake import fake_recipe
            recipe, failure, detail = fake_recipe(case), None, None
        else:
            recipe, failure, detail = run_pipeline(case)
        secs = time.monotonic() - t0
        print(f"{case['id']}: {'FAILED ' + failure if failure else 'ok'} ({secs:.1f}s)", file=sys.stderr)
        return {"case_id": case["id"], "seconds": round(secs, 2), "failure": failure,
                "failure_detail": detail, "recipe": recipe, "score": score_case(recipe, failure, case)}

    results = run_parallel(one, dirs, args.workers)
    scores = [r["score"] for r in results]

    agg = aggregate(scores)
    table = format_table(agg, scores)
    run = {
        "created_utc": stamp, "mode": "fake" if args.fake else "pipeline",
        "split": "custom" if ids else args.split, "cases": [d.name for d in dirs],
        "dataset_version": json.loads((dirs[0] / "truth.json").read_text(encoding="utf-8"))["dataset_version"],
        "aggregate": agg, "results": results, "table": table,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(table)
    print(f"\nsaved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
