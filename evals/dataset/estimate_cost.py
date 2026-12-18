"""Estimate (or, after generating, measure) what the 12 test clips cost on gemini-3.8-flash-tts.

Offline, no API key needed.
  python evals/dataset/estimate_cost.py            # estimate from the scripts
  python evals/dataset/estimate_cost.py --actual   # measure from out/manifests after generating

Billing model (official pricing page): text input per 1M tokens + audio output at 25 tokens/s.
Only spoken audio is billed; the 300 ms gaps are added locally and cost nothing.
"""
from __future__ import annotations

import argparse
import json

from clips import load
from common import (AUDIO_TOKENS_PER_SECOND, MANIFEST_DIR, PRICES, PRICE_SWITCH, USAGE_FILE, current_period)

CHARS_PER_TOKEN = 3.0        # conservative for Hinglish in Latin script (English is ~4)
VOICE_SAMPLE_SECONDS = 10.0  # assumed preview length per designed voice; billing for this is not documented
SPEEDS = {"fast": 3.0, "target": 2.5, "slow": 2.0}  # spoken words per second; the spec targets ~150 words/min


def usd(tokens: float, rate_per_m: float) -> float:
    return tokens * rate_per_m / 1_000_000


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--actual", action="store_true", help="use real turn lengths from out/manifests")
    args = ap.parse_args()

    _, clips, _, _ = load()
    rows = []
    for c in clips:
        in_tokens = sum(len(t.text) + len(t.style) for t in c.turns) / CHARS_PER_TOKEN
        if args.actual:
            path = MANIFEST_DIR / f"{c.id}.json"
            if not path.exists():
                continue
            m = json.loads(path.read_text())
            secs = {k: sum(t["end_s"] - t["start_s"] for t in m["turns"]) for k in SPEEDS}
        else:
            secs = {k: c.words / wps for k, wps in SPEEDS.items()}
        rows.append((c, len(c.turns), in_tokens, secs))

    if not rows:
        raise SystemExit("no manifests in out/manifests yet; run generate.py first or drop --actual")

    print(f"{'Clip':5} {'Words':>5} {'Calls':>5} {'In tok':>7} {'Audio s':>8} {'Out tok':>8} {'USD now':>9}")
    p = PRICES["standard"][current_period()]
    for c, calls, tin, secs in rows:
        tout = secs["target"] * AUDIO_TOKENS_PER_SECOND
        print(f"{c.id:5} {c.words:>5} {calls:>5} {tin:>7.0f} {secs['target']:>8.1f} {tout:>8.0f} "
              f"{usd(tin, p['input']) + usd(tout, p['output']):>9.5f}")

    total_in = sum(r[2] for r in rows)
    total_calls = sum(r[1] for r in rows)
    voice_out = 2 * VOICE_SAMPLE_SECONDS * AUDIO_TOKENS_PER_SECOND

    print(f"\n{len(rows)} clips, {total_calls} TTS calls, ~{total_in:,.0f} text input tokens.")
    label = "measured" if args.actual else "estimated"
    for speed in (["target"] if args.actual else ["fast", "target", "slow"]):
        secs = sum(r[3][speed] for r in rows)
        tout = secs * AUDIO_TOKENS_PER_SECOND
        print(f"\nAudio {label} ({speed}): {secs/60:.1f} min -> {tout:,.0f} audio tokens")
        for tier in ("standard", "batch"):
            for period in ("until_2026", "from_2027"):
                pr = PRICES[tier][period]
                clips_usd = usd(total_in, pr["input"]) + usd(tout, pr["output"])
                voices_usd = usd(voice_out, pr["output"])
                when = f"before {PRICE_SWITCH}" if period == "until_2026" else f"from {PRICE_SWITCH}"
                print(f"  {tier:8} {when:18} clips ${clips_usd:.4f}  + 2 voice samples ${voices_usd:.4f}"
                      f"  = ${clips_usd + voices_usd:.4f}")
    if args.actual and USAGE_FILE.exists():
        billed_in = billed_out = calls = 0
        for line in USAGE_FILE.read_text().splitlines():
            u = (json.loads(line).get("usage") or {})
            if isinstance(u, dict):
                billed_in += u.get("total_input_tokens") or 0
                billed_out += u.get("total_output_tokens") or 0
                calls += 1
        pr = PRICES["standard"][current_period()]
        print(f"\nBilled per API usage ({calls} calls in out/usage.jsonl, incl. any redos): "
              f"{billed_in:,} in + {billed_out:,} out tokens = "
              f"${usd(billed_in, pr['input']) + usd(billed_out, pr['output']):.4f} at today's standard rate")
    print("\nNotes: free tier = $0 (prompts may be used by Google). Batch is listed for reference only;"
          "\ngenerate.py makes standard interactive calls. A full regeneration doubles the clip cost.")


if __name__ == "__main__":
    main()
