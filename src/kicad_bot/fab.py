"""``kicad-bot-fab`` -- fabrication/documentation output package (KiBot).

Phase 4. Generates the configured KiBot output set (gerbers, drill, position,
BOM, 3D, schematic PDF), packages it as a zip, and applies
``fail-on-missing-output``. Implemented in a later build phase.
"""

from __future__ import annotations

import sys

from .publish import publish_error


def main(argv: list[str] | None = None) -> int:
    message = "kicad-bot-fab is not available in this build yet (Phase 4)."
    print(message, file=sys.stderr)
    # Record it, so the metrics, the `passed` output and the PR comment can't read "all passed".
    publish_error("fab", message, sys.argv[1:] if argv is None else argv)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
