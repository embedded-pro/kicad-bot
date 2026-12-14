"""``kicad-bot-quickstart`` -- zero-config auto-detection and run.

Phase 5. Auto-detects ``*.kicad_sch`` / ``*.kicad_pcb``, generates a default
``kicad-bot.json``, and runs all enabled stages. Implemented in a later build
phase.
"""

from __future__ import annotations

import sys

from .publish import publish_error


def main(argv: list[str] | None = None) -> int:
    message = "kicad-bot-quickstart is not available in this build yet (Phase 5)."
    print(message, file=sys.stderr)
    # Record it, so the metrics, the `passed` output and the PR comment can't read "all passed".
    publish_error("quickstart", message, sys.argv[1:] if argv is None else argv)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
