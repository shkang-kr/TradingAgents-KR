# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import os
import re
import shutil
import stat
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_release
import verify_release


def make_source(tmp_path: Path) -> Path:
    source = tmp_path / "source"
    source.mkdir()
    for relative in build_release.TOP_LEVEL_FILES:
        destination = source / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, destination)
    for tree in build_release.TREE_ROOTS:
        shutil.copytree(ROOT / tree, source / tree)
    engine = source / build_release.ENGINE
    engine.parent.mkdir(parents=True)
    engine.write_text("#!/bin/sh\nprintf '%s\\n' '{\"event\":{\"type\":\"plan.updated\"}}'\n", encoding="utf-8")
    engine.chmod(0o755)
    return source


def test_release_archive_is_reproducible_and_has_exact_manifest(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    first = build_release.build_archive("darwin-arm64", tmp_path / "one", source)
    second = build_release.build_archive("darwin-arm64", tmp_path / "two", source)
    assert first.read_bytes() == second.read_bytes()
    evidence = verify_release.verify_archive(first, source, run_engine=False)
    assert evidence["target"] == "darwin-arm64"
    with zipfile.ZipFile(first) as archive:
        names = archive.namelist()
        assert sum(name.endswith("/engine/dist-bin/tradingagents-web-engine") for name in names) == 1
        forbidden = ("/.git/", "/.github/", "/tests/", "/node_modules/", "/.venv/", "/sessions/", "/reports/")
        assert not any(token in name for token in forbidden for name in names)
        for info in archive.infolist():
            relative = Path(*Path(info.filename).parts[1:])
            expected = 0o755 if relative in build_release.EXECUTABLES else 0o644
            assert stat.S_IMODE(info.external_attr >> 16) == expected


def test_workflows_pin_actions_cover_supported_target_and_create_only_draft_release() -> None:
    workflows = [
        (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        for name in ("ci.yml", "release.yml")
    ]
    combined = "\n".join(workflows)
    assert build_release.TARGETS == ("darwin-arm64",)
    for target in build_release.TARGETS:
        assert target in combined
    for unsupported in ("darwin-x64", "linux-x64", "linux-arm64"):
        assert unsupported not in combined
    for match in re.findall(r"uses:\s+[^@\s]+@([^\s]+)", combined):
        assert re.fullmatch(r"[0-9a-f]{40}", match)
    release = workflows[1]
    assert "gh release create" in release and "--draft" in release
    assert "pages" not in release.lower()
    assert "git push" not in release
    assert "TRADINGAGENTS_WEB_ENGINE_SELF_TEST=\"1\"" not in combined


def test_release_scripts_and_shell_verifier_are_executable() -> None:
    for relative in ("scripts/verify.sh", "scripts/ensure_engine.sh", "start.sh", "start.command"):
        path = ROOT / relative
        assert os.access(path, os.X_OK), relative
