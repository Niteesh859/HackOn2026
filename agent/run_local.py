"""Run steps 3-4 on a segments file from your laptop (real Bedrock model).

    agent/.venv/bin/python -m agent.run_local tests/fixtures/segments.json
    agent/.venv/bin/python -m agent.run_local evals/cases/C01/segments.json --out /tmp/C01.json

Needs BEDROCK_MODEL_ID and AWS credentials (see agent/NOTES.md). Steps 2-4 (from a raw
Transcribe result) arrive with prepare.py.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .contracts import build_recipe_from_segments
from .schema import PipelineFailure, Segment


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("segments", type=Path, help="JSON list of segments")
    ap.add_argument("--recipe-id", default="local")
    ap.add_argument("--out", type=Path, help="write the recipe file here (default: stdout)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

    segments = [Segment.model_validate(s) for s in json.loads(args.segments.read_text())]
    try:
        recipe = build_recipe_from_segments(segments, args.recipe_id)
    except PipelineFailure as e:
        print(f"FAILED {e.reason}: {e.detail}", file=sys.stderr)
        return 1
    text = recipe.model_dump_json(indent=2)
    if args.out:
        args.out.write_text(text + "\n")
        print(f"wrote {args.out} ({len(recipe.questions)} questions)", file=sys.stderr)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
