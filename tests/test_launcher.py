# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def port_is_open() -> bool:
    with socket.socket() as connection:
        connection.settimeout(0.2)
        return connection.connect_ex(("127.0.0.1", 8765)) == 0


def test_launchers_are_portable_local_and_executable() -> None:
    background = (ROOT / "start").read_text()
    start = (ROOT / "start.sh").read_text()
    wrapper = (ROOT / "start.command").read_text()
    launcher = (ROOT / "scripts" / "launcher.py").read_text()
    ensure = (ROOT / "scripts" / "ensure_engine.sh").read_text()
    main = (ROOT / "app" / "tradingagents_web" / "__main__.py").read_text()

    assert os.access(ROOT / "start", os.X_OK)
    assert os.access(ROOT / "start.sh", os.X_OK)
    assert os.access(ROOT / "start.command", os.X_OK)
    assert os.access(ROOT / "scripts" / "ensure_engine.sh", os.X_OK)
    assert 'ROOT_DIR=$(CDPATH=\'\' cd -- "$(dirname -- "$0")" && pwd)' in start
    assert 'exec "$ROOT_DIR/start"' in wrapper
    assert '"$PYTHON" -m venv "$ROOT_DIR/.venv"' in start
    assert "sys.version_info[:2] != (3, 11)" in start
    assert "sys.version_info[:2] != (3, 11)" in background
    assert "python3.12" not in start and "python3.13" not in start
    assert "127.0.0.1:8765/health" in start
    assert 'trap on_signal INT TERM HUP' in start
    assert "start_new_session=True" in launcher
    assert "TradingAgents-KR Web" in launcher
    assert '"Library" / "Application Support" / "TradingAgents Web"' in launcher
    assert 'runtime / "tradingagents-web.log"' in launcher
    assert "os.killpg" in launcher
    assert 'host=HOST' in main and 'PORT = 8765' in (ROOT / "app" / "tradingagents_web" / "app.py").read_text()
    assert 'HOST = "127.0.0.1"' in (ROOT / "app" / "tradingagents_web" / "app.py").read_text()
    assert "TRADINGAGENTS_WEB_NO_BROWSER" in start
    assert "Node.js 22" in ensure

    combined = f"{background}\n{start}\n{wrapper}\n{launcher}\n{ensure}"
    for forbidden in ("sudo ", "pip install --user", "~/.local/bin/ta-bedrock", "command -v tradingagents"):
        assert forbidden not in combined


def test_background_start_duplicate_stop_and_stale_state(tmp_path: Path) -> None:
    assert not port_is_open(), "port 8765 must be free before the launcher test"
    release = tmp_path / "release"
    scripts = release / "scripts"
    fake_bin = release / "fake-bin"
    scripts.mkdir(parents=True)
    fake_bin.mkdir()
    shutil.copy2(ROOT / "start", release / "start")
    shutil.copy2(ROOT / "scripts" / "launcher.py", scripts / "launcher.py")
    (fake_bin / "python3.11").symlink_to(sys.executable)
    fake_server = release / "fake_server.py"
    fake_server.write_text(
        "from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer\n"
        "class Handler(BaseHTTPRequestHandler):\n"
        "    def do_GET(self):\n"
        "        self.send_response(200 if self.path == '/health' else 404)\n"
        "        self.end_headers()\n"
        "    def log_message(self, format, *args):\n"
        "        pass\n"
        "ThreadingHTTPServer(('127.0.0.1', 8765), Handler).serve_forever()\n",
        encoding="utf-8",
    )
    start_script = release / "start.sh"
    start_script.write_text(
        "#!/bin/sh\n"
        "set -eu\n"
        "ROOT_DIR=$(CDPATH='' cd -- \"$(dirname -- \"$0\")\" && pwd)\n"
        "SERVER_PID=''\n"
        "cleanup() {\n"
        "  if [ -n \"$SERVER_PID\" ] && kill -0 \"$SERVER_PID\" 2>/dev/null; then\n"
        "    kill \"$SERVER_PID\" 2>/dev/null || true\n"
        "    wait \"$SERVER_PID\" 2>/dev/null || true\n"
        "  fi\n"
        "}\n"
        "trap 'cleanup; exit 130' INT TERM HUP\n"
        "trap cleanup EXIT\n"
        "\"$FAKE_SERVER_PYTHON\" \"$ROOT_DIR/fake_server.py\" &\n"
        "SERVER_PID=$!\n"
        "wait \"$SERVER_PID\"\n",
        encoding="utf-8",
    )
    for executable in (release / "start", start_script):
        executable.chmod(0o755)

    state_home = tmp_path / "state"
    environment = os.environ.copy()
    environment.update(
        PATH=f"{fake_bin}{os.pathsep}{environment['PATH']}",
        FAKE_SERVER_PYTHON=sys.executable,
        TRADINGAGENTS_WEB_HOME=str(state_home),
    )
    try:
        started = subprocess.run(
            [str(release / "start")],
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
            env=environment,
        )
        assert started.returncode == 0, started.stderr
        assert "백그라운드로 실행 중" in started.stdout
        assert port_is_open()
        process_state = state_home / "launcher" / "process.json"
        log = state_home / "launcher" / "tradingagents-web.log"
        state = json.loads(process_state.read_text(encoding="utf-8"))
        assert state["root"] == str(release)
        assert isinstance(state["pid"], int)
        assert len(state["token"]) == 32
        assert process_state.stat().st_mode & 0o077 == 0
        assert log.stat().st_mode & 0o077 == 0

        duplicate = subprocess.run(
            [str(release / "start")],
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
            env=environment,
        )
        assert duplicate.returncode != 0
        assert "already running" in duplicate.stderr

        stopped = subprocess.run(
            [str(release / "start"), "stop"],
            text=True,
            capture_output=True,
            check=False,
            timeout=30,
            env=environment,
        )
        assert stopped.returncode == 0, stopped.stderr
        deadline = time.monotonic() + 3
        while port_is_open() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not port_is_open()
        assert not process_state.exists()

        process_state.write_text(
            json.dumps({"pid": 999_999, "token": "a" * 32, "root": str(release)}),
            encoding="utf-8",
        )
        process_state.chmod(0o600)
        status = subprocess.run(
            [str(release / "start"), "status"],
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
            env=environment,
        )
        assert status.returncode == 0, status.stderr
        assert "오래된 실행 상태를 정리" in status.stdout
        assert not process_state.exists()
    finally:
        subprocess.run(
            [str(release / "start"), "stop"],
            text=True,
            capture_output=True,
            check=False,
            timeout=30,
            env=environment,
        )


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
