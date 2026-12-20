"""One HTML page showing each clip's input (audio + transcript) next to its output (recipe).

    python -m evals.samples_html [DIR]      # DIR default: newest folder in evals/samples/

Reads the per-clip JSON files evals/samples.py wrote in DIR and the answer key in
evals/dataset/release/v1/clips.jsonl, and writes DIR/index.html. No network, no model.
The Checks table scores each shown recipe with evals/score.py against evals/cases/<clip>/,
next to the newest real eval run in evals/runs/ (which reads the reference transcript).
Audio plays from the dataset folder through a relative link, so open the page from the repo.
"""

from __future__ import annotations

import html
import json
import os
import sys
from pathlib import Path

from evals.score import load_case, score_case

ROOT = Path(__file__).resolve().parent
SAMPLES = ROOT / "samples"
CLIPS = ROOT / "dataset" / "release" / "v1" / "clips.jsonl"
AUDIO_DIR = ROOT / "dataset" / "release" / "v1"
CASES = ROOT / "cases"
RUNS = ROOT / "runs"

CSS = """
:root { --ink:#1d1d1f; --muted:#6e6e73; --line:#e3e3e8; --dadi:#fff7ec; --dadi-b:#e8a33d;
        --riya:#eef4ff; --riya-b:#5b8def; --warn:#b3261e; --ok:#1e7d34; --bg:#fafafa; }
* { box-sizing:border-box; }
body { margin:0; font:15px/1.5 system-ui,-apple-system,"Segoe UI","Noto Sans","Noto Sans Devanagari",sans-serif;
       color:var(--ink); background:var(--bg); }
header { padding:28px 32px 8px; max-width:1280px; margin:auto; }
h1 { margin:0 0 4px; font-size:24px; }
.sub { color:var(--muted); margin:0; }
main { max-width:1280px; margin:auto; padding:8px 32px 48px; }
table.sum { border-collapse:collapse; width:100%; margin:16px 0 24px; background:#fff; border:1px solid var(--line); }
table.sum th, table.sum td { text-align:left; padding:6px 10px; border-bottom:1px solid var(--line); font-size:14px; }
table.sum th { background:#f2f2f5; font-weight:600; }
table.sum a { color:inherit; }
.clip { background:#fff; border:1px solid var(--line); border-radius:10px; margin:0 0 28px; overflow:hidden; }
.clip > h2 { margin:0; padding:14px 18px; font-size:18px; border-bottom:1px solid var(--line); display:flex; gap:12px;
             align-items:baseline; flex-wrap:wrap; }
.tag { font-size:12px; font-weight:600; padding:2px 8px; border-radius:99px; background:#f2f2f5; color:var(--muted); }
.tag.hold { background:#fdecea; color:var(--warn); }
.cols { display:grid; grid-template-columns:1fr 1fr; }
.col { padding:16px 18px; min-width:0; }
.col + .col { border-left:1px solid var(--line); }
.col h3 { margin:0 0 10px; font-size:13px; letter-spacing:.06em; text-transform:uppercase; color:var(--muted); }
audio { width:100%; margin-bottom:12px; }
.seg { border-left:4px solid var(--dadi-b); background:var(--dadi); padding:6px 10px; margin:0 0 6px; border-radius:4px; }
.seg.other { border-color:var(--riya-b); background:var(--riya); }
.seg .who { font-size:12px; font-weight:600; color:var(--muted); }
.title { font-size:20px; font-weight:700; margin:0 0 8px; }
table.ing { border-collapse:collapse; width:100%; margin-bottom:12px; }
table.ing td { padding:4px 6px; border-bottom:1px solid var(--line); vertical-align:top; }
.unknown { color:var(--warn); font-weight:600; }
.note { color:var(--muted); font-size:13px; }
ol.steps { padding-left:22px; margin:0 0 12px; }
ol.steps li { margin-bottom:6px; }
.cue { display:inline-block; font-size:13px; background:#eef8f0; color:var(--ok); border-radius:4px; padding:0 6px; margin-left:4px; }
button.t { font:12px ui-monospace,monospace; border:1px solid var(--line); background:#fff; border-radius:4px; cursor:pointer;
           padding:0 5px; margin-right:6px; color:var(--muted); }
button.t:hover { border-color:var(--ink); color:var(--ink); }
.q { background:#fffbe6; border:1px solid #f1df99; border-radius:6px; padding:6px 10px; margin:0 0 6px; }
.fail { color:var(--warn); font-weight:600; }
details { margin-top:14px; border-top:1px dashed var(--line); padding-top:10px; }
summary { cursor:pointer; color:var(--muted); font-weight:600; }
details ul, details ol { margin:6px 0; }
.label { font-size:13px; margin:2px 0; }
.label b { display:inline-block; min-width:22px; }
table.sum td.ok { color:var(--ok); font-weight:600; }
table.sum td.bad { color:var(--warn); font-weight:600; }
table.sum td.look { color:#8a5a00; font-weight:600; }
table.sum tr.total td { background:#f2f2f5; font-weight:700; }
ul.why { margin:0; padding-left:16px; font-size:13px; }
ul.why li.look { color:#8a5a00; }
h2.sec { font-size:18px; margin:28px 0 4px; }
@media (max-width: 900px) { .cols { grid-template-columns:1fr; } .col + .col { border-left:0; border-top:1px solid var(--line); } }
"""

JS = """
document.querySelectorAll('button.t').forEach(b => b.addEventListener('click', () => {
  const a = document.getElementById(b.dataset.audio); a.currentTime = parseFloat(b.dataset.t); a.play();
}));
"""

TYPE_NAMES = {"U": "Unsaid amount", "F": "Feel cue", "O": "Out of order", "S": "Self-correction",
              "N": "Not an instruction", "X": "Skipped step"}


def esc(value: object) -> str:
    """HTML-escaped text. Cases: None -> ""; any value -> str(value) escaped (quotes too)."""
    return "" if value is None else html.escape(str(value), quote=True)


def fmt_time(seconds: float) -> str:
    """Cases: 0 -> "0:00"; 65.4 -> "1:05"; negative -> "0:00"."""
    s = max(0, int(seconds))
    return f"{s // 60}:{s % 60:02d}"


def render_input(record: dict, audio_href: str | None, audio_id: str) -> str:
    """Left column: audio player (if any) and the segments the model saw.

    Cases: no segments (hearing failed) -> a note; main -> "Dadi (main)"; other -> "Riya / other",
    tinted blue; low-confidence words listed when present.
    """
    parts = ["<h3>Input · what was heard</h3>"]
    if audio_href:
        parts.append(f'<audio id="{audio_id}" controls preload="none" src="{esc(audio_href)}"></audio>')
    segments = record.get("segments") or []
    if not segments:
        parts.append('<p class="note">No transcript (hearing failed).</p>')
    for s in segments:
        other = s["speaker"] == "other"
        who = "Riya / other" if other else "Dadi (main)"
        low = f' · unsure: {esc(", ".join(s["low_confidence_words"]))}' if s.get("low_confidence_words") else ""
        parts.append(f'<div class="seg{" other" if other else ""}"><div class="who">[{s["id"]}] {who} · '
                     f'{fmt_time(s["start"])}–{fmt_time(s["end"])}{low}</div>{esc(s["text"])}</div>')
    return "\n".join(parts)


def render_output(record: dict, audio_id: str | None) -> str:
    """Right column: the recipe file as a cook would read it.

    Cases: failure -> reason + detail; amount null -> "unknown" in red; cue -> green chip;
    step start time -> button that plays the audio from there (only when audio_id is given);
    empty lists -> "(none)"; notes null -> no notes block.
    """
    parts = ["<h3>Output · recipe file</h3>"]
    recipe = record.get("recipe")
    if recipe is None:
        parts.append(f'<p class="fail">Failed: {esc(record.get("failure"))}</p><p class="note">{esc(record.get("failure_detail"))}</p>')
        return "\n".join(parts)
    parts.append(f'<p class="title">{esc(recipe["title"])}</p>')
    parts.append("<b>Ingredients</b>")
    if recipe["ingredients"]:
        rows = []
        for i in recipe["ingredients"]:
            amount = esc(i["amount"]) if i["amount"] else '<span class="unknown">unknown</span>'
            note = f'<div class="note">{esc(i["note"])}</div>' if i.get("note") else ""
            rows.append(f"<tr><td>{esc(i['name'])}{note}</td><td>{amount}</td></tr>")
        parts.append('<table class="ing">' + "".join(rows) + "</table>")
    else:
        parts.append('<p class="note">(none)</p>')
    parts.append("<b>Steps</b>")
    items = []
    for s in recipe["steps"]:
        t = ""
        if audio_id is not None and s.get("start_seconds") is not None:
            t = (f'<button class="t" data-audio="{audio_id}" data-t="{s["start_seconds"]}" '
                 f'title="play from here">▶ {fmt_time(s["start_seconds"])}</button>')
        cue = f'<span class="cue">{esc(s["cue"])}</span>' if s.get("cue") else ""
        note = f'<div class="note">{esc(s["note"])}</div>' if s.get("note") else ""
        items.append(f"<li>{t}{esc(s['text'])}{cue}{note}</li>")
    parts.append('<ol class="steps">' + "".join(items) + "</ol>" if items else '<p class="note">(none)</p>')
    if recipe.get("notes"):
        parts.append(f'<b>Notes</b><p>{esc(recipe["notes"])}</p>')
    parts.append("<b>Questions for the family</b>")
    if recipe["questions"]:
        parts += [f'<div class="q">❓ {esc(q["text"])}</div>' for q in recipe["questions"]]
    else:
        parts.append('<p class="note">(none: nothing missing)</p>')
    return "\n".join(parts)


def render_key(clip: dict | None) -> str:
    """Collapsible answer key from the dataset. Cases: clip None -> ""; truth + labels listed."""
    if not clip:
        return ""
    truth = clip.get("truth", {})
    ing = "".join(f"<li>{esc(i['item'])}{' (optional)' if i.get('optional') else ''}</li>" for i in truth.get("ingredients", []))
    steps = "".join(f"<li>{esc(s)}</li>" for s in truth.get("steps", []))
    labels = "".join(
        f'<p class="label"><b>{esc(l["type"])}</b> {esc(TYPE_NAMES.get(l["type"], ""))}: “{esc(l["phrase"])}” → '
        f'{esc(l.get("expected_handling") or l.get("action"))}</p>' for l in clip.get("labels", []))
    return (f"<details><summary>Answer key (true recipe and planted traps)</summary>"
            f"<b>Ingredients</b><ul>{ing}</ul><b>Steps</b><ol>{steps}</ol>"
            f"<b>Traps</b>{labels or '<p class=note>(none: clean clip)</p>'}</details>")


def summary_row(record: dict) -> str:
    """One row of the top table. Cases: failure -> status in red; else counts and timings."""
    t = record.get("timing") or {}
    r = record.get("recipe")
    status = (f'<span class="fail">{esc(record.get("failure"))}</span>' if r is None else
              f"{len(r['ingredients'])} ingredients, {len(r['steps'])} steps, {len(r['questions'])} questions")
    hear = f"{t['hear_prepare']:.1f}s" if "hear_prepare" in t else "–"
    model = f"{t['extract_check']:.1f}s" if "extract_check" in t else "–"
    return (f'<tr><td><a href="#{esc(record["clip"])}">{esc(record["clip"])}</a></td><td>{esc(record.get("dish"))}</td>'
            f"<td>{esc(record.get('split'))}</td><td>{esc(r['title']) if r else ''}</td><td>{status}</td>"
            f"<td>{hear}</td><td>{model}</td></tr>")


OVERLAP_MIN = 0.3


def map_segments(heard: list[dict], key: list[dict]) -> dict[int, list[int]]:
    """Heard (Fish) segment id -> the answer-key segment ids it overlaps in time.

    A key segment counts when the shared time is >= OVERLAP_MIN of the shorter of the two
    (so a Fish turn that runs a word into the next key turn does not pick that turn up).
    Cases: no overlap at all -> the key segment with the closest midpoint; zero-length segment
    -> closest midpoint; empty key -> {} ; ids kept in key order."""
    out = {}
    if not key:
        return out
    for h in heard:
        hs, he = float(h.get("start", 0)), float(h.get("end", 0))
        ids = []
        for k in key:
            ks, ke = float(k["start"]), float(k["end"])
            shared = min(he, ke) - max(hs, ks)
            shorter = min(he - hs, ke - ks)
            if shared > 0 and shorter > 0 and shared >= OVERLAP_MIN * shorter:
                ids.append(k["id"])
        if not ids:
            mid = (hs + he) / 2
            ids = [min(key, key=lambda k: abs((float(k["start"]) + float(k["end"])) / 2 - mid))["id"]]
        out[h["id"]] = ids
    return out


def remap_recipe(recipe: dict, mapping: dict[int, list[int]]) -> dict:
    """A copy of the recipe with every from_segments rewritten from heard ids to key ids.

    Cases: id not in mapping -> dropped; duplicates removed, order kept; missing or None
    from_segments -> []; the input recipe is not changed."""
    def conv(ids):
        seen = []
        for i in ids or []:
            for k in mapping.get(i, []):
                if k not in seen:
                    seen.append(k)
        return seen
    return {**recipe,
            "ingredients": [{**x, "from_segments": conv(x.get("from_segments"))} for x in recipe.get("ingredients") or []],
            "steps": [{**x, "from_segments": conv(x.get("from_segments"))} for x in recipe.get("steps") or []]}


def score_record(record: dict, case: dict) -> dict:
    """Score the recipe shown for one clip with the eval scorer.

    The recipe cites Fish segment ids; the answer key has its own segments. from_segments are
    mapped to key ids by time (map_segments) before scoring, and the Riya rule is checked
    against the clip's own heard segments (who Fish said was speaking).
    Cases: recipe None -> failed score (every label missed); heard segments missing -> ids
    unmapped (dropped)."""
    recipe = record.get("recipe")
    mapped = remap_recipe(recipe, map_segments(record.get("segments") or [], case["segments"])) if recipe else None
    score = score_case(mapped, record.get("failure"), case)
    if recipe:
        other = {g.get("id") for g in record.get("segments") or [] if g.get("speaker") == "other"}
        score["riya_violations"] = [x.get("id") for x in [*recipe.get("ingredients", []), *recipe.get("steps", [])]
                                    if other & set(x.get("from_segments") or [])]
    return score


def check_counts(score: dict) -> dict:
    """Pass / needs-a-look / fail counts and the list of what went wrong for one score.

    Cases: a missed label flagged needs_judge counts as "look" (the rule scorer cannot compare
    the Devanagari cue with the Roman answer key), not as a fail; unsaid expected amount (None)
    shown as "unsaid"; no labels -> 0/0."""
    labels = score["labels"]
    passed = sum(l["caught"] for l in labels)
    look = [l for l in labels if not l["caught"] and l["needs_judge"]]
    fail = [l for l in labels if not l["caught"] and not l["needs_judge"]]
    why = []
    for l in fail:
        why.append(("bad", f"{l['id']} {TYPE_NAMES.get(l['type'], l['type'])}: {l['detail']}"))
    for l in look:
        why.append(("look", f"{l['id']} {TYPE_NAMES.get(l['type'], l['type'])}: {l['detail']}"))
    for r in score["ingredients"]["rows"]:
        if not r["right"]:
            got = "missing" if r["output"] is None else (r["got"] or "unknown")
            why.append(("bad", f"amount of {r['truth']}: expected {r['expected'] or 'unsaid'}, got {got}"))
    for q in score["questions"]["false_alarms"]:
        why.append(("bad", f"false alarm question {q['id']}: {q['text']}"))
    for v in score["riya_violations"]:
        why.append(("bad", f"{v} uses something only Riya said"))
    if score["failed"]:
        why.insert(0, ("bad", f"pipeline failed: {score['failure']}"))
    q = score["questions"]
    ing = score["ingredients"]
    o = score["order"]
    return {"labels": len(labels), "passed": passed, "look": len(look), "fail": len(fail),
            "q_expected": q["expected"], "q_asked": q["expected_asked"], "false_alarms": len(q["false_alarms"]),
            "amounts": ing["truth"], "amounts_right": ing["amounts_right"],
            "steps": o["truth_steps"], "steps_found": o["matched_steps"], "tau": o["kendall_tau"],
            "riya": len(score["riya_violations"]), "why": why}


def newest_run(runs_dir: Path = RUNS) -> dict | None:
    """The newest real eval run (not a -fake run) as {case_id: (labels caught, labels)}, plus its file name.

    Cases: no folder or no real run -> None; a result with no score -> skipped."""
    files = sorted(f for f in runs_dir.glob("*.json") if not f.stem.endswith("-fake")) if runs_dir.exists() else []
    if not files:
        return None
    data = json.loads(files[-1].read_text(encoding="utf-8"))
    per = {}
    for r in data.get("results", []):
        sc = r.get("score")
        if sc:
            per[r["case_id"]] = (sum(l["caught"] for l in sc["labels"]), len(sc["labels"]))
    return {"file": files[-1].name, "cases": per}


def _cell(n: int, d: int) -> str:
    """Cases: d 0 -> "–"; n == d -> green; else red."""
    if d == 0:
        return "<td>–</td>"
    return f'<td class="{"ok" if n == d else "bad"}">{n}/{d}</td>'


def render_checks(records: list[dict], scores: dict[str, dict], run: dict | None) -> str:
    """The Checks section: one row per scored clip, a total row, and what failed.

    Cases: no scores -> ""; clip without a case -> skipped; run None -> eval column "–"."""
    rows, tot = [], {}
    for r in records:
        sc = scores.get(r["clip"])
        if sc is None:
            continue
        c = check_counts(sc)
        for k, v in c.items():
            if k not in ("why", "tau"):
                tot[k] = tot.get(k, 0) + v
        ev = (run or {}).get("cases", {}).get(r["clip"])
        ev_cell = _cell(*ev) if ev else "<td>–</td>"
        why = "".join(f'<li class="{k}">{esc(t)}</li>' for k, t in c["why"]) or "<li>nothing</li>"
        rows.append(
            f'<tr><td><a href="#{esc(r["clip"])}">{esc(r["clip"])}</a></td><td>{esc(r.get("split"))}</td>'
            f'{_cell(c["passed"], c["labels"])}<td class="{"look" if c["look"] else ""}">{c["look"] or ""}</td>'
            f'<td class="{"bad" if c["fail"] else ""}">{c["fail"] or ""}</td>'
            f'{_cell(c["q_asked"], c["q_expected"])}<td class="{"bad" if c["false_alarms"] else ""}">{c["false_alarms"]}</td>'
            f'{_cell(c["amounts_right"], c["amounts"])}<td>{c["steps_found"]}/{c["steps"]}</td>'
            f'<td>{"–" if c["tau"] is None else format(c["tau"], ".2f")}</td>'
            f'<td class="{"bad" if c["riya"] else "ok"}">{c["riya"]}</td>{ev_cell}<td><ul class="why">{why}</ul></td></tr>')
    if not rows:
        return ""
    ev_tot = [v for k, v in (run or {}).get("cases", {}).items() if k in scores]
    ev_total = _cell(sum(a for a, _ in ev_tot), sum(b for _, b in ev_tot)) if ev_tot else "<td>–</td>"
    rows.append(
        f'<tr class="total"><td>Total</td><td></td>{_cell(tot["passed"], tot["labels"])}<td>{tot["look"]}</td>'
        f'<td>{tot["fail"]}</td>{_cell(tot["q_asked"], tot["q_expected"])}<td>{tot["false_alarms"]}</td>'
        f'{_cell(tot["amounts_right"], tot["amounts"])}<td>{tot["steps_found"]}/{tot["steps"]}</td><td></td>'
        f'<td>{tot["riya"]}</td>{ev_total}<td></td></tr>')
    run_note = (f"The <b>Eval run</b> column is the official recipe eval ({esc(run['file'])}), which feeds the "
                "dataset's reference transcript instead of what Fish heard." if run else "")
    return (
        "<h2 class='sec'>Checks: what passed and what failed</h2>"
        "<p class='sub'>Each recipe on this page scored by <code>evals/score.py</code> against the clip's answer key. "
        "<b>Traps</b> = planted problems (unsaid amounts, feel cues, out-of-order, self-corrections, chatter, skipped steps). "
        "<b>Look</b> = the cue is in the recipe in Devanagari but the rule scorer compares it with the Roman key, so a "
        f"person should check it; it is not counted as a fail. {run_note}</p>"
        "<table class='sum'><tr><th>Clip</th><th>Split</th><th>Traps passed</th><th>Look</th><th>Failed</th>"
        "<th>Expected questions</th><th>False alarms</th><th>Amounts right</th><th>Steps found</th><th>Order τ</th>"
        f"<th>Riya used</th><th>Eval run traps</th><th>What failed</th></tr>{''.join(rows)}</table>")


def render_page(records: list[dict], clips: dict[str, dict], audio_href,
                scores: dict[str, dict] | None = None, run: dict | None = None) -> str:
    """The whole page. audio_href(clip) -> relative URL or None.

    Cases: no records -> page with an empty table; records in the given order; scores None ->
    no Checks section.
    """
    rows = "".join(summary_row(r) for r in records)
    checks = render_checks(records, scores or {}, run)
    cards = []
    for r in records:
        clip = clips.get(r["clip"])
        aid = f"audio-{r['clip']}"
        href = audio_href(clip) if clip else None
        tag = '<span class="tag hold">holdout</span>' if r.get("split") == "holdout" else '<span class="tag">dev</span>'
        cards.append(
            f'<section class="clip" id="{esc(r["clip"])}"><h2>{esc(r["clip"])} · {esc(r.get("dish"))} {tag}</h2>'
            f'<div class="cols"><div class="col">{render_input(r, href, aid)}</div>'
            f'<div class="col">{render_output(r, aid if href else None)}{render_key(clip)}</div></div></section>')
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>Andaaz Se · pipeline samples</title><style>{CSS}</style></head><body>"
        "<header><h1>Andaaz Se · what goes in, what comes out</h1>"
        "<p class='sub'>Each clip: the audio and what Fish Audio heard (left) → the recipe file the pipeline wrote (right). "
        "Orange = Dadi (main speaker), blue = Riya / other. Click ▶ on a step to hear that moment.</p></header><main>"
        "<table class='sum'><tr><th>Clip</th><th>Dish</th><th>Split</th><th>Title</th><th>Output</th>"
        f"<th>Hear</th><th>Model</th></tr>{rows}</table>{checks}<h2 class='sec'>Each clip</h2>{''.join(cards)}</main><script>{JS}</script></body></html>")


def build(sample_dir: Path, clips_path: Path = CLIPS, cases_dir: Path = CASES, runs_dir: Path = RUNS) -> Path:
    """Write sample_dir/index.html from sample_dir/C*.json. Returns its path.

    Cases: no JSON files -> FileNotFoundError; audio file missing -> that clip has no player;
    clip without evals/cases/<clip>/ -> not in the Checks table.
    """
    files = sorted(sample_dir.glob("C*.json"))
    if not files:
        raise FileNotFoundError(f"no C*.json samples in {sample_dir}")
    records = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    clips = {}
    if clips_path.exists():
        clips = {c["id"]: c for c in (json.loads(x) for x in clips_path.read_text(encoding="utf-8").splitlines() if x.strip())}

    def audio_href(clip: dict) -> str | None:
        path = AUDIO_DIR / clip["audio"]["path"]
        return os.path.relpath(path, sample_dir) if path.exists() else None

    scores = {r["clip"]: score_record(r, load_case(cases_dir / r["clip"]))
              for r in records if (cases_dir / r["clip"] / "truth.json").is_file()}
    out = sample_dir / "index.html"
    out.write_text(render_page(records, clips, audio_href, scores, newest_run(runs_dir)), encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    """Cases: no DIR and no samples folders -> exit 2; DIR without samples -> exit 2; else writes, exit 0."""
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        target = Path(argv[0])
    else:
        dirs = sorted(d for d in SAMPLES.glob("*") if d.is_dir()) if SAMPLES.exists() else []
        if not dirs:
            print("error: no evals/samples/<date>/ folder; run python -m evals.samples first", file=sys.stderr)
            return 2
        target = dirs[-1]
    try:
        out = build(target)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
