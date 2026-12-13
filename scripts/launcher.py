#!/usr/bin/env python3
# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
"""Manage the detached, loopback-only TradingAgents-KR Web launcher."""

from __future__ import annotations

import argparse
import fcntl
import importlib.util
import json
import os
import secrets
import signal
import socket
import stat
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_environment_spec = importlib.util.spec_from_file_location(
    "tradingagents_runtime_environment",
    ROOT / "app" / "tradingagents_web" / "runtime_environment.py",
)
if _environment_spec is None or _environment_spec.loader is None:
    raise RuntimeError("runtime environment policy is unavailable")
_environment_module = importlib.util.module_from_spec(_environment_spec)
_environment_spec.loader.exec_module(_environment_module)
RuntimeEnvironmentError = _environment_module.RuntimeEnvironmentError
child_environment = _environment_module.child_environment

START_SCRIPT = ROOT / "start.sh"
HEALTH_URL = "http://127.0.0.1:8765/health"
HOST = "127.0.0.1"
PORT = 8765


class LauncherError(RuntimeError):
    """A safe launcher operation could not be completed."""


def state_home() -> Path:
    configured = os.environ.get("TRADINGAGENTS_WEB_HOME")
    if configured:
        return Path(configured).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "TradingAgents Web"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "tradingagents-web"


def ensure_private_directory(path: Path) -> None:
    try:
        details = path.lstat()
    except FileNotFoundError:
        path.mkdir(parents=True, mode=0o700)
        details = path.lstat()
    if not stat.S_ISDIR(details.st_mode) or path.is_symlink():
        raise LauncherError(f"private launcher path is not a directory: {path}")
    if hasattr(os, "getuid") and details.st_uid != os.getuid():
        raise LauncherError(f"private launcher path has another owner: {path}")
    if os.name != "nt" and stat.S_IMODE(details.st_mode) != 0o700:
        path.chmod(0o700)


def private_open(path: Path, flags: int, mode: int = 0o600) -> int:
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags, mode)
    except OSError as error:
        raise LauncherError(f"private launcher file cannot be opened safely: {path}") from error
    details = os.fstat(descriptor)
    if not stat.S_ISREG(details.st_mode):
        os.close(descriptor)
        raise LauncherError(f"private launcher path is not a regular file: {path}")
    if hasattr(os, "getuid") and details.st_uid != os.getuid():
        os.close(descriptor)
        raise LauncherError(f"private launcher file has another owner: {path}")
    if os.name != "nt" and details.st_mode & 0o077:
        os.fchmod(descriptor, 0o600)
    return descriptor


@contextmanager
def operation_lock(runtime: Path) -> Iterator[None]:
    ensure_private_directory(runtime)
    descriptor = private_open(runtime / "operation.lock", os.O_RDWR | os.O_CREAT)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise LauncherError("another launcher operation is already in progress") from error
        yield
    finally:
        os.close(descriptor)


def read_state(path: Path) -> dict[str, object] | None:
    try:
        descriptor = private_open(path, os.O_RDONLY)
    except LauncherError:
        if not path.exists() and not path.is_symlink():
            return None
        raise
    with os.fdopen(descriptor, encoding="utf-8") as source:
        try:
            value = json.load(source)
        except (json.JSONDecodeError, UnicodeError) as error:
            raise LauncherError("launcher process state is invalid") from error
    if not isinstance(value, dict):
        raise LauncherError("launcher process state is invalid")
    pid = value.get("pid")
    token = value.get("token")
    root = value.get("root")
    if (
        not isinstance(pid, int)
        or pid <= 1
        or not isinstance(token, str)
        or len(token) != 32
        or any(character not in "0123456789abcdef" for character in token)
        or not isinstance(root, str)
        or not Path(root).is_absolute()
    ):
        raise LauncherError("launcher process state is invalid")
    return value


def write_state(path: Path, value: dict[str, object]) -> None:
    temporary = path.parent / f".{secrets.token_hex(8)}.tmp"
    descriptor = private_open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    try:
        payload = (json.dumps(value, ensure_ascii=False) + "\n").encode()
        os.write(descriptor, payload)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    try:
        os.replace(temporary, path)
        path.chmod(0o600)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def process_command(pid: int) -> str | None:
    result = subprocess.run(
        ["/bin/ps", "-p", str(pid), "-o", "command="],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def is_owned_process(state: dict[str, object]) -> bool:
    pid = int(state["pid"])
    token = str(state["token"])
    start_script = Path(str(state["root"])) / "start.sh"
    command = process_command(pid)
    if command is None:
        return False
    try:
        process_group = os.getpgid(pid)
    except ProcessLookupError:
        return False
    return process_group == pid and str(start_script) in command and f"--managed {token}" in command


def port_is_open() -> bool:
    try:
        with socket.create_connection((HOST, PORT), timeout=0.2):
            return True
    except OSError:
        return False


def wait_for_health(state: dict[str, object], timeout: float = 120.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not is_owned_process(state):
            raise LauncherError("TradingAgents-KR Web exited before it became ready")
        try:
            with urllib.request.urlopen(HEALTH_URL, timeout=0.25) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.2)
    raise LauncherError("TradingAgents-KR Web did not become ready in time")


def group_exists(pid: int) -> bool:
    try:
        os.killpg(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def wait_for_stop(pid: int, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not group_exists(pid) and not port_is_open():
            return True
        time.sleep(0.1)
    return not group_exists(pid) and not port_is_open()


def signal_owned_group(state: dict[str, object], state_path: Path) -> None:
    if not is_owned_process(state):
        raise LauncherError("refusing to signal a process not owned by this launcher")
    pid = int(state["pid"])
    os.killpg(pid, signal.SIGINT)
    if not wait_for_stop(pid, 15.0):
        if not is_owned_process(state):
            raise LauncherError("managed launcher exited but port 8765 is still in use")
        os.killpg(pid, signal.SIGTERM)
        if not wait_for_stop(pid, 10.0):
            raise LauncherError("managed launcher did not stop after SIGTERM")
    state_path.unlink(missing_ok=True)


def remove_stale_state(state_path: Path, state: dict[str, object]) -> None:
    if is_owned_process(state):
        return
    state_path.unlink(missing_ok=True)


def start(runtime: Path, state_path: Path) -> None:
    state = read_state(state_path)
    if state is not None:
        if is_owned_process(state):
            raise LauncherError(f"TradingAgents-KR Web is already running (PID {state['pid']})")
        remove_stale_state(state_path, state)
    if port_is_open():
        raise LauncherError("port 8765 is in use by a process not owned by this launcher")

    log_path = runtime / "tradingagents-web.log"
    log_descriptor = private_open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    token = secrets.token_hex(16)
    try:
        environment = child_environment(state_home(), include_browser=True)
    except RuntimeEnvironmentError as error:
        raise LauncherError(str(error)) from error
    try:
        process = subprocess.Popen(
            [str(START_SCRIPT), "--managed", token],
            cwd=ROOT,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=log_descriptor,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    finally:
        os.close(log_descriptor)
    state = {"pid": process.pid, "token": token, "root": str(ROOT)}
    write_state(state_path, state)
    try:
        wait_for_health(state)
    except BaseException:
        if is_owned_process(state):
            try:
                signal_owned_group(state, state_path)
            except LauncherError:
                pass
        raise
    print(f"TradingAgents-KR Web이 {HEALTH_URL.removesuffix('/health')}/ 에서 백그라운드로 실행 중입니다.")
    print(f"PID: {process.pid}")
    print(f"로그: {log_path}")
    print("중지: ./start stop")


def stop(state_path: Path) -> None:
    state = read_state(state_path)
    if state is None:
        if port_is_open():
            raise LauncherError("port 8765 is in use by a process not owned by this launcher")
        print("TradingAgents-KR Web이 실행 중이 아닙니다.")
        return
    if not is_owned_process(state):
        remove_stale_state(state_path, state)
        if port_is_open():
            raise LauncherError("stale launcher state was removed, but port 8765 is still in use")
        print("오래된 실행 상태를 정리했습니다.")
        return
    pid = int(state["pid"])
    signal_owned_group(state, state_path)
    print(f"TradingAgents-KR Web을 중지했습니다 (PID {pid}).")


def status(state_path: Path) -> None:
    state = read_state(state_path)
    if state is None:
        print("TradingAgents-KR Web이 실행 중이 아닙니다.")
        return
    if not is_owned_process(state):
        remove_stale_state(state_path, state)
        print("오래된 실행 상태를 정리했습니다. TradingAgents-KR Web이 실행 중이 아닙니다.")
        return
    print(f"TradingAgents-KR Web이 실행 중입니다 (PID {state['pid']}, {HEALTH_URL.removesuffix('/health')}/).")


def main() -> None:
    parser = argparse.ArgumentParser(prog="start")
    parser.add_argument("action", nargs="?", default="start", choices=("start", "stop", "status"))
    arguments = parser.parse_args()
    runtime = state_home() / "launcher"
    state_path = runtime / "process.json"
    with operation_lock(runtime):
        if arguments.action == "start":
            start(runtime, state_path)
        elif arguments.action == "stop":
            stop(state_path)
        else:
            status(state_path)


if __name__ == "__main__":
    try:
        main()
    except LauncherError as error:
        print(f"start: {error}", file=sys.stderr)
        raise SystemExit(1) from error
