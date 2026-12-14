"""Record a capability's result and publish it: metrics, reports, outputs, PR comment.

Every capability ends here, including one that errored or is not implemented, so
the metrics, the ``passed`` output and the PR comment always describe the whole
job. A stage that crashed must never leave an earlier stage's "all passed"
comment standing.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from . import cli
from .metrics import CapabilityResult, Gate, load_metrics, update_metrics_file
from .report import write_reports


def errored(name: str, message: str) -> CapabilityResult:
    """A capability that did not run to the end: one enabled, failed ``error`` gate."""
    first = message.strip().splitlines()[0] if message.strip() else "unknown error"
    return CapabilityResult(
        name=name,
        summary={"error": first},
        gates=[Gate(name="error", enabled=True, passed=False, count=1, detail=f"did not complete: {first}")],
    )


def publish(
    output_dir: str | Path,
    result: CapabilityResult,
    *,
    project: dict[str, Any] | None = None,
    pr_comment: bool = True,
    outputs: dict[str, object] | None = None,
) -> bool:
    """Merge ``result`` into the metrics file, rewrite the reports, set the outputs and upsert the PR comment.

    The ``passed`` output is the whole job's verdict (every capability recorded so far), not only this one's.
    Returns this capability's own verdict.
    """
    out_dir = cli.ensure_output_dir(output_dir)
    metrics_path = update_metrics_file(out_dir, result, project=project)
    metrics = load_metrics(metrics_path)
    report_path, comment_path = write_reports(metrics, str(out_dir))

    for name, value in (outputs or {}).items():
        cli.set_output(name, value)
    cli.set_output("report-path", report_path)
    cli.set_output("metrics-path", str(metrics_path))
    cli.set_output("passed", "true" if metrics.get("passed") else "false")
    cli.append_step_summary(Path(report_path).read_text(encoding="utf-8"))

    if pr_comment:
        try:
            from .pr_comment import upsert_pr_comment

            upsert_pr_comment(Path(comment_path).read_text(encoding="utf-8"))
        except Exception as exc:  # never fail the build on comment errors, but make them visible
            cli.LOG.warning("PR comment failed (non-fatal): %s", exc)
            print(f"::warning::kicad-bot could not update the PR comment: {exc}")
    return result.passed


def publish_error(name: str, message: str, argv: list[str] | None) -> None:
    """Publish ``name`` as errored, reading the shared options (output dir, PR comment) from ``argv``.

    Best effort: a failure here is logged, so the original error and exit code still reach the caller.
    """
    parser = argparse.ArgumentParser(add_help=False)
    cli.add_common_args(parser)
    args, _ = parser.parse_known_args(argv)
    cli.set_output("passed", "false")  # first: if publishing fails, an earlier stage's "true" must not stand
    try:
        publish(args.output_dir, errored(name, message), pr_comment=args.pr_comment)
    except Exception as exc:  # the original error matters more
        cli.LOG.warning("Could not record the %s error in the metrics: %s", name, exc)
