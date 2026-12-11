#!/usr/bin/env python3
# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
"""Validate an exact TradingAgents Web release archive and checksum."""

from __future__ import annotations

import argparse
import re
import stat
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from build_release import (
    ENGINE,
    EXECUTABLES,
    ROOT,
    current_target,
    release_files,
    sha256,
    version,
)

FORBIDDEN_PARTS = {
    ".git",
    ".github",
    ".venv",
    "node_modules",
    "tests",
    "test-results",
    "playwright-report",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "sessions",
    "reports",
    "state",
}


def parse_archive(path: Path) -> tuple[str, str]:
    match = re.fullmatch(r"tradingagents-web-(.+)-(darwin-arm64|darwin-x64|linux-x64|linux-arm64)\.zip", path.name)
    if not match:
        raise ValueError("release archive name is invalid")
    return match.group(1), match.group(2)


def extract_with_modes(path: Path, destination: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            extracted = Path(archive.extract(info, destination))
            extracted.chmod(stat.S_IMODE(info.external_attr >> 16))


def verify_archive(path: Path, source: Path = ROOT, run_engine: bool = True) -> dict[str, str | int]:
    path = path.resolve()
    archive_version, target = parse_archive(path)
    if archive_version != version(source):
        raise ValueError("archive version does not match VERSION")
    prefix = path.stem
    expected = {f"{prefix}/{relative.as_posix()}" for relative in release_files(source)}
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise ValueError("archive contains duplicate paths")
        if set(names) != expected:
            missing = sorted(expected - set(names))
            extra = sorted(set(names) - expected)
            raise ValueError(f"archive manifest mismatch; missing={missing[:3]} extra={extra[:3]}")
        engine_count = 0
        for info in infos:
            member = PurePosixPath(info.filename)
            if member.is_absolute() or ".." in member.parts or any(part in FORBIDDEN_PARTS for part in member.parts):
                raise ValueError(f"unsafe archive member: {info.filename}")
            relative = Path(*member.parts[1:])
            if relative == ENGINE:
                engine_count += 1
            unix_mode = info.external_attr >> 16
            if stat.S_ISLNK(unix_mode):
                raise ValueError(f"archive contains a symbolic link: {info.filename}")
            expected_mode = 0o755 if relative in EXECUTABLES else 0o644
            if stat.S_IMODE(unix_mode) != expected_mode:
                raise ValueError(f"unexpected file mode for {info.filename}")
            payload = archive.read(info)
            if b"/Users/" in payload or b"/home/runner/work/" in payload:
                raise ValueError(f"absolute user path found in {info.filename}")
        if engine_count != 1:
            raise ValueError("archive must contain exactly one standalone engine")
    checksum_file = path.parent / "SHA256SUMS"
    expected_line = f"{sha256(path)}  {path.name}"
    if not checksum_file.is_file() or expected_line not in checksum_file.read_text(encoding="utf-8").splitlines():
        raise ValueError("SHA256SUMS does not contain the exact archive digest")
    if run_engine and target == current_target():
        with tempfile.TemporaryDirectory(prefix="tradingagents-verify-") as temporary:
            extract_with_modes(path, Path(temporary))
            executable = Path(temporary) / prefix / ENGINE
            result = subprocess.run(
                [str(executable), "self-test"],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0 or '"type":"plan.updated"' not in result.stdout or result.stderr:
                raise ValueError("standalone engine self-test failed")
    evidence: dict[str, str | int] = {
        "zip": str(path),
        "target": target,
        "size": path.stat().st_size,
        "sha256": sha256(path),
    }
    print(f"verified zip: {path}")
    print(f"supported target: {target}")
    print(f"size: {evidence['size']} bytes")
    print(f"sha256: {evidence['sha256']}")
    return evidence


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    arguments = parser.parse_args()
    verify_archive(arguments.archive)


if __name__ == "__main__":
    main()
