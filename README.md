# kicad-bot

[![CI](https://github.com/embedded-pro/kicad-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/embedded-pro/kicad-bot/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/kicad-bot.svg)](https://pypi.org/project/kicad-bot/)
[![Python versions](https://img.shields.io/pypi/pyversions/kicad-bot.svg)](https://pypi.org/project/kicad-bot/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

**A CI quality gate for KiCad projects** — ERC/DRC verification today; BOM
availability checks, visual diffs, and fabrication output are planned.
CI-friendly and framework-agnostic.

kicad-bot runs your KiCad project through ERC and DRC on every push and pull
request, and catches electrical (ERC) and design-rule (DRC) violations before
they reach `main`.

> **Status:** only **Verify** (ERC/DRC) is implemented. The BOM check, diff and
> fabrication stages are placeholders: enabling `run-bom-check`, `run-diff` or
> `run-fab` makes the run **fail** with "not available in this build yet", so a
> run never reads "passed" for a check that did not happen.

It wraps battle-tested upstream tooling rather than reinventing it:

| Tool | Used for |
| ---- | -------- |
| [`kicad-cli`](https://docs.kicad.org/) (KiCad 8+) | headless ERC/DRC (JSON reports, `--schematic-parity`; any exit code but 0 or 5 is an error) |
| [KiBot](https://github.com/INTI-CMNB/KiBot) | fabrication/documentation output generation & orchestration _(planned)_ |
| [KiCost](https://github.com/INTI-CMNB/KiCost) (via KiBot) | distributor-API pricing, availability, lifecycle status _(planned)_ |
| [KiDiff](https://github.com/INTI-CMNB/KiDiff) / KiBot diff | graphical schematic & PCB diffs _(planned)_ |

## Capabilities

| Capability | Status | Action flag | CLI entry point | Backed by | Gates |
| ---------- | ------ | ----------- | --------------- | --------- | ----- |
| **Verify** | available | `run-verify` | `kicad-bot-verify` | `kicad-cli sch erc` / `pcb drc` | `fail-on-erc`, `fail-on-drc`, `drc-severity` |
| **BOM check** | planned, not in this release | `run-bom-check` | `kicad-bot-bom` | KiBot + KiCost | `fail-on-eol`, `fail-on-unavailable` |
| **Diff** | planned, not in this release | `run-diff` | `kicad-bot-diff` | KiDiff / KiBot diff | _(non-gating, informational)_ |
| **Fabrication** | planned, not in this release | `run-fab` | `kicad-bot-fab` | KiBot outputs | `fail-on-missing-output` |
| **Quickstart** | available | `quickstart` | `kicad-bot-quickstart` | auto-detect + run enabled stages | n/a |

A planned stage fails the run when enabled (exit code 2). Its inputs and gates
are reserved now so the interface does not change when it ships.

## Quick start

```yaml
name: kicad-bot
on:
  push:
    paths:
      - "**.kicad_sch"
      - "**.kicad_pcb"
      - "**.kicad_pro"      # ERC/DRC severities, net classes, exclusions
      - "**.kicad_dru"      # custom design rules
      - "**.kicad_sym"      # project symbol libraries
      - "**.kicad_mod"      # project footprints
      - "**/sym-lib-table"
      - "**/fp-lib-table"
      - "**/kicad-bot.json"
  pull_request:
    paths:
      - "**.kicad_sch"
      - "**.kicad_pcb"
      - "**.kicad_pro"
      - "**.kicad_dru"
      - "**.kicad_sym"
      - "**.kicad_mod"
      - "**/sym-lib-table"
      - "**/fp-lib-table"
      - "**/kicad-bot.json"

permissions:
  contents: read
  pull-requests: write      # the PR comment; drop it with pr-comment: "false"

jobs:
  kicad-bot:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: embedded-pro/kicad-bot@v0
        with:
          run-verify: "true"
          fail-on-drc: "true"
```

Do not enable `run-bom-check`, `run-diff` or `run-fab` yet: they are planned
and fail the run (see [Capabilities](#capabilities)).

> **Path filters** keep kicad-bot from running on unrelated commits. List every
> file that changes a result, not only `.kicad_sch` and `.kicad_pcb`: a severity
> or exclusion in `.kicad_pro`, or a rule in `.kicad_dru`, changes ERC/DRC too.
> Without `pull-requests: write`, the PR comment fails and the run only warns.

**Faster install: KiCad's container.** By default the action installs KiCad
from the KiCad PPA on every run, retrying network errors. In KiCad's official
image the install step finds `kicad-cli` of the requested version and installs
nothing:

```yaml
jobs:
  kicad-bot:
    runs-on: ubuntu-latest
    container:
      image: kicad/kicad:9.0      # same major as kicad-version
      options: --user root
    steps:
      - uses: actions/checkout@v4
      - uses: embedded-pro/kicad-bot@v0
        with:
          kicad-version: "9"
```

## Outputs

Each run writes to `output-dir` (default `kicad-bot-output/`) and uploads it as a
build artifact:

| File | Purpose |
| ---- | ------- |
| `report.md` | Full report: ERC/DRC summary |
| `pr_comment.md` | Compact PR comment (idempotent marker) |
| `kicad_bot_metrics.json` | Machine-readable summary (counts, pass/fail per gate) |
| `erc.json` / `drc.json` | Raw `kicad-cli` JSON reports |
| `bom.xlsx` | _Planned_ — KiCost spreadsheet (cost/availability/lifecycle), with `run-bom-check` |
| `diff.pdf` | _Planned_ — schematic/PCB visual diff, with `run-diff` |
| `fab/` | _Planned_ — Gerbers, drill, position, BOM, 3D, schematic PDF, with `run-fab` |

## Development & required checks

This repo's own CI (`.github/workflows/ci.yml`) runs three jobs you can mark as
**required status checks** on `main`:

| Job | What it guards |
| --- | -------------- |
| `lint` | `ruff` lint + format and `mypy --strict` |
| `unit` | hermetic unit tests on Python 3.11–3.13 |
| `integration` | full `kicad-bot-verify` pipeline against the `examples/` projects using a real `kicad-cli` |

The integration job installs KiCad and runs `tests/integration/`, which verifies
the clean [`examples/minimal`](examples/minimal/) project passes and the
deliberately-broken [`examples/drc-violation`](examples/drc-violation/) project
trips the DRC gate, and that [`examples/erc-violation`](examples/erc-violation/)
(unconnected pins in a sub-sheet) trips the ERC gate. The `self-test` workflow
also runs the action itself on `erc-violation` and asserts the step fails with
`passed=false`. Locally these tests skip automatically when `kicad-cli` is
not installed, so `pytest tests/unit` stays fast and dependency-free.

All workflow actions are pinned to commit SHAs and kept current by Dependabot
(`.github/dependabot.yml`).

## Documentation

- [Usage](docs/usage.md) — every CLI flag and action input/output
- [Config schema](docs/config-schema.md) — the `kicad-bot.json` reference
- [Capabilities](docs/capabilities.md) — what verify does, and what bom / diff / fab will do
- [Secrets](docs/secrets.md) — distributor API key handling
- [Architecture](docs/architecture.md) — internal module layout & data flow
- [Troubleshooting](docs/troubleshooting.md) — headless, fonts, common errors

## Scope & limitations

- kicad-bot is a **CI guardrail**, not a substitute for design review or sign-off.
- BOM check, diff and fab are **planned**, not implemented (see the status note
  above).
- When the BOM check ships, availability will be a **snapshot** of distributor
  data at run time, not a guarantee of stock at order time.
- Git remains unsuitable for merging concurrent board edits; kicad-bot verifies,
  it does not resolve layout conflicts.

## License

[Apache-2.0](LICENSE)
