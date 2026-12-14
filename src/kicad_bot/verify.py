"""``kicad-bot-verify`` -- headless ERC/DRC via ``kicad-cli``.

Runs ``kicad-cli sch erc`` and ``kicad-cli pcb drc`` against the project's
schematic and board, parses the JSON reports, and applies the ``fail-on-erc`` /
``fail-on-drc`` gates at the configured severity. Designed to be the MVP gate:
deterministic, network-free, and exit-code driven for CI.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import cli
from .cli import KicadBotError
from .metrics import CapabilityResult, Gate
from .publish import publish, publish_error

#: Severity ordering used to evaluate the ``--drc-severity`` threshold.
SEVERITY_RANK = {"ignore": 0, "warning": 1, "error": 2}

#: kicad-cli exit codes that mean "the check ran": 0, or 5 (violations found) with ``--exit-code-violations``.
_KICAD_CLI_OK = {0, 5}

#: Which severities a threshold *gates on*.
_THRESHOLD_SETS = {
    "error": {"error"},
    "warning": {"error", "warning"},
    "all": {"error", "warning", "ignore"},
}


@dataclass(frozen=True)
class Violation:
    """A single ERC/DRC violation, normalised across kicad-cli report shapes."""

    severity: str
    type: str
    description: str
    excluded: bool = False


@dataclass
class CheckReport:
    """Parsed result of one ERC or DRC report."""

    kind: str  # "erc" | "drc"
    source: str
    violations: list[Violation]
    sheets: int = 0  # ERC: sheets kicad-cli reported; 0 means ERC checked nothing

    def counts_by_severity(self) -> dict[str, int]:
        counts = {"error": 0, "warning": 0, "ignore": 0}
        for v in self.violations:
            if v.excluded:
                continue
            counts[v.severity] = counts.get(v.severity, 0) + 1
        return counts

    def gated_count(self, severity: str, exclude_types: frozenset[str] = frozenset()) -> int:
        """Number of violations at or above ``severity`` that KiCad did not exclude and whose type is not in
        ``exclude_types`` (the config's ``verify.exclusions``)."""
        selected = _THRESHOLD_SETS.get(severity, _THRESHOLD_SETS["error"])
        return sum(
            1 for v in self.violations if not v.excluded and v.severity in selected and v.type not in exclude_types
        )


def _coerce_violation(raw: dict[str, Any], default_severity: str = "error") -> Violation:
    severity = str(raw.get("severity", default_severity)).lower()
    if severity not in SEVERITY_RANK:
        severity = default_severity
    return Violation(
        severity=severity,
        type=str(raw.get("type", "")),
        description=str(raw.get("description") or raw.get("message") or ""),
        excluded=bool(raw.get("excluded", False)),
    )


def parse_report(data: dict[str, Any], kind: str) -> CheckReport:
    """Parse a kicad-cli ERC/DRC JSON document into a :class:`CheckReport`.

    Handles the several shapes kicad-cli emits: a top-level ``violations`` list,
    per-sheet ``sheets[].violations`` (ERC), and the DRC-only
    ``unconnected_items`` / ``schematic_parity`` lists (counted as errors).
    """
    violations: list[Violation] = []

    for raw in data.get("violations", []) or []:
        if isinstance(raw, dict):
            violations.append(_coerce_violation(raw))

    sheets = [s for s in data.get("sheets", []) or [] if isinstance(s, dict)]
    for sheet in sheets:
        for raw in sheet.get("violations", []) or []:
            if isinstance(raw, dict):
                violations.append(_coerce_violation(raw))

    for raw in data.get("unconnected_items", []) or []:
        if isinstance(raw, dict):
            violations.append(_coerce_violation({**raw, "type": raw.get("type", "unconnected")}))

    for raw in data.get("schematic_parity", []) or []:
        if isinstance(raw, dict):
            violations.append(_coerce_violation({**raw, "type": raw.get("type", "schematic_parity")}))

    return CheckReport(kind=kind, source=str(data.get("source", "")), violations=violations, sheets=len(sheets))


def parse_report_file(path: str | Path, kind: str) -> CheckReport:
    """Load and parse a kicad-cli JSON report from disk."""
    p = Path(path)
    try:
        with p.open(encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise KicadBotError(f"Unreadable {kind} report {p}: {exc}") from exc
    if not isinstance(data, dict):
        raise KicadBotError(f"Unexpected {kind} report shape in {p}")
    return parse_report(data, kind)


def _run_check(kind: str, args: list[str], out_path: Path, cwd: Path) -> CheckReport:
    """Run one kicad-cli check into ``out_path`` and parse it. The last run's report is removed first, and a
    non-zero exit is an error: a stale or partial report must never be read as this run's result."""
    out_path.unlink(missing_ok=True)
    result = cli.run_command(args, cwd=cwd)
    label = kind.upper()
    if result.returncode not in _KICAD_CLI_OK:
        raise KicadBotError(f"kicad-cli {label} exited {result.returncode}.\n{result.stderr.strip()}")
    if not out_path.is_file():
        raise KicadBotError(f"kicad-cli did not produce a {label} report.\n{result.stderr.strip()}")
    report = parse_report_file(out_path, kind)
    if kind == "erc" and report.sheets == 0:
        raise KicadBotError(f"kicad-cli ERC report lists no sheets: ERC checked nothing ({out_path}).")
    cli.LOG.info("%s: %s", label, report.counts_by_severity())
    return report


def _run_erc(project: cli.Project, out_path: Path, severity: str) -> CheckReport | None:
    if project.schematic is None:
        return None
    args = [
        cli.kicad_cli_name(),
        "sch",
        "erc",
        str(project.schematic),
        "--output",
        str(out_path),
        "--format",
        "json",
        "--severity-all",
    ]
    return _run_check("erc", args, out_path, project.directory)


def _run_drc(project: cli.Project, out_path: Path, severity: str, schematic_parity: bool) -> CheckReport | None:
    if project.board is None:
        return None
    args = [
        cli.kicad_cli_name(),
        "pcb",
        "drc",
        str(project.board),
        "--output",
        str(out_path),
        "--format",
        "json",
        "--severity-all",
    ]
    if schematic_parity and project.schematic is not None:
        args.append("--schematic-parity")
    return _run_check("drc", args, out_path, project.directory)


def build_result(
    erc: CheckReport | None,
    drc: CheckReport | None,
    *,
    fail_on_erc: bool,
    fail_on_drc: bool,
    severity: str,
    exclusions: frozenset[str] = frozenset(),
) -> CapabilityResult:
    """Evaluate gates and assemble the verify capability result."""
    gates: list[Gate] = []
    summary: dict[str, Any] = {}

    erc_count = erc.gated_count(severity, exclusions) if erc else 0
    drc_count = drc.gated_count(severity, exclusions) if drc else 0
    if exclusions:
        summary["excluded_types"] = sorted(exclusions)

    summary["erc_violations"] = erc_count if erc else "n/a (no schematic)"
    summary["drc_violations"] = drc_count if drc else "n/a (no board)"
    summary["severity_threshold"] = severity

    # A gate that is on but has nothing to check fails: a check that did not run is not a pass.
    # A board-only or schematic-only project turns the other gate off (--no-fail-on-erc / --no-fail-on-drc).
    gates.append(
        Gate(
            name="fail-on-erc",
            enabled=fail_on_erc,
            passed=not fail_on_erc or (erc is not None and erc_count == 0),
            count=erc_count,
            detail=f"{erc_count} ERC violation(s) ≥ {severity}"
            if erc
            else "no schematic found: ERC and schematic parity did not run",
        )
    )
    gates.append(
        Gate(
            name="fail-on-drc",
            enabled=fail_on_drc,
            passed=not fail_on_drc or (drc is not None and drc_count == 0),
            count=drc_count,
            detail=f"{drc_count} DRC violation(s) ≥ {severity}" if drc else "no board found: DRC did not run",
        )
    )
    return CapabilityResult(name="verify", summary=summary, gates=gates)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kicad-bot-verify",
        description="Run headless ERC/DRC and apply CI gates.",
    )
    cli.add_common_args(parser)
    cli.add_bool_flag(parser, "fail-on-erc", default=True, help="Fail on ERC violations.")
    cli.add_bool_flag(parser, "fail-on-drc", default=True, help="Fail on DRC violations.")
    parser.add_argument(
        "--drc-severity",
        choices=["error", "warning", "all"],
        default=None,
        help="Minimum severity that gates ERC and DRC (default: verify.drc_severity in the config, else error).",
    )
    return parser


def run(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cli.configure_logging(args.verbose)

    config = cli.load_config(args.config_path, args.project_dir)
    verify_cfg = config.get("verify", {}) if isinstance(config.get("verify"), dict) else {}
    severity = args.drc_severity or verify_cfg.get("drc_severity", "error")
    if severity not in _THRESHOLD_SETS:  # never weaken the gate silently on a typo
        raise KicadBotError(
            f"verify.drc_severity must be one of {', '.join(_THRESHOLD_SETS)}; got {severity!r} in the config."
        )
    schematic_parity = bool(verify_cfg.get("schematic_parity", True))
    raw_exclusions = verify_cfg.get("exclusions", [])
    if not isinstance(raw_exclusions, list) or not all(isinstance(x, str) for x in raw_exclusions):
        raise KicadBotError("verify.exclusions in the config must be a list of violation type strings.")
    exclusions = frozenset(raw_exclusions)

    project = cli.discover_project(args.project_dir, args.schematic, args.board)
    if project.schematic is None and project.board is None:
        raise KicadBotError(
            f"No .kicad_sch or .kicad_pcb found in {project.directory}. "
            "Pass --schematic/--board or check --project-dir."
        )

    out_dir = cli.ensure_output_dir(args.output_dir)
    erc = _run_erc(project, out_dir / "erc.json", severity)
    drc = _run_drc(project, out_dir / "drc.json", severity, schematic_parity)

    result = build_result(
        erc,
        drc,
        fail_on_erc=args.fail_on_erc,
        fail_on_drc=args.fail_on_drc,
        severity=severity,
        exclusions=exclusions,
    )

    passed = publish(
        out_dir,
        result,
        project={"name": project.name, "directory": str(project.directory)},
        pr_comment=args.pr_comment,
        outputs={
            "erc-violations": result.summary["erc_violations"],
            "drc-violations": result.summary["drc_violations"],
        },
    )

    cli.LOG.info("verify: %s", "PASS" if passed else "FAIL")
    return 0 if passed else 1


def main(argv: list[str] | None = None) -> int:
    """Console-script entry point: run the capability, mapping errors to codes."""
    try:
        return run(argv)
    except Exception as exc:  # any failure is recorded: a crash must not leave an earlier pass standing
        if not isinstance(exc, KicadBotError):
            cli.LOG.exception("verify crashed")
        print(f"error: {exc}", file=sys.stderr)
        publish_error("verify", str(exc) or type(exc).__name__, sys.argv[1:] if argv is None else argv)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
