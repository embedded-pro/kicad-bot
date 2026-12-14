# kicad-bot

[![CI](https://github.com/embedded-pro/kicad-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/embedded-pro/kicad-bot/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/kicad-bot.svg)](https://pypi.org/project/kicad-bot/)
[![Python versions](https://img.shields.io/pypi/pyversions/kicad-bot.svg)](https://pypi.org/project/kicad-bot/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

**A CI quality gate for KiCad projects** — ERC/DRC verification, BOM availability
checks, visual diffs, and fabrication-output generation. CI-friendly and
framework-agnostic.

kicad-bot runs your KiCad project through automated quality gates on every push
and pull request, and produces a fabrication/documentation package on release.
It catches electrical (ERC) and design-rule (DRC) violations before they reach
`main`, flags BOM parts that have gone end-of-life or out of stock, generates
visual schematic/PCB diffs for reviewers, and emits a reproducible fab package on
tag — so the board that ships is always **verified, sourceable, and
reproducible**.

It wraps battle-tested upstream tooling rather than reinventing it:

| Tool | Used for |
| ---- | -------- |
| [`kicad-cli`](https://docs.kicad.org/) (KiCad 8+) | headless ERC/DRC (JSON reports, `--schematic-parity`; any exit code but 0 or 5 is an error) |
| [KiBot](https://github.com/INTI-CMNB/KiBot) | fabrication/documentation output generation & orchestration |
| [KiCost](https://github.com/INTI-CMNB/KiCost) (via KiBot) | distributor-API pricing, availability, lifecycle status |
| [KiDiff](https://github.com/INTI-CMNB/KiDiff) / KiBot diff | graphical schematic & PCB diffs |

## Capabilities

| Capability | Action flag | CLI entry point | Backed by | Gates |
| ---------- | ----------- | --------------- | --------- | ----- |
| **Verify** | `run-verify` | `kicad-bot-verify` | `kicad-cli sch erc` / `pcb drc` | `fail-on-erc`, `fail-on-drc`, `drc-severity` |
| **BOM check** | `run-bom-check` | `kicad-bot-bom` | KiBot + KiCost | `fail-on-eol`, `fail-on-unavailable` |
| **Diff** | `run-diff` | `kicad-bot-diff` | KiDiff / KiBot diff | _(non-gating, informational)_ |
| **Fabrication** | `run-fab` | `kicad-bot-fab` | KiBot outputs | `fail-on-missing-output` |
| **Quickstart** | `quickstart` | `kicad-bot-quickstart` | auto-detect + run enabled stages | n/a |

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

Enabling more capabilities is just more flags:

```yaml
      - uses: embedded-pro/kicad-bot@v0
        with:
          run-verify: "true"
          run-bom-check: "true"
          run-diff: "true"
          fail-on-drc: "true"
          fail-on-eol: "true"
          distributors: "Mouser,Digi-Key"
        env:
          MOUSER_KEY: ${{ secrets.MOUSER_KEY }}
          DIGIKEY_CLIENT_ID: ${{ secrets.DIGIKEY_CLIENT_ID }}
          DIGIKEY_CLIENT_SECRET: ${{ secrets.DIGIKEY_CLIENT_SECRET }}
```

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
| `report.md` | Full report: ERC/DRC summary, BOM table, diff thumbnails |
| `pr_comment.md` | Compact PR comment (idempotent marker) |
| `kicad_bot_metrics.json` | Machine-readable summary (counts, pass/fail per gate) |
| `erc.json` / `drc.json` | Raw `kicad-cli` JSON reports |
| `bom.xlsx` | KiCost spreadsheet (cost/availability/lifecycle) — with `run-bom-check` |
| `diff.pdf` | Schematic/PCB visual diff — with `run-diff` |
| `fab/` | Gerbers, drill, position, BOM, 3D, schematic PDF — with `run-fab` |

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
- [Capabilities](docs/capabilities.md) — what verify / bom / diff / fab each do
- [Secrets](docs/secrets.md) — distributor API key handling
- [Architecture](docs/architecture.md) — internal module layout & data flow
- [Troubleshooting](docs/troubleshooting.md) — headless, fonts, common errors

## Scope & limitations

- kicad-bot is a **CI guardrail**, not a substitute for design review or sign-off.
- BOM availability is a **snapshot** of distributor data at run time, not a
  guarantee of stock at order time.
- Visual diffs surface geometric/electrical changes but do not perform semantic
  net-level reasoning.
- Git remains unsuitable for merging concurrent board edits; kicad-bot verifies,
  it does not resolve layout conflicts.

## License

[Apache-2.0](LICENSE)
