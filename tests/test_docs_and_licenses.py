# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from tradingagents_web.report_contract import validate_structured_report

ROOT = Path(__file__).resolve().parents[1]


def test_license_pairs_and_attribution_are_complete() -> None:
    apache = (ROOT / "LICENSE").read_text()
    upstream = (ROOT / "THIRD_PARTY_LICENSES" / "TradingAgents-LICENSE").read_text()
    font_license = (ROOT / "THIRD_PARTY_LICENSES" / "NanumGothic-OFL.txt").read_text()
    bundled_font_license = (ROOT / "app" / "tradingagents_web" / "assets" / "fonts" / "OFL.txt").read_text()
    notice = (ROOT / "NOTICE").read_text()

    assert "Apache License" in apache and "Version 2.0" in apache
    assert upstream == apache
    assert font_license == bundled_font_license
    assert "SIL OPEN FONT LICENSE Version 1.1" in font_license
    assert "TradingAgents v1.0.2" in notice
    assert "Nanum Gothic" in notice
    expected_modified = {
        "engine/vendor/tradingagents/src/agents/prompts.ts",
        "engine/vendor/tradingagents/src/cli/transcript-state.ts",
        "engine/vendor/tradingagents/src/contracts/citations.ts",
        "engine/vendor/tradingagents/src/config/credentials.ts",
        "engine/vendor/tradingagents/src/config/settings.ts",
        "engine/vendor/tradingagents/src/engine/engine.ts",
        "engine/vendor/tradingagents/src/engine/factory.ts",
        "engine/vendor/tradingagents/src/models/openai-compatible.ts",
        "engine/vendor/tradingagents/src/models/providers.ts",
        "engine/vendor/tradingagents/src/tools/evidence-store.ts",
    }
    listed_modified = {
        line.removeprefix("- ")
        for line in notice.splitlines()
        if line.startswith("- engine/vendor/tradingagents/")
    }
    assert listed_modified == expected_modified
    for relative in listed_modified:
        derived = (ROOT / relative).read_text()
        assert "Modified by TradingAgents Web contributors" in derived
        assert "Copyright 2026 Tauric Research" in derived
        assert "SPDX-License-Identifier: Apache-2.0" in derived

    runtime = json.loads((ROOT / "THIRD_PARTY_LICENSES" / "runtime-packages.json").read_text())
    assert runtime["bun"] == "1.4.5"
    assert len(runtime["packages"]) == 25
    assert {package["license"] for package in runtime["packages"]} == {
        "Apache-2.0",
        "BSD-3-Clause",
        "ISC",
        "MIT",
    }
    for package in runtime["packages"]:
        license_path = ROOT / "THIRD_PARTY_LICENSES" / package["license_file"]
        assert license_path.is_file() and license_path.stat().st_size > 100
        assert package["source"].startswith("https://github.com/")
    bun_license = (ROOT / "THIRD_PARTY_LICENSES" / "Bun-1.4.5-LICENSE.md").read_bytes()
    assert hashlib.sha256(bun_license).hexdigest() == "362fe32c954ec829240bd7429c53d705eef08c6bfa45ffc2d02005f857cba4dd"

    expected = {
        "NanumGothic-Regular.ttf": "76f45ef4a6bcff344c837c95a7dcc26e017e38b5846d5ae0cdcb5b86be2e2d31",
        "NanumGothic-Bold.ttf": "f96298f9fb18e364d2370f4c3ce948ac67a2b61af992d7234bc15c42b033c674",
    }
    for name, checksum in expected.items():
        contents = (ROOT / "app" / "tradingagents_web" / "assets" / "fonts" / name).read_bytes()
        assert hashlib.sha256(contents).hexdigest() == checksum


def test_beginner_korean_readme_covers_release_operation_and_privacy() -> None:
    readme = (ROOT / "README.md").read_text()
    required = (
        "GitHub Release 압축 파일",
        "Python 설치 또는 업그레이드",
        "./start",
        "./start stop",
        "./start.sh",
        "start.command",
        "Tauric API Key",
        "Amazon Bedrock API Key",
        "중지, 다시 시작, 업데이트, 제거",
        "보안과 개인정보 보호",
        "체크섬 확인",
        "문제 해결",
        "소스에서 개발 및 재빌드",
        "Node.js 22",
        "127.0.0.1:8765",
        "GitHub Pages는 이 애플리케이션의 런타임이 아닙니다",
        "macOS Apple Silicon",
        "향후 지원 계획",
        "리포트 만들기",
        "종합 분석",
        "형식 A",
        "형식 C",
        "확인할 수 없습니다.",
        "구조화 보고서 계약 v1",
        "최근 20개",
        "sessions",
        "비정상 종료로 남은 세션",
        "Bun 1.4.5",
    )
    for phrase in required:
        assert phrase in readme
    assert "Python **3.11**" in readme
    assert "Python **3.11, 3.12, 3.13**" not in readme


def test_report_contract_v1_documents_exact_formats_fields_and_provenance() -> None:
    contract = (ROOT / "docs" / "report-contract-v1.md").read_text()
    required = (
        "schema_version: 1",
        "`report` | 리포트 만들기 | 형식 A",
        "`comprehensive` | 종합 분석 | 형식 C",
        "형식 B는 지원하지 않습니다",
        "`company`",
        "`ticker`",
        "`report_date`",
        "`verified_model`",
        "`null` 또는 빈 문자열",
        "확인할 수 없습니다.",
        "`[e1]`",
        "`[1]`",
        "source provenance",
        "`turn.completed`",
        "`usage`",
        "`durationMs`",
        "생략은 빈 배열과 같습니다",
        "`textContent`",
        "HTML 이스케이프",
        "후속 질문을 시작하면",
    )
    for phrase in required:
        assert phrase in contract

    format_a = [
        "`key_metrics`",
        "`investment_thesis`",
        "`upside_factors`",
        "`key_risks`",
    ]
    format_c = [
        "`executive_summary`",
        "`company_business_model`",
        "`industry_competition`",
        "`results_financial_condition`",
        "`valuation`",
        "`price_technical_analysis`",
        "`catalysts_and_risks`",
        "`monitoring_indicators`",
    ]
    a_text = contract[contract.index("## 형식 A"):contract.index("## 형식 C")]
    c_text = contract[contract.index("## 형식 C"):contract.index("## 확인 불가 값")]
    assert [a_text.index(field) for field in format_a] == sorted(a_text.index(field) for field in format_a)
    assert [c_text.index(field) for field in format_c] == sorted(c_text.index(field) for field in format_c)
    assert "`sources`는 `report.sections`의 필드가 아닙니다" in a_text
    assert "이벤트 최상위의 `sources`" in c_text

    match = re.search(r"```json\n(.*?)\n```", contract, re.DOTALL)
    assert match is not None
    envelope = json.loads(match.group(1))
    event = envelope["event"]
    validated = validate_structured_report(
        event["report"],
        sources=event["sources"],
        analysis_type="report",
        verified_model="openai.gpt-5",
    )
    assert validated["format"] == "A"


def test_publishable_text_has_no_machine_specific_path() -> None:
    excluded = {
        ".agents",
        ".git",
        ".venv",
        ".ruff_cache",
        "node_modules",
        "dist",
        "dist-bin",
        "__pycache__",
        ".pytest_cache",
    }
    for path in ROOT.rglob("*"):
        if not path.is_file() or any(part in excluded for part in path.parts):
            continue
        if path.suffix.lower() in {".ttf", ".png", ".zip", ".pyc"}:
            continue
        text = path.read_text(errors="ignore")
        local_home = "/" + "Users" + "/" + "kangsh"
        assert local_home not in text, path
