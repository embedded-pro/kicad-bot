"""Unit tests for verify's run path with a fake kicad-cli: a check that did not run must never pass."""

from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import pytest

from kicad_bot import bom, verify
from kicad_bot.metrics import METRICS_FILENAME, load_metrics

ERC_OK = {"source": "p.kicad_sch", "sheets": [{"path": "/", "violations": []}]}
DRC_OK = {"source": "p.kicad_pcb", "violations": [], "unconnected_items": [], "schematic_parity": []}


def _fake_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, code: int = 0, erc: dict | None = None, write: bool = True
) -> None:
    """A kicad-cli stand-in: writes the given reports to --output and exits ``code``."""
    script = tmp_path / "fake-kicad-cli"
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "argv = sys.argv[1:]\n"
        "out = argv[argv.index('--output') + 1]\n"
        f"data = {json.dumps(erc if erc is not None else ERC_OK)!r} if argv[0] == 'sch' else {json.dumps(DRC_OK)!r}\n"
        f"if {write}: open(out, 'w').write(data)\n"
        f"sys.exit({code})\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("KICAD_CLI", str(script))


def _project(tmp_path: Path, *, sch: bool = True, pcb: bool = True) -> Path:
    proj = tmp_path / "p"
    proj.mkdir()
    (proj / "p.kicad_pro").write_text("{}")
    if sch:
        (proj / "p.kicad_sch").write_text("(kicad_sch)")
    if pcb:
        (proj / "p.kicad_pcb").write_text("(kicad_pcb)")
    return proj


def _verify(proj: Path, out: Path, *extra: str) -> int:
    return verify.main(["--project-dir", str(proj), "--output-dir", str(out), "--no-pr-comment", *extra])


def _metrics(out: Path) -> dict:
    return load_metrics(out / METRICS_FILENAME)


@pytest.mark.skipif(sys.platform == "win32", reason="fake kicad-cli is a shebang script")
class TestVerifyRun:
    def test_clean_project_passes(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _fake_cli(tmp_path, monkeypatch)
        out = tmp_path / "out"
        assert _verify(_project(tmp_path), out) == 0
        assert _metrics(out)["passed"] is True

    def test_failed_kicad_cli_is_an_error_not_the_old_report(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        out = tmp_path / "out"
        out.mkdir()
        (out / "erc.json").write_text(json.dumps(ERC_OK))  # a clean report left by an earlier run
        _fake_cli(tmp_path, monkeypatch, code=1, write=False)
        assert _verify(_project(tmp_path), out) == 2
        assert not (out / "erc.json").exists()
        metrics = _metrics(out)
        assert metrics["passed"] is False
        assert "exited 1" in metrics["capabilities"]["verify"]["summary"]["error"]

    def test_erc_on_no_sheets_is_an_error(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _fake_cli(tmp_path, monkeypatch, erc={"source": "p.kicad_sch", "sheets": []})
        out = tmp_path / "out"
        assert _verify(_project(tmp_path), out) == 2
        assert _metrics(out)["passed"] is False

    def test_missing_schematic_fails_the_erc_gate(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _fake_cli(tmp_path, monkeypatch)
        proj = _project(tmp_path, sch=False)
        assert _verify(proj, tmp_path / "out") == 1
        assert _verify(proj, tmp_path / "out2", "--no-fail-on-erc") == 0

    def test_config_severity_applies_without_the_flag(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        warn = {
            "source": "p.kicad_sch",
            "sheets": [
                {"path": "/", "violations": [{"severity": "warning", "type": "pin_not_connected", "description": "x"}]}
            ],
        }
        _fake_cli(tmp_path, monkeypatch, erc=warn)
        proj = _project(tmp_path)
        assert _verify(proj, tmp_path / "out") == 0  # default threshold: error
        (proj / "kicad-bot.json").write_text(json.dumps({"verify": {"drc_severity": "warning"}}))
        assert _verify(proj, tmp_path / "out2") == 1  # the config's threshold now applies
        assert _verify(proj, tmp_path / "out3", "--drc-severity", "error") == 0  # the flag still wins

    def test_config_exclusions_do_not_gate(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        err = {
            "source": "p.kicad_sch",
            "sheets": [{"path": "/", "violations": [{"severity": "error", "type": "lib_symbol_mismatch"}]}],
        }
        _fake_cli(tmp_path, monkeypatch, erc=err)
        proj = _project(tmp_path)
        assert _verify(proj, tmp_path / "out") == 1
        (proj / "kicad-bot.json").write_text(json.dumps({"verify": {"exclusions": ["lib_symbol_mismatch"]}}))
        assert _verify(proj, tmp_path / "out2") == 0
        summary = _metrics(tmp_path / "out2")["capabilities"]["verify"]["summary"]
        assert summary["excluded_types"] == ["lib_symbol_mismatch"]

    def test_invalid_config_severity_is_an_error(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _fake_cli(tmp_path, monkeypatch)
        proj = _project(tmp_path)
        (proj / "kicad-bot.json").write_text(json.dumps({"verify": {"drc_severity": "warn"}}))
        assert _verify(proj, tmp_path / "out") == 2
        assert "drc_severity" in _metrics(tmp_path / "out")["capabilities"]["verify"]["summary"]["error"]

    def test_truncated_report_is_recorded_as_failed(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        script = tmp_path / "fake-kicad-cli"
        script.write_text(
            f"#!{sys.executable}\nimport sys\nargv = sys.argv[1:]\n"
            "open(argv[argv.index('--output') + 1], 'w').write('{\"sheets\": [')\n"
        )
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        monkeypatch.setenv("KICAD_CLI", str(script))
        out = tmp_path / "out"
        assert _verify(_project(tmp_path), out) == 2
        assert "Unreadable erc report" in _metrics(out)["capabilities"]["verify"]["summary"]["error"]


def test_stub_stage_is_recorded_as_failed(tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert bom.main(["--output-dir", str(out), "--no-pr-comment", "--distributors", "Mouser"]) == 2
    metrics = _metrics(out)
    assert metrics["passed"] is False
    assert metrics["capabilities"]["bom"]["gates"]["error"]["passed"] is False


def test_error_sets_passed_false_even_if_publishing_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from kicad_bot import publish

    gh_out = tmp_path / "gh_output"
    gh_out.write_text("passed=true\n")  # left by an earlier stage
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh_out))

    def broken(*args: object, **kwargs: object) -> bool:
        raise OSError("disk full")

    monkeypatch.setattr(publish, "publish", broken)
    publish.publish_error("bom", "boom", ["--output-dir", str(tmp_path / "out"), "--no-pr-comment"])
    assert gh_out.read_text().splitlines()[-1] == "passed=false"
