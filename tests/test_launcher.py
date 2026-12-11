# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_launchers_are_portable_local_and_executable() -> None:
    start = (ROOT / "start.sh").read_text()
    wrapper = (ROOT / "start.command").read_text()
    ensure = (ROOT / "scripts" / "ensure_engine.sh").read_text()
    main = (ROOT / "app" / "tradingagents_web" / "__main__.py").read_text()

    assert os.access(ROOT / "start.sh", os.X_OK)
    assert os.access(ROOT / "start.command", os.X_OK)
    assert os.access(ROOT / "scripts" / "ensure_engine.sh", os.X_OK)
    assert 'ROOT_DIR=$(CDPATH=\'\' cd -- "$(dirname -- "$0")" && pwd)' in start
    assert 'exec "$ROOT_DIR/start.sh"' in wrapper
    assert '"$PYTHON" -m venv "$ROOT_DIR/.venv"' in start
    assert "sys.version_info[:2] != (3, 11)" in start
    assert "python3.12" not in start and "python3.13" not in start
    assert "127.0.0.1:8765/health" in start
    assert 'trap on_signal INT TERM HUP' in start
    assert 'host=HOST' in main and 'PORT = 8765' in (ROOT / "app" / "tradingagents_web" / "app.py").read_text()
    assert 'HOST = "127.0.0.1"' in (ROOT / "app" / "tradingagents_web" / "app.py").read_text()
    assert "TRADINGAGENTS_WEB_NO_BROWSER" in start
    assert "Node.js 22" in ensure

    combined = f"{start}\n{wrapper}\n{ensure}"
    for forbidden in ("sudo ", "pip install --user", "~/.local/bin/ta-bedrock", "command -v tradingagents"):
        assert forbidden not in combined


def test_release_launcher_rejects_unsupported_hosts_before_setup(tmp_path: Path) -> None:
    for os_name, architecture in (
        ("Darwin", "x86_64"),
        ("Linux", "x86_64"),
        ("Linux", "aarch64"),
    ):
        release = tmp_path / f"release-{os_name}-{architecture}"
        fake_bin = release / "fake-bin"
        fake_bin.mkdir(parents=True)
        shutil.copy2(ROOT / "start.sh", release / "start.sh")
        marker = release / "python-called"
        (fake_bin / "uname").write_text(
            "#!/bin/sh\n"
            f"case \"$1\" in -s) printf '%s\\n' '{os_name}' ;; -m) printf '%s\\n' '{architecture}' ;; esac\n"
        )
        (fake_bin / "python3.11").write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 99\n")
        (fake_bin / "uname").chmod(0o755)
        (fake_bin / "python3.11").chmod(0o755)

        environment = os.environ.copy()
        environment["PATH"] = f"{fake_bin}{os.pathsep}{environment['PATH']}"
        result = subprocess.run(
            [str(release / "start.sh")],
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
            env=environment,
        )

        assert result.returncode != 0
        assert "macOS Apple Silicon 전용" in result.stderr
        assert "darwin-arm64" in result.stderr
        assert not marker.exists()
        assert not (release / ".venv").exists()


def test_missing_release_engine_fails_without_external_search(tmp_path: Path) -> None:
    release = tmp_path / "TradingAgents Web release"
    (release / "scripts").mkdir(parents=True)
    shutil.copy2(ROOT / "scripts" / "ensure_engine.sh", release / "scripts" / "ensure_engine.sh")
    result = subprocess.run(
        [str(release / "scripts" / "ensure_engine.sh")],
        text=True,
        capture_output=True,
        check=False,
        timeout=10,
    )
    assert result.returncode != 0
    assert "분석 엔진이 없습니다" in result.stderr
    assert "GitHub Release" in result.stderr
