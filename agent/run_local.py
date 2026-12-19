"""Run steps 3-4 on a segments file from your laptop (real Bedrock model).

    agent/.venv/bin/python -m agent.run_local tests/fixtures/segments.json
    agent/.venv/bin/python -m agent.run_local evals/cases/C01/segments.json --out /tmp/C01.json

Needs the model settings for MODEL_PROVIDER (OPENROUTER_API_KEY + OPENROUTER_MODEL by default, or BEDROCK_MODEL_ID + AWS credentials; see agent/NOTES.md). Steps 2-4 (from a raw
Transcribe result) arrive with prepare.py.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from pydantic import ValidationError

from .contracts import ConfigError, build_recipe_from_segments, prepare_local_run
from .schema import PipelineFailure, Segment


def main(argv: list[str] | None = None) -> int:
    """Read a segments file, run steps 3-4, print or write the recipe file.

    Cases:
    - success, no --out -> recipe JSON on stdout, exit 0
    - success, --out PATH -> recipe JSON written to PATH, a one-line summary on stderr, exit 0
    - PipelineFailure -> "FAILED <reason>: <detail>" on stderr, nothing written, exit 1
    - segments file missing, unreadable, not JSON, or not a list of valid segments ->
      "cannot read segments: ..." on stderr, no model call, exit 2
    - model id for MODEL_PROVIDER missing (env and .env) or bad MODEL_TEMPERATURE -> "setup: ..." on stderr, exit 2, no model call
    - --recipe-id given -> used as the recipe id (default "local")
    - missing positional argument -> argparse usage error (SystemExit 2)
    - any other exception (credentials, programming error) -> propagates with a traceback
    """
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("segments", type=Path, help="JSON list of segments")
    ap.add_argument("--recipe-id", default="local")
    ap.add_argument("--out", type=Path, help="write the recipe file here (default: stdout)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

    try:
        data = json.loads(args.segments.read_text())
        if not isinstance(data, list):
            raise ValueError("expected a JSON list of segments")
        segments = [Segment.model_validate(s) for s in data]
    except (OSError, ValueError, ValidationError) as e:
        print(f"cannot read segments: {e}", file=sys.stderr)
        return 2
    try:
        prepare_local_run()
    except ConfigError as e:
        print(f"setup: {e}", file=sys.stderr)
        return 2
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
