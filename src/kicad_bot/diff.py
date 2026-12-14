"""``kicad-bot-diff`` -- graphical schematic/PCB diff (KiDiff / KiBot diff).

Phase 3. Resolves a baseline ref (defaulting to the PR base), renders a visual
diff to ``diff.pdf``, and attaches it to the PR comment. Implemented in a later
build phase.
"""

from __future__ import annotations

import sys

from .publish import publish_error


def main(argv: list[str] | None = None) -> int:
    message = "kicad-bot-diff is not available in this build yet (Phase 3)."
    print(message, file=sys.stderr)
    # Record it, so the metrics, the `passed` output and the PR comment can't read "all passed".
    publish_error("diff", message, sys.argv[1:] if argv is None else argv)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
