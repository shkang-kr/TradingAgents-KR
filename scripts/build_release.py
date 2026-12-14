#!/usr/bin/env python3
# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
"""Build reproducible, target-specific TradingAgents-KR Web release archives."""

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
EXECUTABLES = {
    Path("start"),
    Path("start.sh"),
    Path("start.command"),
    Path("scripts/ensure_engine.sh"),
    Path("scripts/launcher.py"),
    ENGINE,
}
TOP_LEVEL_FILES = (
    "VERSION",
    "README.md",
    "CHANGELOG.md",
    "CREDITS.md",
    "LICENSE",
    "NOTICE",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "docs/releases/v1.0.0.md",
    "docs/releases/v1.0.1.md",
    "docs/releases/v1.0.2.md",
    "docs/report-contract-v1.md",
    "docs/report-contract-v2.md",
    "requirements.lock",
    "start",
    "start.sh",
    "start.command",
    "scripts/ensure_engine.sh",
    "scripts/launcher.py",
)
TREE_ROOTS = (
    "app/tradingagents_web",
    "THIRD_PARTY_LICENSES",
)
TREE_FILES = (
    "app/tradingagents_web/__init__.py",
    "app/tradingagents_web/__main__.py",
    "app/tradingagents_web/app.py",
    "app/tradingagents_web/assets/fonts/NanumGothic-Bold.ttf",
    "app/tradingagents_web/assets/fonts/NanumGothic-Regular.ttf",
    "app/tradingagents_web/assets/fonts/OFL.txt",
    "app/tradingagents_web/bridge.py",
    "app/tradingagents_web/instance_lock.py",
    "app/tradingagents_web/paths.py",
    "app/tradingagents_web/pdf.py",
    "app/tradingagents_web/private_file.py",
    "app/tradingagents_web/report_contract.py",
    "app/tradingagents_web/research.py",
    "app/tradingagents_web/runtime_environment.py",
    "app/tradingagents_web/settings.py",
    "app/tradingagents_web/static/app.js",
    "app/tradingagents_web/static/icons.svg",
    "app/tradingagents_web/static/index.html",
    "app/tradingagents_web/static/styles.css",
    "THIRD_PARTY_LICENSES/Bun-1.4.5-LICENSE.md",
    "THIRD_PARTY_LICENSES/NanumGothic-OFL.txt",
    "THIRD_PARTY_LICENSES/README.md",
    "THIRD_PARTY_LICENSES/TradingAgents-KR-CREDITS.md",
    "THIRD_PARTY_LICENSES/TradingAgents-KR-LICENSE",
    "THIRD_PARTY_LICENSES/TradingAgents-KR-NOTICE.md",
    "THIRD_PARTY_LICENSES/TradingAgents-LICENSE",
    "THIRD_PARTY_LICENSES/npm/ai-7.0.183-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/ai-sdk__anthropic-4.0.110-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/ai-sdk__deepseek-3.0.91-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/ai-sdk__gateway-4.0.156-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/ai-sdk__google-4.0.128-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/ai-sdk__openai-4.0.125-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/ai-sdk__openai-compatible-3.0.96-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/ai-sdk__provider-4.0.39-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/ai-sdk__provider-utils-5.0.85-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/ajv-8.20.0-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/eventsource-parser-3.1.1-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/fast-deep-equal-3.1.3-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/fast-uri-3.1.9-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/json-schema-traverse-1.0.0-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/openapi-fetch-0.17.0-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/openrouter__ai-sdk-provider-3.1.0-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/tldts-7.4.19-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/tldts-core-7.4.20-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/tough-cookie-6.1.0-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/uuid-14.0.3-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/vercel__oidc-3.2.0-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/workflow__serde-4.1.0-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/yahoo-finance2-4.0.6-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/yaml-2.9.1-LICENSE.txt",
    "THIRD_PARTY_LICENSES/npm/zod-4.6.7-LICENSE.txt",
    "THIRD_PARTY_LICENSES/runtime-packages.json",
)
FORBIDDEN_RELEASE_PARTS = {
    ".agents",
    ".git",
    ".github",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "node_modules",
    "playwright-report",
    "reports",
    "sessions",
    "state",
    "tasks",
    "test-results",
    "tests",
    "worktrees",
}
FORBIDDEN_RELEASE_NAMES = {
    ".coverage",
    ".ds_store",
    ".env",
    "credentials.json",
    "settings.json",
}
CREDENTIAL_PATTERNS = (
    re.compile(rb"AKIA[0-9A-Z]{16}"),
    re.compile(rb"ABSK[A-Za-z0-9+/=_-]{16,}"),
    re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
)


def validate_release_path(relative: Path) -> None:
    """Reject state, test, cache and source-only paths before archiving."""
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"unsafe release path: {relative}")
    lowered_parts = {part.lower() for part in relative.parts}
    if lowered_parts & FORBIDDEN_RELEASE_PARTS or relative.name.lower() in FORBIDDEN_RELEASE_NAMES:
        raise ValueError(f"forbidden release path: {relative}")
    if relative.parts and relative.parts[0] == "engine" and relative != ENGINE:
        raise ValueError(f"source-only engine artifact: {relative}")


def validate_source_path(source: Path, relative: Path) -> None:
    """Reject symlinks in every component of an allowlisted source path."""
    candidate = source
    for part in relative.parts:
        candidate = candidate / part
        if candidate.is_symlink():
            raise ValueError(f"release input path contains a symbolic link: {relative}")


def validate_release_payload(relative: Path, payload: bytes, source: Path = ROOT) -> None:
    """Reject machine paths and recognizable credential material."""
    machine_paths = {
        b"/Users/",
        b"/home/",
        b":\\Users\\",
        str(source.resolve()).encode(),
    }
    if any(marker and marker in payload for marker in machine_paths):
        raise ValueError(f"absolute build path found in {relative}")
    if any(pattern.search(payload) for pattern in CREDENTIAL_PATTERNS):
        raise ValueError(f"credential material found in {relative}")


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
    files = [Path(name) for name in (*TOP_LEVEL_FILES, *TREE_FILES)]
    expected_tree_files = {Path(name) for name in TREE_FILES}
    for tree in TREE_ROOTS:
        root = source / tree
        for path in root.rglob("*"):
            relative = path.relative_to(source)
            if path.is_symlink():
                raise ValueError(f"release tree contains a symbolic link: {relative}")
            if not path.is_file() or "__pycache__" in path.parts or path.name.endswith((".pyc", ".pyo")):
                continue
            if relative not in expected_tree_files:
                raise ValueError(f"unexpected release tree file: {relative}")
    files.append(ENGINE)
    result = sorted(set(files), key=lambda path: path.as_posix())
    for relative in result:
        validate_release_path(relative)
        validate_source_path(source, relative)
    missing = [path for path in result if not (source / path).is_file()]
    if missing:
        raise FileNotFoundError(f"release input is missing: {missing[0]}")
    non_regular = [path for path in result if (source / path).is_symlink()]
    if non_regular:
        raise ValueError(f"release input is not a regular file: {non_regular[0]}")
    if not os.access(source / ENGINE, os.X_OK):
        raise PermissionError(f"release engine is not executable: {source / ENGINE}")
    return result


def archive_name(target: str, source: Path = ROOT) -> str:
    return f"tradingagents-kr-web-{version(source)}-{target}.zip"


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
            validate_release_payload(relative, payload, source)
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
