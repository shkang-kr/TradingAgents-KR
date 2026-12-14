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
        "generate_label": "리서치 보고서 생성",
        "dashboard_counts": ["4", "3", "3", "3", "1", "1"],
        "accepted_dashboard": [
            "후속 분석의 핵심 결론은 검증된 시장 자료와 공시 근거에 기반합니다. [e3, e4]",
            "후속 검증 지표: 100달러 [e3]",
            "후속 검증용 투자 의견입니다. [e3, e4]",
        ],
        "rejected": "매출은 900% 증가했습니다.",
        "unverified": ["공식 전망 자료를 확보하지 못했습니다."],
        "browser_sections": [
            "metadata", "one_line_summary", "key_metrics", "investment_thesis",
            "upside_factors", "key_risks", "unverified", "sources",
        ],
        "pdf_sections": [
            "핵심 요약", "핵심 지표", "투자 논지", "상승 요인", "핵심 위험",
            "확인되지 않은 항목", "Sources",
        ],
        "followup_content": [
            "후속 분석의 핵심 결론은 검증된 시장 자료와 공시 근거에 기반합니다. [1, 2]",
            "후속 검증 지표", "100달러 [1]", "후속 검증용 투자 의견입니다. [1, 2]",
        ],
        "followup_sections": {
            "핵심 요약": ["후속 분석의 핵심 결론은 검증된 시장 자료와 공시 근거에 기반합니다. [1, 2]"],
            "핵심 지표": ["후속 검증 지표", "100달러 [1]"],
            "투자 논지": ["후속 검증용 투자 의견입니다. [1, 2]"],
            "상승 요인": ["매출은 900% 증가했습니다.", "거부 사유:", "계약 검증기 / 근거 및 인용 평가"],
            "핵심 위험": ["이 섹션에 표시할 채택 또는 거부 항목이 없습니다."],
            "확인되지 않은 항목": [
                "공식 전망 자료를 확보하지 못했습니다.",
                "주장을 확인할 근거가 제공되지 않았습니다.",
                "계약 검증기 / 근거 및 인용 평가",
            ],
        },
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
        "generate_label": "종합 보고서 생성",
        "dashboard_counts": ["4", "3", "3", "8", "1", "2"],
        "accepted_dashboard": [
            "후속 분석의 핵심 결론은 검증된 시장 자료와 공시 근거에 기반합니다. [e3, e4]",
            "후속 검증용 요약입니다. [e3, e4]", "비즈니스 모델입니다. [e4]",
            "산업 분석입니다. [e3]", "재무 분석입니다. [e4]", "주가 분석입니다. [e3]",
            "촉매 및 위험입니다. [e4]", "모니터링 지표입니다. [e3]",
        ],
        "rejected": "영업이익은 900% 증가했습니다.",
        "unverified": ["경쟁사 전망은 추가 자료가 필요합니다.", "가치 평가 근거를 확보하지 못했습니다."],
        "browser_sections": [
            "executive_summary", "company_business_model", "industry_competition",
            "results_financial_condition", "valuation", "price_technical_analysis",
            "catalysts_and_risks", "monitoring_indicators", "unverified", "sources",
        ],
        "pdf_sections": [
            "핵심 요약", "기업과 사업 모델", "산업 및 경쟁 구도", "실적 및 재무 상태",
            "밸류에이션", "가격 및 기술적 분석", "촉매와 위험", "모니터링 지표",
            "확인되지 않은 항목", "Sources",
        ],
        "followup_content": [
            "후속 분석의 핵심 결론은 검증된 시장 자료와 공시 근거에 기반합니다. [1, 2]",
            "후속 검증용 요약입니다. [1, 2]", "비즈니스 모델입니다. [2]",
            "산업 분석입니다. [1]", "재무 분석입니다. [2]", "주가 분석입니다. [1]",
            "촉매 및 위험입니다. [2]", "모니터링 지표입니다. [1]",
        ],
        "followup_sections": {
            "핵심 요약": [
                "후속 분석의 핵심 결론은 검증된 시장 자료와 공시 근거에 기반합니다. [1, 2]",
                "후속 검증용 요약입니다. [1, 2]", "영업이익은 900% 증가했습니다.",
                "거부 사유:", "계약 검증기 / 근거 및 인용 평가",
            ],
            "기업과 사업 모델": ["비즈니스 모델입니다. [2]"],
            "산업 및 경쟁 구도": ["산업 분석입니다. [1]"],
            "실적 및 재무 상태": ["재무 분석입니다. [2]"],
            "밸류에이션": ["이 섹션에 표시할 채택 또는 거부 항목이 없습니다."],
            "가격 및 기술적 분석": ["주가 분석입니다. [1]"],
            "촉매와 위험": ["촉매 및 위험입니다. [2]"],
            "모니터링 지표": ["모니터링 지표입니다. [1]"],
            "확인되지 않은 항목": [
                "경쟁사 전망은 추가 자료가 필요합니다.", "가치 평가 근거를 확보하지 못했습니다.",
                "주장을 확인할 근거가 제공되지 않았습니다.",
                "계약 검증기 / 근거 및 인용 평가",
            ],
        },
        "include_context": True,
        "page_count": None,
        "pdf_name": "format-c-report.pdf",
    },
)
ALL_PDF_HEADINGS = frozenset(heading for case in REPORT_CASES for heading in case["pdf_sections"])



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


def wait_for_research_state(page: Page, research_id: str, expected: str, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = page.context.request.get(f"{BASE_URL}/api/research/{research_id}")
        if response.ok and response.json().get("state") == expected:
            return
        time.sleep(0.1)
    raise RuntimeError(f"research did not reach {expected}")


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
        "CHANGELOG.md",
        "CREDITS.md",
        "docs/releases/v1.0.0.md",
        "docs/releases/v1.0.1.md",
        "docs/releases/v1.0.2.md",
        "docs/report-contract-v1.md",
        "docs/report-contract-v2.md",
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
    for relative in ("README.md", "docs/report-contract-v1.md", "docs/report-contract-v2.md"):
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
    environment["PIP_CONFIG_FILE"] = os.devnull
    environment["npm_config_audit"] = "false"
    environment["PLAYWRIGHT_BROWSERS_PATH"] = str(destination / ".playwright")
    run_checked([sys.executable, "-m", "venv", ".runtime-venv"], cwd=destination, environment=environment)
    runtime_python = str(destination / ".runtime-venv" / "bin" / "python")
    run_checked(
        [runtime_python, "-m", "pip", "install", "-r", "requirements.lock"],
        cwd=destination,
        environment=environment,
    )
    run_checked([runtime_python, "-m", "pip", "check"], cwd=destination, environment=environment)
    closure_check = (
        "import importlib.metadata as m, pathlib; "
        "canon=lambda value: value.lower().replace('_','-'); "
        "locked={canon(line.split('==',1)[0]) for line in pathlib.Path('requirements.lock').read_text().splitlines() if '==' in line}; "
        "installed={canon(item.metadata['Name']) for item in m.distributions()}-{'pip','setuptools'}; "
        "assert installed == locked, (sorted(installed-locked), sorted(locked-installed))"
    )
    run_checked([runtime_python, "-c", closure_check], cwd=destination, environment=environment)
    shutil.rmtree(destination / ".runtime-venv")

    run_checked([sys.executable, "-m", "venv", ".venv"], cwd=destination, environment=environment)
    python = str(destination / ".venv" / "bin" / "python")
    run_checked(
        [python, "-m", "pip", "install", "-r", "requirements.lock", "-r", "requirements-dev.lock"],
        cwd=destination,
        environment=environment,
    )
    run_checked([python, "-m", "pip", "check"], cwd=destination, environment=environment)
    run_checked(
        ["npm", "--prefix", "engine", "ci", "--ignore-scripts", "--no-audit"],
        cwd=destination,
        environment=environment,
    )
    run_checked(
        ["npm", "--prefix", "engine", "ls", "cross-spawn", "--all"],
        cwd=destination,
        environment=environment,
    )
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
    archives = list((destination / "dist").glob("tradingagents-kr-web-*.zip"))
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


def assert_adjudication_dashboard(page: Page, case: dict[str, Any], turn: str) -> None:
    page.locator("#adjudication-title").wait_for(state="visible")
    if not page.locator("#report-panel").is_hidden() or not page.locator("#pdf-button").is_disabled():
        raise AssertionError("report or PDF became available before explicit generation")
    if page.locator("#generate-report").text_content() != case["generate_label"]:
        raise AssertionError("wrong report generation label")
    flow = page.locator(".adjudication-flow").text_content() or ""
    for expected in ("승인된 계획", "리서치 실행", "근거 평가", "보고서 준비", "→", "실패·제한·건너뜀", "평가 거부·확인되지 않음"):
        if expected not in flow:
            raise AssertionError(f"adjudication flow is missing: {expected}")

    cards = page.locator("#adjudication-cards button")
    labels = ["승인된 계획", "조사 완료", "조사 실패/제한/건너뜀", "평가 채택", "평가 거부", "확인되지 않음"]
    if cards.locator("span").all_text_contents() != labels:
        raise AssertionError("adjudication card labels changed")
    if cards.locator("strong").all_text_contents() != case["dashboard_counts"]:
        raise AssertionError(f"wrong adjudication counts for {case['analysis_type']}")

    turn_label = "후속" if turn == "followup" else "초기"
    accepted = [item.replace("후속", turn_label, 1) for item in case["accepted_dashboard"]]
    if turn == "initial":
        accepted = [item.replace("e3", "e1").replace("e4", "e2") for item in accepted]
    expected_items = (
        ["시장 자료 수집", "공시와 재무 검토", "가치 평가", "보고서 구성"],
        ["시장 자료 수집", "공시와 재무 검토", "보고서 구성"],
        ["시장 자료 수집", "공시와 재무 검토", "가치 평가"],
        accepted,
        [case["rejected"]],
        case["unverified"],
    )
    for index, expected in enumerate(expected_items):
        card = cards.nth(index)
        card.focus()
        if index == 0:
            page.keyboard.press("Enter")
        else:
            card.click()
        dialog = page.locator("#adjudication-dialog")
        dialog.wait_for(state="visible")
        actual = page.locator("#adjudication-list h3").all_text_contents()
        if actual != expected:
            raise AssertionError(f"wrong adjudication list for {labels[index]}: {actual}")
        rows = page.locator("#adjudication-list li")
        for row_index in range(rows.count()):
            details = rows.nth(row_index).text_content() or ""
            for field in ("상태", "사유", "계획 단계", "평가 주체/단계", "출처"):
                if field not in details:
                    raise AssertionError(f"adjudication item omitted {field}")
        page.keyboard.press("Escape")
        if not card.evaluate("node => document.activeElement === node"):
            raise AssertionError("adjudication dialog did not restore card focus")


def assert_browser_report(page: Page, case: dict[str, Any], turn: str) -> list[str]:
    page.locator("#report-panel").wait_for(state="visible")
    if page.locator("#adjudication-panel").is_visible():
        raise AssertionError("dashboard remained visible after report generation")
    if page.locator("#report-title").text_content() != case["title"]:
        raise AssertionError(f"wrong report title for {case['analysis_type']}")
    actual_sections = page.locator("#report-body [data-section]").evaluate_all(
        "nodes => nodes.map(node => node.dataset.section)"
    )
    if actual_sections != case["browser_sections"]:
        raise AssertionError(f"wrong browser section order for {case['analysis_type']}: {actual_sections}")
    report_date = "2026-01-03" if turn == "followup" else "2026-01-02"
    expected_metadata = {
        "company": "NVIDIA [2]",
        "ticker": "NVDA",
        "date": report_date,
        "model": VERIFIED_MODEL,
    }
    metadata = {
        "company": page.locator("#report-company").text_content(),
        "ticker": page.locator("#report-ticker").text_content(),
        "date": page.locator("#report-date").text_content(),
        "model": page.locator("#report-model").text_content(),
    }
    if metadata != expected_metadata:
        raise AssertionError(f"wrong report metadata: {metadata}")
    metadata_text = page.locator("#report-metadata").text_content() or ""
    positions = [metadata_text.index(value) for value in expected_metadata.values()]
    if positions != sorted(positions):
        raise AssertionError("wrong browser metadata order")

    report_text = page.locator("#report-body").text_content() or ""
    expected_sources = expected_source_lines(turn)
    if page.locator("#source-list li").all_text_contents() != expected_sources:
        raise AssertionError("wrong browser source order or provenance")
    turn_label = "후속" if turn == "followup" else "초기"
    for expected in [item.replace("후속", turn_label, 1) for item in case["followup_content"]]:
        if expected not in report_text:
            raise AssertionError(f"browser report is missing accepted claim: {expected}")
    if report_text.count(case["rejected"]) != 2:
        raise AssertionError("rejected claim was lost or duplicated outside its visible text and popover original")
    for expected in case["unverified"]:
        if report_text.count(expected) != 1:
            raise AssertionError(f"unverified claim was not consolidated once: {expected}")
    if "수치 주장을 뒷받침하는 출처를 확인할 수 없어 평가에서 제외했습니다." not in report_text:
        raise AssertionError("rejected finding reason is missing")
    if "주장을 확인할 근거가 제공되지 않았습니다." not in report_text:
        raise AssertionError("unverified finding reason is missing")
    if "계약 검증기" not in report_text or "근거 및 인용 평가" not in report_text:
        raise AssertionError("finding evaluator details are missing")

    rejected = page.locator(".rejected-trigger").first
    if rejected.evaluate("node => getComputedStyle(node).textDecorationLine") != "line-through":
        raise AssertionError("rejected finding is not struck through")
    rejected.hover()
    if not page.locator(".rejection-popover").first.is_visible():
        raise AssertionError("rejection detail is not available on hover")
    rejected.focus()
    if not page.locator(".rejection-popover").first.is_visible():
        raise AssertionError("rejection detail is not available on keyboard focus")
    rejected.click()
    if rejected.get_attribute("aria-expanded") != "true":
        raise AssertionError("rejection detail is not available on touch-style click")
    rejected.press("Escape")
    if rejected.get_attribute("aria-expanded") != "false":
        raise AssertionError("rejection detail did not close with Escape")
    if "[e1]" in report_text or "[e2]" in report_text or "[e3]" in report_text or "[e4]" in report_text:
        raise AssertionError("browser contains a raw evidence id")
    if turn == "followup" and any(previous in report_text for previous in ("self-test-market", "self-test-filing")):
        raise AssertionError("follow-up browser report retained prior source provenance")
    return CITATION.findall(report_text)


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
    expected_owners: dict[str, set[str]] = {}
    for owner, expected_values in expected_by_heading.items():
        for expected in expected_values:
            expected_owners.setdefault(expected, set()).add(owner)
    for owner, expected_values in expected_by_heading.items():
        for expected in expected_values:
            if expected not in blocks[owner]:
                raise AssertionError(f"PDF section {owner} is missing: {expected}")
            foreign = [
                heading
                for heading, body in blocks.items()
                if heading not in expected_owners[expected] and expected in body
            ]
            if foreign:
                raise AssertionError(f"PDF content for {owner} appeared in {foreign}: {expected}")


def assert_pdf_report(pdf_path: Path, case: dict[str, Any], browser_citations: list[str]) -> None:
    reader = PdfReader(str(pdf_path))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    if case["page_count"] is not None and len(reader.pages) != case["page_count"]:
        raise AssertionError(f"format A report is not one page: {len(reader.pages)}")
    expected_sources = expected_source_lines("followup")
    expected_by_heading = {**case["followup_sections"], "Sources": expected_sources}
    assert_pdf_section_content(text, case["pdf_sections"], expected_by_heading)
    first_section_position = text.index(case["pdf_sections"][0])
    metadata_lines = ("NVIDIA [2] · NVDA", "기준일 2026-01-03", f"검증 모델 {VERIFIED_MODEL}")
    metadata_positions = [text.index(value) for value in metadata_lines]
    if metadata_positions != sorted(metadata_positions) or metadata_positions[-1] > first_section_position:
        raise AssertionError(f"wrong PDF metadata order for {case['analysis_type']}")
    for expected in case["followup_content"]:
        if expected not in text:
            raise AssertionError(f"PDF report is missing accepted claim: {expected}")
    if text.count(case["rejected"]) != 1:
        raise AssertionError("PDF did not preserve the rejected original exactly once")
    for expected in case["unverified"]:
        if text.count(expected) != 1:
            raise AssertionError(f"PDF did not consolidate unverified claim once: {expected}")
    for expected in (
        "거부 사유:",
        "수치 주장을 뒷받침하는 출처를 확인할 수 없어 평가에서 제외했습니다.",
        "계약 검증기 / 근거 및 인용 평가",
        "주장을 확인할 근거가 제공되지 않았습니다.",
    ):
        if expected not in text:
            raise AssertionError(f"PDF rejection/unverified representation is missing: {expected}")
    source_positions = [text.index(source) for source in expected_sources]
    if source_positions != sorted(source_positions):
        raise AssertionError("wrong PDF source order or provenance")
    if any(raw in text for raw in ("[e1]", "[e2]", "[e3]", "[e4]")):
        raise AssertionError("PDF contains a raw evidence id")
    if any(previous in text for previous in ("self-test-market", "self-test-filing", "초기 분석", "초기 검증")):
        raise AssertionError("follow-up PDF retained prior turn content or provenance")
    pdf_citations = CITATION.findall(text)
    if set(pdf_citations) != set(browser_citations) or not {"[1]", "[2]"}.issubset(set(pdf_citations)):
        raise AssertionError(
            f"browser/PDF citation mapping differs for {case['analysis_type']}: "
            f"browser={browser_citations} pdf={pdf_citations}"
        )
    if case["include_context"]:
        if case["followup"] not in text or case["revision"] in text or case["question"] in text:
            raise AssertionError("follow-up PDF contains mixed turn state")
    elif "승인된 조사 범위" in text:
        raise AssertionError("format A PDF ignored the disabled scope preference")


def drive_report(page: Page, case: dict[str, Any], pdf_path: Path) -> None:
    page.locator("#model-select").select_option(VERIFIED_MODEL)
    page.locator(f"input[name='analysis-type'][value='{case['analysis_type']}']").check()
    page.locator("#question").fill(case["question"])
    with page.expect_response(
        lambda response: response.url == f"{BASE_URL}/api/research" and response.request.method == "POST"
    ) as response_info:
        page.locator("#research-form button[type=submit]").click()
    research_id = response_info.value.json()["research_id"]
    wait_for_research_state(page, research_id, "awaiting_approval")
    page.locator("#plan-list li").first.wait_for()

    page.locator("#revision").fill(case["revision"])
    with page.expect_response("**/api/research/*/revise"):
        page.locator("#revision-form button[type=submit]").click()
    wait_for_research_state(page, research_id, "awaiting_approval")
    page.locator("#approve-plan").click()
    assert_adjudication_dashboard(page, case, "initial")
    page.get_by_role("button", name=case["generate_label"], exact=True).click()
    assert_browser_report(page, case, "initial")

    page.locator("#followup").fill(case["followup"])
    with page.expect_response("**/api/research/*/follow-up"):
        page.locator("#followup-form button").click()
    wait_for_research_state(page, research_id, "awaiting_approval")
    page.locator("#plan-list li").first.wait_for()
    if page.locator("#progress-list li").count() != 0:
        raise AssertionError("follow-up retained prior turn progress")
    if page.locator("#report-sections").text_content() or page.locator("#source-list li").count() != 0:
        raise AssertionError("follow-up retained the prior report or sources")
    if not page.locator("#pdf-button").is_disabled() or page.locator("#adjudication-panel").is_visible():
        raise AssertionError("follow-up retained the prior report gate state")

    page.locator("#approve-plan").click()
    assert_adjudication_dashboard(page, case, "followup")
    page.get_by_role("button", name=case["generate_label"], exact=True).click()
    browser_citations = assert_browser_report(page, case, "followup")
    if page.locator("#progress-list li").count() != 5:
        raise AssertionError("follow-up progress contains mixed turn entries")
    if page.locator("#progress-list li[data-status='done']").count() != 3:
        raise AssertionError("follow-up activity did not settle")
    if page.locator("#progress-plan-list li[data-status='done']").count() != 3:
        raise AssertionError("follow-up approved plan completion count is wrong")
    if page.locator("#progress-plan-list li[data-status='skipped']").count() != 1:
        raise AssertionError("follow-up skipped plan outcome is missing")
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
        "format_a": "dashboard gate, mixed findings, browser/PDF parity, Hangul and one-page body PASS",
        "format_c": "dashboard gate, mixed findings, browser/PDF parity and follow-up isolation PASS",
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
        subprocess.run([sys.executable, "-m", "venv", str(release / ".venv")], check=True)
        if not os.access(launcher, os.X_OK) or not os.access(release / ENGINE, os.X_OK):
            raise AssertionError("release launcher or engine is not executable")
        hostile_bin = temporary / "hostile-bin"
        hostile_bin.mkdir()
        hostile_markers: list[Path] = []
        for name in ("dirname", "uname", "sleep", "open", "ps", "python3.11", "python3"):
            marker = hostile_bin / f"{name}-called"
            hostile_markers.append(marker)
            command = hostile_bin / name
            command.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 99\n", encoding="utf-8")
            command.chmod(0o755)
        environment = os.environ.copy()
        environment.update(
            HOME=str(clean_home),
            PATH=f"{hostile_bin}{os.pathsep}{environment['PATH']}",
            HTTPS_PROXY="http://proxy.invalid",
            PIP_INDEX_URL="https://packages.invalid",
            PYTHONHOME="/tmp/hostile-python-home",
            PYTHONPATH="/tmp/hostile-python-path",
            TRADINGAGENTS_WEB_HOME=str(state_home),
            TRADINGAGENTS_WEB_ENGINE_SELF_TEST="1",
            TRADINGAGENTS_WEB_TEST_ALLOW_ENDPOINT="1",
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
            if (state_home / "credentials.json").exists():
                raise AssertionError("normal packaged launch honored a test-only credential bypass")
            called = [marker.name for marker in hostile_markers if marker.exists()]
            if called:
                raise AssertionError(f"packaged launch resolved commands through hostile PATH: {called}")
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

        harness_log = temporary / "release-test-harness.log"
        harness_environment = {
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": str(clean_home),
            "TMPDIR": str(temporary),
            "LANG": os.environ.get("LANG", "C"),
            "TRADINGAGENTS_WEB_HOME": str(state_home),
            "TRADINGAGENTS_RELEASE_ROOT": str(release),
            "PYTHONUNBUFFERED": "1",
        }
        with harness_log.open("wb") as output:
            harness = subprocess.Popen(
                [str(release / ".venv" / "bin" / "python"), str(clean_source / "tests" / "release_test_harness.py")],
                cwd=release,
                env=harness_environment,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
            )
            try:
                wait_for_health()
                assert_loopback_listener()
                report_evidence = configure_and_drive_ui(temporary)
                credentials = state_home / "credentials.json"
                if stat.S_IMODE(state_home.stat().st_mode) != 0o700:
                    raise AssertionError("state directory mode is not 0700")
                if stat.S_IMODE(credentials.stat().st_mode) != 0o600:
                    raise AssertionError("credential file mode is not 0600")
                locations = secret_locations([release, state_home, clean_home, log_path, harness_log])
                if set(locations) != {credentials.resolve()}:
                    raise AssertionError(f"sentinel credential leaked: {locations}")
            finally:
                harness.terminate()
                try:
                    harness.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    harness.kill()
                    harness.wait(timeout=5)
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
