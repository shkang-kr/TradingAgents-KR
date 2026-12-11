#!/usr/bin/env python3
# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
"""Build reproducible, target-specific TradingAgents Web release archives."""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import re
import stat
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("darwin-arm64",)
FIXED_TIME = (2026, 1, 1, 0, 0, 0)
ENGINE = Path("engine/dist-bin/tradingagents-web-engine")
EXECUTABLES = {Path("start.sh"), Path("start.command"), Path("scripts/ensure_engine.sh"), ENGINE}
TOP_LEVEL_FILES = (
    "VERSION",
    "README.md",
    "LICENSE",
    "NOTICE",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "requirements.lock",
    "start.sh",
    "start.command",
    "scripts/ensure_engine.sh",
)
TREE_ROOTS = (
    "app/tradingagents_web",
    "THIRD_PARTY_LICENSES",
)


def current_target() -> str:
    os_name = platform.system().lower()
    machine = platform.machine().lower()
    os_part = {"darwin": "darwin", "linux": "linux"}.get(os_name)
    arch_part = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x64", "amd64": "x64"}.get(machine)
    if not os_part or not arch_part:
        raise ValueError(f"unsupported build platform: {platform.system()} {platform.machine()}")
    target = f"{os_part}-{arch_part}"
    if target not in TARGETS:
        raise ValueError(f"unsupported build target: {target}")
    return target


def version(source: Path = ROOT) -> str:
    value = (source / "VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?", value):
        raise ValueError("VERSION must contain one semantic version")
    return value


def release_files(source: Path = ROOT) -> list[Path]:
    files = [Path(name) for name in TOP_LEVEL_FILES]
    for tree in TREE_ROOTS:
        files.extend(
            path.relative_to(source)
            for path in (source / tree).rglob("*")
            if path.is_file() and "__pycache__" not in path.parts and not path.name.endswith((".pyc", ".pyo"))
        )
    files.append(ENGINE)
    result = sorted(set(files), key=lambda path: path.as_posix())
    missing = [path for path in result if not (source / path).is_file()]
    if missing:
        raise FileNotFoundError(f"release input is missing: {missing[0]}")
    if not os.access(source / ENGINE, os.X_OK):
        raise PermissionError(f"release engine is not executable: {source / ENGINE}")
    return result


def archive_name(target: str, source: Path = ROOT) -> str:
    return f"tradingagents-web-{version(source)}-{target}.zip"


def build_archive(target: str, output_dir: Path, source: Path = ROOT) -> Path:
    if target == "current":
        target = current_target()
    if target not in TARGETS:
        raise ValueError(f"unsupported target: {target}")
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / archive_name(target, source)
    temporary = destination.with_suffix(".zip.tmp")
    prefix = destination.stem
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for relative in release_files(source):
            payload = (source / relative).read_bytes()
            if b"/Users/" in payload or b"/home/runner/work/" in payload:
                raise ValueError(f"absolute build path found in {relative}")
            info = zipfile.ZipInfo(f"{prefix}/{relative.as_posix()}", FIXED_TIME)
            info.create_system = 3
            mode = 0o755 if relative in EXECUTABLES else 0o644
            info.external_attr = (stat.S_IFREG | mode) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    os.replace(temporary, destination)
    write_checksums(output_dir, source)
    digest = sha256(destination)
    print(f"zip: {destination.resolve()}")
    print(f"target: {target}")
    print(f"size: {destination.stat().st_size} bytes")
    print(f"sha256: {digest}")
    return destination


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_checksums(output_dir: Path, source: Path = ROOT) -> Path:
    archives = [
        output_dir / archive_name(target, source)
        for target in TARGETS
        if (output_dir / archive_name(target, source)).is_file()
    ]
    checksum = output_dir / "SHA256SUMS"
    text = "".join(f"{sha256(path)}  {path.name}\n" for path in archives)
    temporary = output_dir / ".SHA256SUMS.tmp"
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, checksum)
    return checksum


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", default="current", choices=("current", *TARGETS))
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    arguments = parser.parse_args()
    build_archive(arguments.target, arguments.output.resolve())


if __name__ == "__main__":
    main()
