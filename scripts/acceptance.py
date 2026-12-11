#!/usr/bin/env python3
# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
"""Build a clean tracked source copy, then verify its exact release extraction."""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright
from pypdf import PdfReader
from verify_release import ENGINE, extract_with_modes, verify_archive

SENTINEL = f"acceptance-secret-{secrets.token_hex(16)}"
BASE_URL = "http://127.0.0.1:8765"


def wait_for_health(timeout: float = 120.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{BASE_URL}/health", timeout=0.25) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError("release launcher did not become healthy")


def port_is_open() -> bool:
    with socket.socket() as connection:
        connection.settimeout(0.2)
        return connection.connect_ex(("127.0.0.1", 8765)) == 0


def listening_addresses() -> list[str]:
    if shutil.which("lsof"):
        result = subprocess.run(
            ["lsof", "-nP", "-iTCP:8765", "-sTCP:LISTEN"],
            capture_output=True,
            text=True,
            check=False,
        )
        return [line for line in result.stdout.splitlines()[1:] if line.strip()]
    if shutil.which("ss"):
        result = subprocess.run(["ss", "-ltn", "sport", "=", ":8765"], capture_output=True, text=True, check=False)
        return [line for line in result.stdout.splitlines()[1:] if line.strip()]
    raise RuntimeError("neither lsof nor ss is available to verify the listener")


def assert_loopback_listener() -> None:
    lines = listening_addresses()
    if not lines:
        raise AssertionError("port 8765 has no listening socket")
    for line in lines:
        if "127.0.0.1:8765" not in line:
            raise AssertionError(f"non-loopback listener found: {line}")


def assert_source_manifest(source: Path) -> None:
    required = (
        "VERSION",
        "README.md",
        "requirements.lock",
        "requirements-dev.lock",
        "scripts/build_release.py",
        "scripts/verify_release.py",
        "scripts/verify.sh",
        "app/tradingagents_web/app.py",
        "engine/package-lock.json",
    )
    missing = [name for name in required if not (source / name).is_file()]
    if missing:
        raise AssertionError(f"source checkout is missing {missing[0]}")
    if str(source.resolve()).encode() in (source / "README.md").read_bytes():
        raise AssertionError("README contains the source checkout absolute path")


def materialize_tracked_source(source: Path, destination: Path) -> None:
    result = subprocess.run(
        ["git", "-C", str(source), "ls-files", "-z"],
        capture_output=True,
        check=True,
    )
    destination.mkdir()
    for raw in result.stdout.split(b"\0"):
        if not raw:
            continue
        relative = Path(os.fsdecode(raw))
        origin = source / relative
        target = destination / relative
        if origin.is_symlink() or not origin.is_file():
            raise AssertionError(f"tracked source entry is not a regular file: {relative}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origin, target)


def run_checked(command: list[str], *, cwd: Path, environment: dict[str, str]) -> None:
    print(f"clean source command: {' '.join(command)}", flush=True)
    subprocess.run(command, cwd=cwd, env=environment, check=True)


def build_and_verify_clean_source(source: Path, destination: Path) -> Path:
    materialize_tracked_source(source, destination)
    assert_source_manifest(destination)
    environment = os.environ.copy()
    environment["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    environment["PLAYWRIGHT_BROWSERS_PATH"] = str(destination / ".playwright")
    run_checked([sys.executable, "-m", "venv", ".venv"], cwd=destination, environment=environment)
    python = str(destination / ".venv" / "bin" / "python")
    run_checked(
        [python, "-m", "pip", "install", "-r", "requirements.lock", "-r", "requirements-dev.lock"],
        cwd=destination,
        environment=environment,
    )
    run_checked(["npm", "--prefix", "engine", "ci", "--ignore-scripts"], cwd=destination, environment=environment)
    run_checked(["node", "engine/node_modules/bun/install.js"], cwd=destination, environment=environment)
    run_checked(
        ["npm", "--prefix", "engine", "run", "compile", "--", "--target", "current"],
        cwd=destination,
        environment=environment,
    )
    run_checked([python, "-m", "playwright", "install", "chromium"], cwd=destination, environment=environment)
    run_checked(["./scripts/verify.sh"], cwd=destination, environment=environment)
    run_checked(
        [python, "scripts/build_release.py", "--target", "current"],
        cwd=destination,
        environment=environment,
    )
    archives = list((destination / "dist").glob("tradingagents-web-*.zip"))
    if len(archives) != 1:
        raise AssertionError("clean source build did not produce exactly one release archive")
    run_checked(
        [python, "scripts/verify_release.py", str(archives[0])],
        cwd=destination,
        environment=environment,
    )
    return archives[0]


def configure_and_drive_ui(pdf_path: Path) -> dict[str, str]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()
        page.goto(BASE_URL, wait_until="domcontentloaded")
        page.locator("#settings-dialog").wait_for(state="visible")

        page.locator("#tauric-key").fill(SENTINEL)
        page.locator("#tauric-form button[type=submit]").click()
        page.get_by_text("Tauric 연결을 확인했습니다.", exact=True).wait_for()
        page.locator("#model-key").fill(SENTINEL)
        page.locator("#model-form button[type=submit]").click()
        page.get_by_text("Bedrock 모델 연결을 확인했습니다.", exact=True).wait_for()
        page.locator("#settings-model").select_option("openai.gpt-5-mini")
        page.locator("#model-key").fill(SENTINEL)
        with page.expect_response("**/api/settings/model") as model_response:
            page.locator("#model-form button[type=submit]").click()
        if model_response.value.status != 200:
            raise AssertionError("second model profile was not verified")
        page.get_by_label("설정 닫기").click()

        if page.locator("#model-select option").all_text_contents() != ["openai.gpt-5", "openai.gpt-5-mini"]:
            raise AssertionError("verified model profiles were not exposed as model IDs")
        page.locator("#model-select").select_option("openai.gpt-5-mini")
        page.locator("input[name='analysis-type'][value='comprehensive']").check()
        page.locator("#question").fill("NVDA의 밸류에이션과 위험을 종합 분석해 줘")
        page.locator("#research-form button[type=submit]").click()
        page.locator("#plan-list li").first.wait_for()
        page.locator("#revision").fill("위험 요인을 먼저 검토해 줘")
        page.locator("#revision-form button[type=submit]").click()
        page.get_by_text("핵심 위험 요인 검토", exact=True).wait_for()
        page.locator("#approve-plan").click()
        page.get_by_text("검증용 종합 분석 결과입니다.", exact=False).wait_for()
        if "[1]" not in page.locator("#report-body").text_content():
            raise AssertionError("numbered citation was not rendered")
        if "self-test" not in page.locator("#source-list").text_content():
            raise AssertionError("source evidence was not rendered")

        page.locator("#followup").fill("핵심 위험만 다시 설명해 줘")
        page.locator("#followup-form button").click()
        page.get_by_text("질문 범위: 핵심 위험만 다시 설명해 줘", exact=True).wait_for()
        if page.locator("#progress-list li").count() != 0:
            raise AssertionError("follow-up retained prior turn progress")
        page.locator("#approve-plan").click()
        page.get_by_text("검증용 종합 분석 결과입니다.", exact=False).wait_for()
        if page.locator("#progress-list li").count() != 3:
            raise AssertionError("follow-up progress contains mixed turn entries")

        with page.expect_download() as download_info:
            page.locator("#pdf-button").click()
        download = download_info.value
        download.save_as(pdf_path)
        storage = page.evaluate("() => ({local: localStorage.length, session: sessionStorage.length})")
        if storage != {"local": 0, "session": 0}:
            raise AssertionError("browser storage is not empty")
        cookies = context.cookies()
        session = next((cookie for cookie in cookies if cookie["name"] == "tradingagents_web_session"), None)
        if not session or not session["httpOnly"] or session["sameSite"] != "Strict":
            raise AssertionError("session cookie does not have the required protections")
        html = page.content()
        if SENTINEL in html:
            raise AssertionError("credential leaked into rendered HTML")
        browser.close()
    text = "\n".join(page.extract_text() or "" for page in PdfReader(str(pdf_path)).pages)
    if "검증용 종합 분석 결과" not in text or "NVDA" not in text:
        raise AssertionError("Hangul PDF text extraction failed")
    if "[1]" not in text or "[e1]" in text:
        raise AssertionError("PDF citations were not normalized to source numbers")
    if "핵심 위험만 다시 설명해 줘" not in text or "위험 요인을 먼저 검토해 줘" in text:
        raise AssertionError("follow-up PDF contains mixed turn state")
    return {"pdf": str(pdf_path), "pdf_text": "Hangul extraction PASS"}


def secret_locations(roots: list[Path]) -> list[Path]:
    needle = SENTINEL.encode()
    found: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        paths = [root] if root.is_file() else root.rglob("*")
        for path in paths:
            if path.is_file() and not path.is_symlink():
                try:
                    if needle in path.read_bytes():
                        found.append(path.resolve())
                except OSError:
                    continue
    return found


def run_acceptance(source: Path, archive: Path) -> None:
    source = source.resolve()
    archive = archive.resolve()
    assert_source_manifest(source)
    if port_is_open():
        raise RuntimeError("port 8765 is already in use")
    prefix = archive.stem
    with tempfile.TemporaryDirectory(prefix="tradingagents-acceptance-") as temporary_name:
        temporary = Path(temporary_name)
        clean_source = temporary / "source"
        clean_archive = build_and_verify_clean_source(source, clean_source)
        evidence = verify_archive(archive, source)
        if clean_archive.read_bytes() != archive.read_bytes():
            raise AssertionError("clean source build does not match the supplied release archive")
        extraction = temporary / "extracted"
        clean_home = temporary / "home"
        state_home = temporary / "state"
        extraction.mkdir()
        clean_home.mkdir(mode=0o700)
        extract_with_modes(archive, extraction)
        release = extraction / prefix
        launcher = release / "start.sh"
        if not os.access(launcher, os.X_OK) or not os.access(release / ENGINE, os.X_OK):
            raise AssertionError("release launcher or engine is not executable")
        log_path = temporary / "launcher.log"
        environment = os.environ.copy()
        environment.update(
            HOME=str(clean_home),
            TRADINGAGENTS_WEB_HOME=str(state_home),
            TRADINGAGENTS_WEB_ENGINE_SELF_TEST="1",
            TRADINGAGENTS_WEB_NO_BROWSER="1",
            TRADINGAGENTS_WEB_OPEN_BROWSER="0",
            PYTHONUNBUFFERED="1",
        )
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [str(launcher)],
                cwd=release,
                env=environment,
                stdout=log,
                stderr=subprocess.STDOUT,
                text=True,
                start_new_session=True,
            )
        try:
            wait_for_health()
            assert_loopback_listener()
            pdf_evidence = configure_and_drive_ui(temporary / "report.pdf")
            credentials = state_home / "credentials.json"
            if stat.S_IMODE(state_home.stat().st_mode) != 0o700:
                raise AssertionError("state directory mode is not 0700")
            if stat.S_IMODE(credentials.stat().st_mode) != 0o600:
                raise AssertionError("credential file mode is not 0600")
            locations = secret_locations([release, state_home, clean_home, log_path])
            if set(locations) != {credentials.resolve()}:
                raise AssertionError(f"sentinel credential leaked: {locations}")
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGINT)
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=10)
        deadline = time.monotonic() + 5
        while port_is_open() and time.monotonic() < deadline:
            time.sleep(0.1)
        if port_is_open():
            raise AssertionError("Ctrl+C did not close port 8765")
        if process.returncode not in (0, 130):
            raise AssertionError(f"launcher exited with {process.returncode}; log={log_path.read_text(encoding='utf-8')}")
        print(f"zip path: {evidence['zip']}")
        print(f"zip size: {evidence['size']} bytes")
        print(f"zip sha256: {evidence['sha256']}")
        print(f"exact run command: cd {release} && ./start.sh")
        print("source test result: fresh tracked copy install/compile/verification/release build PASS")
        print("archive test result: clean extraction, HTTP/UI/PDF/security/shutdown checks PASS")
        print(f"supported target: {evidence['target']}")
        print(f"pdf result: {pdf_evidence['pdf_text']}")
        print("remaining limitation: live provider requests and platform code signing are not exercised in deterministic mode")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    arguments = parser.parse_args()
    run_acceptance(arguments.source, arguments.archive)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"acceptance failed: {error}", file=sys.stderr)
        raise
