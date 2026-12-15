"""The docs say which stages exist, and they must agree with the code.

A stub stage (``kicad-bot-<stage>`` that only reports "not available in this
build") must read as planned everywhere a user picks options; a shipped stage
must stop reading as planned.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STAGES = {"bom": "run-bom-check", "diff": "run-diff", "fab": "run-fab"}


def is_stub(stage: str) -> bool:
    return "not available in this build" in (ROOT / "src" / "kicad_bot" / f"{stage}.py").read_text()


def readme_row(stage: str) -> str:
    cli = f"`kicad-bot-{stage}`"
    rows = [r for r in (ROOT / "README.md").read_text().splitlines() if r.startswith("|") and cli in r]
    assert len(rows) == 1, f"README capabilities table needs one row for {cli}"
    return rows[0]


def input_description(flag: str) -> str:
    m = re.search(rf"^  {re.escape(flag)}:\n    description: \"([^\"]*)\"", (ROOT / "action.yml").read_text(), re.M)
    assert m, f"action.yml has no description for {flag}"
    return m.group(1)


@pytest.mark.parametrize("stage", sorted(STAGES))
def test_status_matches_code(stage: str) -> None:
    flag = STAGES[stage]
    planned = is_stub(stage)
    assert ("planned" in readme_row(stage)) is planned
    assert input_description(flag).startswith("Planned") is planned


@pytest.mark.parametrize("stage", sorted(s for s in STAGES if is_stub(s)))
def test_readme_never_enables_a_stub(stage: str) -> None:
    # A copied example must not turn on a stage that fails the run.
    assert not re.search(rf'{STAGES[stage]}:\s*"true"', (ROOT / "README.md").read_text())
