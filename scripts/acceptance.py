#!/usr/bin/env python3
# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
"""Build a clean tracked source copy, then verify its exact release extraction."""

from __future__ import annotations

import argparse
import os
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

from build_release import validate_source_path
from playwright.sync_api import Page, sync_playwright
from pypdf import PdfReader
from verify_release import ENGINE, extract_with_modes, verify_archive

SENTINEL = f"acceptance-secret-{secrets.token_hex(16)}"
BASE_URL = "http://127.0.0.1:8765"
VERIFIED_MODEL = "openai.gpt-5-mini"
CITATION = re.compile(r"\[\d+(?:,\s*\d+)*\]")
REPORT_CASES: tuple[dict[str, Any], ...] = (
    {
        "analysis_type": "report",
        "title": "리서치 보고서",
        "question": "NVDA 형식 A 검증",
        "revision": "형식 A 이전 수정 요청",
        "followup": "형식 A 후속 질문",
        "initial_completion": "초기 검증용 투자 의견입니다. [1, 2]",
        "followup_completion": "후속 검증용 투자 의견입니다. [1, 2]",
        "browser_sections": [
            "metadata",
            "key_metrics",
            "investment_thesis",
            "upside_factors",
            "key_risks",
            "sources",
        ],
        "pdf_sections": ["핵심 지표", "투자 논지", "상승 요인", "핵심 위험", "Sources"],
        "initial_content": [
            "초기 검증 지표",
            "100 [1]",
            "초기 검증용 투자 의견입니다. [1, 2]",
            "초기 검증용 상승 요인입니다. [2]",
            "초기 검증용 핵심 위험입니다. [1]",
        ],
        "initial_sections": {
            "key_metrics": ["초기 검증 지표", "100 [1]"],
            "investment_thesis": ["초기 검증용 투자 의견입니다. [1, 2]"],
            "upside_factors": ["초기 검증용 상승 요인입니다. [2]"],
            "key_risks": ["초기 검증용 핵심 위험입니다. [1]"],
        },
        "followup_content": [
            "후속 검증 지표",
            "100 [1]",
            "후속 검증용 투자 의견입니다. [1, 2]",
            "후속 검증용 상승 요인입니다. [2]",
            "후속 검증용 핵심 위험입니다. [1]",
        ],
        "followup_sections": {
            "key_metrics": ["후속 검증 지표", "100 [1]"],
            "investment_thesis": ["후속 검증용 투자 의견입니다. [1, 2]"],
            "upside_factors": ["후속 검증용 상승 요인입니다. [2]"],
            "key_risks": ["후속 검증용 핵심 위험입니다. [1]"],
        },
        "citations": ["[2]", "[1]", "[1, 2]", "[2]", "[1]", "[1]", "[2]"],
        "include_context": False,
        "page_count": 1,
        "pdf_name": "format-a-report.pdf",
    },
    {
        "analysis_type": "comprehensive",
        "title": "종합 분석",
        "question": "NVDA 형식 C 검증",
        "revision": "형식 C 이전 수정 요청",
        "followup": "형식 C 후속 질문",
        "initial_completion": "초기 검증용 요약입니다. [1, 2]",
        "followup_completion": "후속 검증용 요약입니다. [1, 2]",
        "browser_sections": [
            "executive_summary",
            "company_business_model",
            "industry_competition",
            "results_financial_condition",
            "valuation",
            "price_technical_analysis",
            "catalysts_and_risks",
            "monitoring_indicators",
            "sources",
        ],
        "pdf_sections": [
            "핵심 요약",
            "기업과 사업 모델",
            "산업 및 경쟁 구도",
            "실적 및 재무 상태",
            "밸류에이션",
            "가격 및 기술적 분석",
            "촉매와 위험",
            "모니터링 지표",
            "Sources",
        ],
        "initial_content": [
            "초기 검증용 요약입니다. [1, 2]",
            "초기 검증용 비즈니스 모델입니다. [2]",
            "초기 검증용 산업 분석입니다. [1]",
            "초기 검증용 재무 분석입니다. [1]",
            "초기 검증용 가치 평가입니다. [1, 2]",
            "초기 검증용 주가 분석입니다. [1]",
            "초기 검증용 촉매 및 위험입니다. [2]",
            "초기 검증용 모니터링 지표입니다. [1]",
        ],
        "initial_sections": {
            "executive_summary": ["초기 검증용 요약입니다. [1, 2]"],
            "company_business_model": ["초기 검증용 비즈니스 모델입니다. [2]"],
            "industry_competition": ["초기 검증용 산업 분석입니다. [1]"],
            "results_financial_condition": ["초기 검증용 재무 분석입니다. [1]"],
            "valuation": ["초기 검증용 가치 평가입니다. [1, 2]"],
            "price_technical_analysis": ["초기 검증용 주가 분석입니다. [1]"],
            "catalysts_and_risks": ["초기 검증용 촉매 및 위험입니다. [2]"],
            "monitoring_indicators": ["초기 검증용 모니터링 지표입니다. [1]"],
        },
        "followup_content": [
            "후속 검증용 요약입니다. [1, 2]",
            "후속 검증용 비즈니스 모델입니다. [2]",
            "후속 검증용 산업 분석입니다. [1]",
            "후속 검증용 재무 분석입니다. [1]",
            "후속 검증용 가치 평가입니다. [1, 2]",
            "후속 검증용 주가 분석입니다. [1]",
            "후속 검증용 촉매 및 위험입니다. [2]",
            "후속 검증용 모니터링 지표입니다. [1]",
        ],
        "followup_sections": {
            "executive_summary": ["후속 검증용 요약입니다. [1, 2]"],
            "company_business_model": ["후속 검증용 비즈니스 모델입니다. [2]"],
            "industry_competition": ["후속 검증용 산업 분석입니다. [1]"],
            "results_financial_condition": ["후속 검증용 재무 분석입니다. [1]"],
            "valuation": ["후속 검증용 가치 평가입니다. [1, 2]"],
            "price_technical_analysis": ["후속 검증용 주가 분석입니다. [1]"],
            "catalysts_and_risks": ["후속 검증용 촉매 및 위험입니다. [2]"],
            "monitoring_indicators": ["후속 검증용 모니터링 지표입니다. [1]"],
        },
        "citations": [
            "[2]", "[1, 2]", "[2]", "[1]", "[1]", "[1, 2]", "[1]", "[2]", "[1]", "[1]", "[2]",
        ],
        "include_context": True,
        "page_count": None,
        "pdf_name": "format-c-report.pdf",
    },
)
ALL_PDF_HEADINGS = frozenset(
    heading
    for case in REPORT_CASES
    for heading in case["pdf_sections"]
)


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
        "docs/report-contract-v1.md",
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
    source_path = str(source.resolve()).encode()
    for relative in ("README.md", "docs/report-contract-v1.md"):
        if source_path in (source / relative).read_bytes():
            raise AssertionError(f"{relative} contains the source checkout absolute path")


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
        validate_source_path(source, relative)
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


def save_pdf_preferences(page: Page, *, include_context: bool) -> None:
    if not page.locator("#settings-dialog").is_visible():
        page.locator("#open-settings").click()
    page.locator("#pdf-cover").set_checked(include_context)
    page.locator("#pdf-scope").set_checked(include_context)
    with page.expect_response("**/api/settings/pdf") as response_info:
        page.locator("#pdf-form button[type=submit]").click()
    if response_info.value.status != 200:
        raise AssertionError("PDF preferences were not saved")


def configure_settings(page: Page) -> None:
    page.goto(BASE_URL, wait_until="domcontentloaded")
    page.locator("#settings-dialog").wait_for(state="visible")

    page.locator("#tauric-key").fill(SENTINEL)
    page.locator("#tauric-form button[type=submit]").click()
    page.get_by_text("Tauric 연결을 확인했습니다.", exact=True).wait_for()

    for model in ("openai.gpt-5", "openai.gpt-5-mini"):
        page.locator("#settings-model").select_option(model)
        page.locator("#model-key").fill(SENTINEL)
        with page.expect_response("**/api/settings/model") as response_info:
            page.locator("#model-form button[type=submit]").click()
        if response_info.value.status != 200:
            raise AssertionError(f"model profile was not verified: {model}")
        page.get_by_text("Bedrock 모델 연결을 확인했습니다.", exact=True).wait_for()

    save_pdf_preferences(page, include_context=False)
    page.get_by_label("설정 닫기").click()
    expected_models = ["openai.gpt-5", "openai.gpt-5-mini"]
    if page.locator("#model-select option").all_text_contents() != expected_models:
        raise AssertionError("verified model profiles were not exposed as model IDs")
    page.locator("#model-select").select_option(VERIFIED_MODEL)


def expected_source_lines(turn: str) -> list[str]:
    if turn == "followup":
        return [
            "[1] 자료: NVDA 후속 시장 자료 · 대상: NVDA-US-FOLLOWUP · 도구: price_history · 원문: self-test-followup-market · 기준일: 2026-01-03",
            "[2] 자료: NVIDIA 후속 공시 · 대상: NVIDIA-FILING-FOLLOWUP · 도구: filings · 원문: self-test-followup-filing · 기준일: 2026-01-03",
        ]
    return [
        "[1] 자료: NVDA 시장 자료 · 대상: NVDA-US · 도구: price_history · 원문: self-test-market · 기준일: 2026-01-02",
        "[2] 자료: NVIDIA 공시 · 대상: NVIDIA-FILING · 도구: filings · 원문: self-test-filing · 기준일: 2026-01-02",
    ]


def assert_browser_report(page: Page, case: dict[str, Any], turn: str) -> list[str]:
    completion = case[f"{turn}_completion"]
    page.get_by_text(completion, exact=True).wait_for()
    if page.locator("#report-title").text_content() != case["title"]:
        raise AssertionError(f"wrong report title for {case['analysis_type']}")
    actual_sections = page.locator("#report-body [data-section]").evaluate_all(
        "nodes => nodes.map(node => node.dataset.section)"
    )
    if actual_sections != case["browser_sections"]:
        raise AssertionError(f"wrong browser section order for {case['analysis_type']}: {actual_sections}")
    metadata = {
        "company": page.locator("#report-company").text_content(),
        "ticker": page.locator("#report-ticker").text_content(),
        "date": page.locator("#report-date").text_content(),
        "model": page.locator("#report-model").text_content(),
    }
    report_date = "2026-01-03" if turn == "followup" else "2026-01-02"
    expected_metadata = {
        "company": "NVIDIA [2]",
        "ticker": "NVDA",
        "date": report_date,
        "model": VERIFIED_MODEL,
    }
    if metadata != expected_metadata:
        raise AssertionError(f"wrong report metadata: {metadata}")
    metadata_text = page.locator("#report-metadata").text_content() or ""
    metadata_positions = [metadata_text.index(value) for value in expected_metadata.values()]
    if metadata_positions != sorted(metadata_positions):
        raise AssertionError(f"wrong browser metadata order for {case['analysis_type']}")
    report_text = page.locator("#report-body").text_content() or ""
    expected_sources = expected_source_lines(turn)
    actual_sources = page.locator("#source-list li").all_text_contents()
    if actual_sources != expected_sources:
        raise AssertionError(f"wrong browser source order or provenance: {actual_sources}")
    section_expectations = {
        **case[f"{turn}_sections"],
        "sources": expected_sources,
    }
    if "metadata" in case["browser_sections"]:
        section_expectations["metadata"] = ["NVIDIA [2]", "NVDA", report_date, VERIFIED_MODEL]
    section_texts = {
        name: page.locator(f"#report-body [data-section='{name}']").text_content() or ""
        for name in case["browser_sections"]
    }
    for owner, expected_values in section_expectations.items():
        for expected in expected_values:
            if expected not in section_texts[owner]:
                raise AssertionError(f"browser section {owner} is missing: {expected}")
            if expected in case[f"{turn}_content"] or expected in expected_sources:
                foreign = [name for name, value in section_texts.items() if name != owner and expected in value]
                if foreign:
                    raise AssertionError(f"browser content for {owner} appeared in {foreign}: {expected}")
    if turn == "followup" and any(previous in report_text for previous in ("self-test-market", "self-test-filing")):
        raise AssertionError("follow-up browser report retained prior source provenance")
    if "[e1]" in report_text or "[e2]" in report_text:
        raise AssertionError("browser contains a raw evidence id")
    citations = CITATION.findall(report_text)
    if citations != case["citations"]:
        raise AssertionError(f"wrong browser citation mapping for {case['analysis_type']}: {citations}")
    return citations


def pdf_section_blocks(text: str, expected: list[str]) -> dict[str, str]:
    lines = text.splitlines()
    heading_lines = [
        (index, line.strip())
        for index, line in enumerate(lines)
        if line.strip() in ALL_PDF_HEADINGS
    ]
    actual = [heading for _index, heading in heading_lines]
    if actual != expected:
        raise AssertionError(f"wrong PDF section order or multiplicity: {actual}")
    blocks: dict[str, str] = {}
    for position, (line_index, heading) in enumerate(heading_lines):
        next_index = heading_lines[position + 1][0] if position + 1 < len(heading_lines) else len(lines)
        blocks[heading] = "\n".join(lines[line_index + 1 : next_index])
    return blocks


def assert_pdf_heading_sequence(text: str, expected: list[str]) -> None:
    pdf_section_blocks(text, expected)


def assert_pdf_section_content(
    text: str,
    expected_headings: list[str],
    expected_by_heading: dict[str, list[str]],
) -> None:
    blocks = pdf_section_blocks(text, expected_headings)
    for owner, expected_values in expected_by_heading.items():
        for expected in expected_values:
            if expected not in blocks[owner]:
                raise AssertionError(f"PDF section {owner} is missing: {expected}")
            foreign = [heading for heading, body in blocks.items() if heading != owner and expected in body]
            if foreign:
                raise AssertionError(f"PDF content for {owner} appeared in {foreign}: {expected}")


def assert_pdf_report(pdf_path: Path, case: dict[str, Any], browser_citations: list[str]) -> None:
    reader = PdfReader(str(pdf_path))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    if case["page_count"] is not None and len(reader.pages) != case["page_count"]:
        raise AssertionError(f"format A report is not one page: {len(reader.pages)}")
    expected_sources = expected_source_lines("followup")
    body_sections = [
        section for section in case["browser_sections"] if section not in {"metadata", "sources"}
    ]
    expected_by_heading = {
        heading: case["followup_sections"][section]
        for heading, section in zip(case["pdf_sections"][:-1], body_sections)
    }
    expected_by_heading["Sources"] = expected_sources
    assert_pdf_section_content(text, case["pdf_sections"], expected_by_heading)
    first_section_position = text.index(case["pdf_sections"][0])
    metadata_lines = (
        "NVIDIA [2] · NVDA",
        "기준일 2026-01-03",
        f"검증 모델 {VERIFIED_MODEL}",
    )
    metadata_positions = [text.index(value) for value in metadata_lines]
    if metadata_positions != sorted(metadata_positions) or metadata_positions[-1] > first_section_position:
        raise AssertionError(f"wrong PDF metadata order for {case['analysis_type']}")
    for expected in ("NVIDIA [2]", "NVDA", "2026-01-03", VERIFIED_MODEL, *case["followup_content"]):
        if expected not in text:
            raise AssertionError(f"PDF report is missing: {expected}")
    expected_sources = tuple(expected_source_lines("followup"))
    source_positions = [text.index(source) for source in expected_sources]
    if source_positions != sorted(source_positions):
        raise AssertionError("wrong PDF source order or provenance")
    if any(previous in text for previous in ("self-test-market", "self-test-filing")):
        raise AssertionError("follow-up PDF retained prior source provenance")
    if "[e1]" in text or "[e2]" in text:
        raise AssertionError("PDF contains a raw evidence id")
    pdf_citations = CITATION.findall(text)
    if pdf_citations != browser_citations:
        raise AssertionError(
            f"browser/PDF citations differ for {case['analysis_type']}: "
            f"browser={browser_citations} pdf={pdf_citations}"
        )
    for previous in case["initial_content"]:
        if previous.startswith("초기") and previous in text:
            raise AssertionError(f"follow-up PDF retained prior report content: {previous}")
    if case["include_context"]:
        if case["followup"] not in text or case["revision"] in text or case["question"] in text:
            raise AssertionError("follow-up PDF contains mixed turn state")
    elif "승인된 조사 범위" in text:
        raise AssertionError("format A PDF ignored the disabled scope preference")


def drive_report(page: Page, case: dict[str, Any], pdf_path: Path) -> None:
    page.locator("#model-select").select_option(VERIFIED_MODEL)
    page.locator(f"input[name='analysis-type'][value='{case['analysis_type']}']").check()
    page.locator("#question").fill(case["question"])
    page.locator("#research-form button[type=submit]").click()
    page.get_by_text(f"질문 범위: {case['question']}", exact=True).wait_for()

    page.locator("#revision").fill(case["revision"])
    page.locator("#revision-form button[type=submit]").click()
    page.get_by_text("핵심 위험 요인 검토", exact=True).wait_for()
    page.locator("#approve-plan").click()
    assert_browser_report(page, case, "initial")

    page.locator("#followup").fill(case["followup"])
    page.locator("#followup-form button").click()
    page.get_by_text(f"질문 범위: {case['followup']}", exact=True).wait_for()
    if page.locator("#progress-list li").count() != 0:
        raise AssertionError("follow-up retained prior turn progress")
    if page.locator("#report-sections").text_content() or page.locator("#source-list li").count() != 0:
        raise AssertionError("follow-up retained the prior report or sources")
    if not page.locator("#pdf-button").is_disabled():
        raise AssertionError("follow-up retained the prior PDF state")

    page.locator("#approve-plan").click()
    browser_citations = assert_browser_report(page, case, "followup")
    if page.locator("#progress-list li").count() != 3:
        raise AssertionError("follow-up progress contains mixed turn entries")
    if page.locator("#progress-list li[data-status='done']").count() != 3:
        raise AssertionError("follow-up activity did not settle")
    if page.locator("#progress-plan-list li[data-status='done']").count() != 2:
        raise AssertionError("follow-up approved plan did not settle")
    with page.expect_download() as download_info:
        page.locator("#pdf-button").click()
    download_info.value.save_as(pdf_path)
    assert_pdf_report(pdf_path, case, browser_citations)


def configure_and_drive_ui(output_dir: Path) -> dict[str, str]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()
        configure_settings(page)

        format_a, format_c = REPORT_CASES
        drive_report(page, format_a, output_dir / format_a["pdf_name"])
        page.locator("#new-research").click()
        page.locator("#research-view").wait_for(state="visible")
        save_pdf_preferences(page, include_context=True)
        page.get_by_label("설정 닫기").click()
        drive_report(page, format_c, output_dir / format_c["pdf_name"])

        storage = page.evaluate("() => ({local: localStorage.length, session: sessionStorage.length})")
        if storage != {"local": 0, "session": 0}:
            raise AssertionError("browser storage is not empty")
        cookies = context.cookies()
        session = next((cookie for cookie in cookies if cookie["name"] == "tradingagents_web_session"), None)
        if not session or not session["httpOnly"] or session["sameSite"] != "Strict":
            raise AssertionError("session cookie does not have the required protections")
        if SENTINEL in page.content():
            raise AssertionError("credential leaked into rendered HTML")
        browser.close()
    return {
        "format_a": "browser/PDF order, citations, Hangul and one-page body PASS",
        "format_c": "browser/PDF order, citations, Hangul and follow-up isolation PASS",
    }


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
        launcher = release / "start"
        if not os.access(launcher, os.X_OK) or not os.access(release / ENGINE, os.X_OK):
            raise AssertionError("release launcher or engine is not executable")
        environment = os.environ.copy()
        environment.update(
            HOME=str(clean_home),
            TRADINGAGENTS_WEB_HOME=str(state_home),
            TRADINGAGENTS_WEB_ENGINE_SELF_TEST="1",
            TRADINGAGENTS_WEB_NO_BROWSER="1",
            TRADINGAGENTS_WEB_OPEN_BROWSER="0",
            PYTHONUNBUFFERED="1",
        )
        started = subprocess.run(
            [str(launcher)],
            cwd=release,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=130,
        )
        if started.returncode != 0:
            raise AssertionError(f"background launcher failed: {started.stderr}")
        launcher_runtime = state_home / "launcher"
        process_state = launcher_runtime / "process.json"
        log_path = launcher_runtime / "tradingagents-web.log"
        try:
            wait_for_health()
            assert_loopback_listener()
            if stat.S_IMODE(process_state.stat().st_mode) != 0o600:
                raise AssertionError("launcher process state mode is not 0600")
            if stat.S_IMODE(log_path.stat().st_mode) != 0o600:
                raise AssertionError("launcher log mode is not 0600")
            duplicate = subprocess.run(
                [str(launcher)],
                cwd=release,
                env=environment,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
            if duplicate.returncode == 0 or "already running" not in duplicate.stderr:
                raise AssertionError("background launcher did not reject a duplicate start")
            report_evidence = configure_and_drive_ui(temporary)
            credentials = state_home / "credentials.json"
            if stat.S_IMODE(state_home.stat().st_mode) != 0o700:
                raise AssertionError("state directory mode is not 0700")
            if stat.S_IMODE(credentials.stat().st_mode) != 0o600:
                raise AssertionError("credential file mode is not 0600")
            locations = secret_locations([release, state_home, clean_home, log_path])
            if set(locations) != {credentials.resolve()}:
                raise AssertionError(f"sentinel credential leaked: {locations}")
        finally:
            stopped = subprocess.run(
                [str(launcher), "stop"],
                cwd=release,
                env=environment,
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            if stopped.returncode != 0:
                raise AssertionError(f"background launcher did not stop: {stopped.stderr}")
        deadline = time.monotonic() + 5
        while port_is_open() and time.monotonic() < deadline:
            time.sleep(0.1)
        if port_is_open():
            raise AssertionError("./start stop did not close port 8765")
        if process_state.exists():
            raise AssertionError("launcher process state remained after stop")
        print(f"zip path: {evidence['zip']}")
        print(f"zip size: {evidence['size']} bytes")
        print(f"zip sha256: {evidence['sha256']}")
        print(f"exact run command: cd {release} && ./start")
        print("source test result: fresh tracked copy install/compile/verification/release build PASS")
        print("archive test result: clean extraction, loopback/UI/PDF/security/shutdown checks PASS")
        print(f"supported target: {evidence['target']}")
        print(f"format A result: {report_evidence['format_a']}")
        print(f"format C result: {report_evidence['format_c']}")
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
