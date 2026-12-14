"""``kicad-bot-bom`` -- BOM availability / lifecycle gate (KiBot + KiCost).

Phase 2. Drives KiBot's KiCost integration to fetch distributor pricing,
availability, and lifecycle status, then applies the ``fail-on-eol`` /
``fail-on-unavailable`` gates. Implemented in a later build phase.
"""

from __future__ import annotations

import sys

from .publish import publish_error


def main(argv: list[str] | None = None) -> int:
    message = "kicad-bot-bom is not available in this build yet (Phase 2)."
    print(message, file=sys.stderr)
    # Record it, so the metrics, the `passed` output and the PR comment can't read "all passed".
    publish_error("bom", message, sys.argv[1:] if argv is None else argv)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
