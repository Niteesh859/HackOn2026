"""Names and helpers for the integration tests. The stack itself lives in infra/local/stack.py."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "infra/local"))
import stack  # noqa: E402

sys.path.pop(0)

BUCKET, FUNCTION, ORIGIN = stack.BUCKET, stack.FUNCTION, stack.ORIGIN
s3_event, invoke, deliver = stack.s3_event, stack.invoke, stack.deliver


def scenario(name: str, size: int | None = None) -> bytes:
    """Upload bytes that tell it_agent which scenario to play; padded with spaces to size.

    Cases: no size -> b"it:<name>"; size larger -> right-padded with spaces (it_agent strips them).
    """
    body = f"it:{name}".encode()
    return body.ljust(size, b" ") if size else body
