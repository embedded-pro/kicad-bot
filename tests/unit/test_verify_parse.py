"""Unit tests for the kicad-cli ERC/DRC report parser and gate logic."""

from __future__ import annotations

import json
from pathlib import Path

from kicad_bot.verify import build_result, parse_report, parse_report_file


def test_parse_erc_groups_sheet_violations(fixtures_dir: Path) -> None:
    data = json.loads((fixtures_dir / "erc_sample.json").read_text())
    report = parse_report(data, "erc")
    counts = report.counts_by_severity()
    # The excluded warning is dropped from severity counts.
    assert counts == {"error": 1, "warning": 1, "ignore": 0}


def test_parse_drc_counts_unconnected_as_error(fixtures_dir: Path) -> None:
    report = parse_report_file(fixtures_dir / "drc_sample.json", "drc")
    counts = report.counts_by_severity()
    # 1 explicit error + 1 unconnected item (error); excluded warning dropped.
    assert counts["error"] == 2
    assert counts["warning"] == 0


def test_gated_count_respects_threshold(fixtures_dir: Path) -> None:
    report = parse_report_file(fixtures_dir / "erc_sample.json", "erc")
    assert report.gated_count("error") == 1
    assert report.gated_count("warning") == 2  # error + warning
    assert report.gated_count("all") == 2  # no ignore-severity items here


def test_excluded_violations_never_gate() -> None:
    data = {
        "source": "x.kicad_pcb",
        "violations": [{"severity": "error", "type": "clearance", "description": "x", "excluded": True}],
    }
    report = parse_report(data, "drc")
    assert report.gated_count("error") == 0


def test_build_result_fails_when_gate_tripped(fixtures_dir: Path) -> None:
    erc = parse_report_file(fixtures_dir / "erc_sample.json", "erc")
    drc = parse_report_file(fixtures_dir / "drc_sample.json", "drc")
    result = build_result(erc, drc, fail_on_erc=True, fail_on_drc=True, severity="error")
    assert result.passed is False
    gates = {g.name: g for g in result.gates}
    assert gates["fail-on-erc"].count == 1
    assert gates["fail-on-drc"].count == 2


def test_build_result_passes_when_gate_disabled(fixtures_dir: Path) -> None:
    erc = parse_report_file(fixtures_dir / "erc_sample.json", "erc")
    drc = parse_report_file(fixtures_dir / "drc_sample.json", "drc")
    result = build_result(erc, drc, fail_on_erc=False, fail_on_drc=False, severity="error")
    assert result.passed is True


def test_build_result_handles_missing_board(fixtures_dir: Path) -> None:
    erc = parse_report_file(fixtures_dir / "erc_sample.json", "erc")
    result = build_result(erc, None, fail_on_erc=False, fail_on_drc=True, severity="error")
    gates = {g.name: g for g in result.gates}
    # A DRC gate that is on with no board to check fails: a check that did not run is not a pass.
    assert gates["fail-on-drc"].enabled is True
    assert gates["fail-on-drc"].passed is False
    assert "did not run" in gates["fail-on-drc"].detail
    assert result.summary["drc_violations"] == "n/a (no board)"
    # A schematic-only project turns the DRC gate off.
    assert build_result(erc, None, fail_on_erc=False, fail_on_drc=False, severity="error").passed is True


def test_build_result_fails_without_schematic(fixtures_dir: Path) -> None:
    drc = parse_report(json.loads('{"source": "b.kicad_pcb", "violations": []}'), "drc")
    result = build_result(None, drc, fail_on_erc=True, fail_on_drc=True, severity="error")
    assert result.passed is False
    assert build_result(None, drc, fail_on_erc=False, fail_on_drc=True, severity="error").passed is True


def test_erc_report_counts_sheets(fixtures_dir: Path) -> None:
    assert parse_report_file(fixtures_dir / "erc_sample.json", "erc").sheets >= 1
    assert parse_report({"source": "x", "sheets": []}, "erc").sheets == 0
