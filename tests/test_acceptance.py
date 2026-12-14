# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import acceptance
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
        assert first.name == "tradingagents-kr-web-1.0.2-darwin-arm64.zip"
        assert sum(name.endswith("/engine/dist-bin/tradingagents-web-engine") for name in names) == 1
        forbidden = (
            "/.agents/",
            "/.git/",
            "/.github/",
            "/tests/",
            "/node_modules/",
            "/.venv/",
            "/sessions/",
            "/reports/",
            "/engine/src/",
            "/engine/tests/",
        )
        assert not any(token in name for token in forbidden for name in names)
        assert f"{first.stem}/docs/report-contract-v1.md" in names
        assert f"{first.stem}/docs/report-contract-v2.md" in names
        required_notices = (
            "README.md",
            "docs/releases/v1.0.1.md",
            "docs/releases/v1.0.2.md",
            "NOTICE",
            "LICENSE",
            "THIRD_PARTY_LICENSES/TradingAgents-LICENSE",
            "THIRD_PARTY_LICENSES/TradingAgents-KR-LICENSE",
            "THIRD_PARTY_LICENSES/TradingAgents-KR-NOTICE.md",
            "THIRD_PARTY_LICENSES/TradingAgents-KR-CREDITS.md",
            "THIRD_PARTY_LICENSES/NanumGothic-OFL.txt",
            "THIRD_PARTY_LICENSES/Bun-1.4.5-LICENSE.md",
            "THIRD_PARTY_LICENSES/runtime-packages.json",
        )
        for relative in required_notices:
            member = f"{first.stem}/{relative}"
            assert member in names
            assert archive.read(member) == (source / relative).read_bytes()
        packaged_notice = archive.read(f"{first.stem}/NOTICE").decode()
        assert "ce0aa456419800c29325516f984fc55a9a8f14dd" in packaged_notice
        assert "Korean revision is a root commit" in packaged_notice
        for info in archive.infolist():
            relative = Path(*Path(info.filename).parts[1:])
            expected = 0o755 if relative in build_release.EXECUTABLES else 0o644
            assert stat.S_IMODE(info.external_attr >> 16) == expected


def test_clean_source_materialization_rejects_linked_tracked_parent(tmp_path: Path) -> None:
    source = tmp_path / "tracked"
    source.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=source, check=True)
    tests = source / "tests"
    tests.mkdir()
    (tests / "tracked.py").write_text("print('tracked')\n", encoding="utf-8")
    subprocess.run(["git", "add", "tests/tracked.py"], cwd=source, check=True)
    tests_real = source / "tests-real"
    tests.rename(tests_real)
    tests.symlink_to(tests_real, target_is_directory=True)

    with pytest.raises(ValueError, match="symbolic link"):
        acceptance.materialize_tracked_source(source, tmp_path / "copy")


def test_builder_and_verifier_reject_unexpected_or_linked_tree_files(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    archive = build_release.build_archive("darwin-arm64", tmp_path / "dist", source)
    preview = source / "app" / "tradingagents_web" / "static" / "preview.pdf"
    preview.write_bytes(b"source-only preview")
    with pytest.raises(ValueError, match="unexpected release tree file"):
        build_release.build_archive("darwin-arm64", tmp_path / "extra", source)
    with pytest.raises(ValueError, match="unexpected release tree file"):
        verify_release.verify_archive(archive, source, run_engine=False)
    preview.unlink()
    link = source / "app" / "tradingagents_web" / "static" / "linked.js"
    link.symlink_to(source / "app" / "tradingagents_web" / "static" / "app.js")
    with pytest.raises(ValueError, match="symbolic link"):
        build_release.release_files(source)
    link.unlink()

    docs = source / "docs"
    docs_real = source / "docs-real"
    docs.rename(docs_real)
    docs.symlink_to(docs_real, target_is_directory=True)
    with pytest.raises(ValueError, match="symbolic link"):
        build_release.build_archive("darwin-arm64", tmp_path / "linked-parent", source)
    with pytest.raises(ValueError, match="symbolic link"):
        verify_release.verify_archive(archive, source, run_engine=False)


def test_pdf_heading_sequence_requires_exact_order_and_section_ownership() -> None:
    expected = ["핵심 지표", "투자 논지", "상승 요인", "핵심 위험", "Sources"]
    valid = "핵심 지표\n지표 본문\n투자 논지\n논지 본문\n상승 요인\n상승 본문\n핵심 위험\n위험 본문\nSources\n출처 본문"
    acceptance.assert_pdf_heading_sequence(valid, expected)
    acceptance.assert_pdf_section_content(
        valid,
        expected,
        {
            "핵심 지표": ["지표 본문"],
            "투자 논지": ["논지 본문"],
            "상승 요인": ["상승 본문"],
            "핵심 위험": ["위험 본문"],
            "Sources": ["출처 본문"],
        },
    )
    malformed = "핵심 지표\n투자 논지\n상승 요인\n상승 요인\n본문의 핵심 위험 설명\nSources"
    with pytest.raises(AssertionError, match="order or multiplicity"):
        acceptance.assert_pdf_heading_sequence(malformed, expected)
    extra_heading = valid + "\n핵심 요약\n형식 C 섹션"
    with pytest.raises(AssertionError, match="order or multiplicity"):
        acceptance.assert_pdf_heading_sequence(extra_heading, expected)

    c_headings = list(acceptance.REPORT_CASES[1]["pdf_sections"])
    swapped = "\n".join(
        f"{heading}\n{body}"
        for heading, body in zip(
            c_headings,
            ["요약 본문", "산업 본문", "사업 본문", "재무 본문", "가치 본문", "가격 본문", "위험 본문", "지표 본문", "미확인 본문", "출처 본문"],
        )
    )
    with pytest.raises(AssertionError, match="is missing"):
        acceptance.assert_pdf_section_content(
            swapped,
            c_headings,
            {"기업과 사업 모델": ["사업 본문"], "산업 및 경쟁 구도": ["산업 본문"]},
        )


def test_clean_acceptance_cases_cover_adjudication_gate_and_mixed_findings() -> None:
    cases = {case["analysis_type"]: case for case in acceptance.REPORT_CASES}
    assert tuple(cases) == ("report", "comprehensive")
    assert cases["report"]["generate_label"] == "리서치 보고서 생성"
    assert cases["comprehensive"]["generate_label"] == "종합 보고서 생성"
    assert cases["report"]["dashboard_counts"] == ["4", "3", "3", "3", "1", "1"]
    assert cases["comprehensive"]["dashboard_counts"] == ["4", "3", "3", "8", "1", "2"]
    for case in cases.values():
        assert case["accepted_dashboard"]
        assert case["rejected"]
        assert case["unverified"]
        assert case["browser_sections"][-2:] == ["unverified", "sources"]
        assert case["pdf_sections"][-2:] == ["확인되지 않은 항목", "Sources"]

    source = (ROOT / "scripts" / "acceptance.py").read_text(encoding="utf-8")
    required_checks = (
        "report or PDF became available before explicit generation",
        "adjudication dialog did not restore card focus",
        "rejection detail is not available on hover",
        "rejection detail is not available on keyboard focus",
        "rejection detail is not available on touch-style click",
        "unverified claim was not consolidated once",
        "browser/PDF citation mapping differs",
        "follow-up retained the prior report gate state",
        "assert_loopback_listener()",
        "sentinel credential leaked",
    )
    for check in required_checks:
        assert check in source


def test_release_guards_reject_state_source_and_credential_material(tmp_path: Path) -> None:
    for relative in (
        Path(".agents/tasks/task.json"),
        Path("credentials.json"),
        Path("sessions/turn.json"),
        Path("tests/test_app.py"),
        Path("engine/src/bridge.ts"),
    ):
        with pytest.raises(ValueError):
            build_release.validate_release_path(relative)

    with pytest.raises(ValueError, match="absolute build path"):
        build_release.validate_release_payload(Path("README.md"), b"/Users/example/private", tmp_path)
    with pytest.raises(ValueError, match="credential material"):
        build_release.validate_release_payload(Path("README.md"), b"AKIA1234567890ABCDEF", tmp_path)
    with pytest.raises(ValueError, match="credential material"):
        build_release.validate_release_payload(
            Path("README.md"), b"AWS_BEARER_TOKEN_BEDROCK=ABSK1234567890abcdefghijkl", tmp_path
        )
    with pytest.raises(ValueError, match="credential material"):
        build_release.validate_release_payload(
            Path("README.md"), b"-----BEGIN PRIVATE KEY-----\nsecret", tmp_path
        )


def test_builder_and_verifier_reject_bedrock_bearer_tokens(monkeypatch, tmp_path: Path) -> None:
    source = make_source(tmp_path)
    readme = source / "README.md"
    readme.write_text(
        readme.read_text(encoding="utf-8") + "\nAWS_BEARER_TOKEN_BEDROCK=ABSK1234567890abcdefghijkl\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="credential material"):
        build_release.build_archive("darwin-arm64", tmp_path / "rejected", source)
    patterns = build_release.CREDENTIAL_PATTERNS
    with monkeypatch.context() as patch:
        patch.setattr(build_release, "CREDENTIAL_PATTERNS", ())
        archive = build_release.build_archive("darwin-arm64", tmp_path / "unsafe", source)
    assert build_release.CREDENTIAL_PATTERNS == patterns
    with pytest.raises(ValueError, match="credential material"):
        verify_release.verify_archive(archive, source, run_engine=False)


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
    engine = (ROOT / "engine" / "src" / "bridge.ts").read_text()
    assert "TRADINGAGENTS_WEB_ENGINE_SELF_TEST" not in engine
    assert "TRADINGAGENTS_WEB_TEST_ALLOW_ENDPOINT" not in engine
    harness = (ROOT / "tests" / "release_test_harness.py").read_text()
    assert "test_harness=True" in harness
    assert "--test-harness" in (ROOT / "app" / "tradingagents_web" / "bridge.py").read_text()


def test_release_scripts_and_shell_verifier_are_executable() -> None:
    for relative in (
        "scripts/verify.sh",
        "scripts/ensure_engine.sh",
        "start",
        "start.sh",
        "start.command",
    ):
        path = ROOT / relative
        assert os.access(path, os.X_OK), relative
