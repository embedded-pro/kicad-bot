"""Run ``scripts/install-kicad.sh`` against fake ``sudo``, ``apt-get`` and ``kicad-cli``.

The text tests in ``test_install_kicad.py`` check what the script contains;
these check what it does: a bad version is refused before apt runs, an
installed KiCad of the right major version is kept (the kicad/kicad container),
and a dropped connection is retried.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "install-kicad.sh"


def _fakes(tmp_path: Path, kicad: str | None, apt_failures: int = 0) -> tuple[Path, Path]:
    """A bin dir with fake tools that append each call to log; apt-get update fails apt_failures times."""
    bin_dir, log = tmp_path / "bin", tmp_path / "calls.log"
    bin_dir.mkdir()
    (tmp_path / "sources").mkdir()
    tools = {
        "sudo": 'echo "sudo $*" >> "$LOG"; "$@"',
        "add-apt-repository": 'echo "add-apt-repository $*" >> "$LOG"',
        "dpkg": "echo amd64",
        "apt-get": (
            'echo "apt-get $*" >> "$LOG"\n'
            'n=$(cat "$COUNT" 2>/dev/null || echo 0)\n'
            f'if [ "$n" -lt {apt_failures} ]; then echo $((n + 1)) > "$COUNT"; exit 100; fi'
        ),
    }
    if kicad is not None:
        tools["kicad-cli"] = f'echo "{kicad}"'
    for name, body in tools.items():
        f = bin_dir / name
        f.write_text("#!/usr/bin/env bash\n" + body + "\n")
        f.chmod(0o755)
    return bin_dir, log


def _run(tmp_path: Path, bin_dir: Path, log: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "LOG": str(log),
        "COUNT": str(tmp_path / "count"),
        "APT_SOURCES_DIR": str(tmp_path / "sources"),
        "INSTALL_KICAD_RETRY_DELAY": "0",
        "HOME": os.environ.get("HOME", "/tmp"),
    }
    return subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, check=False)


def _calls(log: Path) -> str:
    return log.read_text() if log.exists() else ""


def test_rejects_a_version_that_is_not_a_major_number(tmp_path: Path) -> None:
    bin_dir, log = _fakes(tmp_path, kicad=None)
    for bad in ("9; touch pwned", "10.0", "$(id)", ""):
        r = _run(tmp_path, bin_dir, log, bad)
        assert r.returncode != 0, bad
    assert _calls(log) == ""
    assert not (tmp_path / "pwned").exists()


def test_keeps_an_installed_kicad_of_that_major(tmp_path: Path) -> None:
    bin_dir, log = _fakes(tmp_path, kicad="9.0.6")
    r = _run(tmp_path, bin_dir, log, "9")
    assert r.returncode == 0, r.stderr
    assert "already installed" in r.stdout
    assert _calls(log) == ""


def test_installs_when_the_major_differs(tmp_path: Path) -> None:
    bin_dir, log = _fakes(tmp_path, kicad="9.0.6")
    r = _run(tmp_path, bin_dir, log, "10")
    assert "ppa:kicad/kicad-10.0-releases" in _calls(log)
    assert r.returncode == 1  # the fake kicad-cli still reports 9: the final check refuses it
    assert "asked for KiCad 10" in r.stderr


def test_extra_packages_are_always_installed(tmp_path: Path) -> None:
    bin_dir, log = _fakes(tmp_path, kicad="9.0.6")
    r = _run(tmp_path, bin_dir, log, "9", "kicad", "xvfb")
    assert r.returncode == 0, r.stderr
    assert "install --yes kicad xvfb" in _calls(log)


def test_retries_a_failed_apt_update(tmp_path: Path) -> None:
    bin_dir, log = _fakes(tmp_path, kicad="9.0.6", apt_failures=2)
    r = _run(tmp_path, bin_dir, log, "9", "kicad")
    assert r.returncode == 0, r.stderr
    assert _calls(log).count("sudo apt-get -o Acquire::Retries=3 update") == 3
