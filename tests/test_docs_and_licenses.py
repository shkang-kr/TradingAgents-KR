# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from tradingagents_web.report_contract import validate_structured_report

ROOT = Path(__file__).resolve().parents[1]


def git_blob_sha(payload: bytes) -> str:
    return hashlib.sha1(f"blob {len(payload)}\0".encode() + payload).hexdigest()


def test_license_pairs_and_attribution_are_complete() -> None:
    apache = (ROOT / "LICENSE").read_text()
    third_party = ROOT / "THIRD_PARTY_LICENSES"
    upstream = (third_party / "TradingAgents-LICENSE").read_text()
    font_license = (third_party / "NanumGothic-OFL.txt").read_text()
    bundled_font_license = (ROOT / "app" / "tradingagents_web" / "assets" / "fonts" / "OFL.txt").read_text()
    notice = (ROOT / "NOTICE").read_text()
    readme = (ROOT / "README.md").read_text()
    third_party_readme = (third_party / "README.md").read_text()

    assert "Apache License" in apache and "Version 2.0" in apache
    assert upstream == apache
    assert font_license == bundled_font_license
    assert "SIL OPEN FONT LICENSE Version 1.1" in font_license
    for revision in (
        "647ae8b7dde9571767a466cae08fe4290ef58f22",
        "f151375bc429f185b7a0015346174935c895df95",
        "ce0aa456419800c29325516f984fc55a9a8f14dd",
        "b8e903b34b70bf39ed1dcb1cbdfd804b906da43d",
    ):
        assert revision in notice
        assert revision in readme
        assert revision in third_party_readme
    for phrase in (
        "Tauric Research",
        "Nanum Gothic",
        "Bun 1.4.5",
        "does not retain shared Git ancestry",
        "GitHub fork-account metadata",
        "Korean parent revision's Python runtime files",
    ):
        assert phrase in notice

    inherited = {
        "TradingAgents-KR-LICENSE": (
            "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4",
            "261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64",
        ),
        "TradingAgents-KR-NOTICE.md": (
            "c8f1847da75e2f1f9a1eef15bb5d70753f13edbc4cbbc5393a63b364c3e8c61c",
            "a53ba9376b596b95cd54cc7079409e438334218b",
        ),
        "TradingAgents-KR-CREDITS.md": (
            "810536d0f6466fdf2faa1cf085cae50d15e7ae0954fd5bac1569fb563c12c510",
            "3b680f8b34ca17d3f983748161ce7e5a4c13c69c",
        ),
    }
    for name, (sha256, blob) in inherited.items():
        payload = (third_party / name).read_bytes()
        assert hashlib.sha256(payload).hexdigest() == sha256
        assert git_blob_sha(payload) == blob
        assert name in notice
        assert name in third_party_readme
    assert (third_party / "TradingAgents-KR-LICENSE").read_text() == apache

    modified = {
        "engine/vendor/tradingagents/src/agents/loop.ts",
        "engine/vendor/tradingagents/src/agents/prompts.ts",
        "engine/vendor/tradingagents/src/cli/main.tsx",
        "engine/vendor/tradingagents/src/cli/subcommands.ts",
        "engine/vendor/tradingagents/src/cli/transcript-state.ts",
        "engine/vendor/tradingagents/src/config/credentials.ts",
        "engine/vendor/tradingagents/src/config/env.ts",
        "engine/vendor/tradingagents/src/config/settings.ts",
        "engine/vendor/tradingagents/src/contracts/citations.ts",
        "engine/vendor/tradingagents/src/contracts/events.ts",
        "engine/vendor/tradingagents/src/contracts/limits.ts",
        "engine/vendor/tradingagents/src/data/tauric/transport.ts",
        "engine/vendor/tradingagents/src/engine/delegation.ts",
        "engine/vendor/tradingagents/src/engine/engine.ts",
        "engine/vendor/tradingagents/src/engine/factory.ts",
        "engine/vendor/tradingagents/src/tools/evidence-store.ts",
        "engine/vendor/tradingagents/src/tools/tool.ts",
    }
    created = {
        f"engine/vendor/tradingagents/src/data/coordination/{name}.ts"
        for name in ("context", "coordinator", "identity", "index", "policies", "store", "types")
    }
    unchanged = {
        "engine/vendor/tradingagents/src/models/openai-compatible.ts",
        "engine/vendor/tradingagents/src/models/providers.ts",
    }
    for phrase in (
        "Fork-to-Web modifications",
        "loopback-only FastAPI",
        "verified GPT-5.x/6.x catalog",
        "OpenAI-compatible Responses flows",
        "structured A/C report contracts",
        "reproducible Apple Silicon packaging",
        '"Modified by TradingAgents Web contributors"',
    ):
        assert phrase in notice
    for relative in modified:
        source = (ROOT / relative).read_text()
        assert "Copyright 2026 Tauric Research" in source
        assert "Modified by TradingAgents Web contributors" in source
        assert "SPDX-License-Identifier: Apache-2.0" in source
    for relative in created:
        source = (ROOT / relative).read_text()
        assert source.startswith("// Copyright 2026 TradingAgents Web contributors\n// SPDX-License-Identifier: Apache-2.0\n")
        assert "Tauric Research" not in source
        assert "Modified by" not in source
    for relative in unchanged:
        source = (ROOT / relative).read_text()
        assert source.startswith("// Copyright 2026 Tauric Research\n// SPDX-License-Identifier: Apache-2.0\n")
        assert "Modified by TradingAgents Web contributors" not in source

    package = json.loads((ROOT / "engine" / "package.json").read_text())
    lock = json.loads((ROOT / "engine" / "package-lock.json").read_text())
    assert package["name"] == "tradingagents-kr-web-engine"
    assert package["version"] == "1.0.2" == (ROOT / "VERSION").read_text().strip()
    assert package["private"] is True
    assert package["description"] == "Amazon Bedrock Responses engine for TradingAgents-KR Web v1.0"
    assert package["repository"]["url"] == "https://github.com/shkang-kr/TradingAgents-KR.git"
    assert lock["name"] == package["name"] and lock["version"] == package["version"]
    assert lock["packages"][""]["name"] == package["name"]
    assert lock["packages"][""]["version"] == package["version"]
    assert "bin" not in lock["packages"][""]

    runtime = json.loads((third_party / "runtime-packages.json").read_text())
    assert runtime["bun"] == "1.4.5"
    assert len(runtime["packages"]) == 25
    assert {package["license"] for package in runtime["packages"]} == {
        "Apache-2.0",
        "BSD-3-Clause",
        "ISC",
        "MIT",
    }
    for package in runtime["packages"]:
        license_path = third_party / package["license_file"]
        assert license_path.is_file() and license_path.stat().st_size > 100
        assert package["source"].startswith("https://github.com/")
    bun_license = (third_party / "Bun-1.4.5-LICENSE.md").read_bytes()
    assert hashlib.sha256(bun_license).hexdigest() == "362fe32c954ec829240bd7429c53d705eef08c6bfa45ffc2d02005f857cba4dd"

    expected = {
        "NanumGothic-Regular.ttf": "76f45ef4a6bcff344c837c95a7dcc26e017e38b5846d5ae0cdcb5b86be2e2d31",
        "NanumGothic-Bold.ttf": "f96298f9fb18e364d2370f4c3ce948ac67a2b61af992d7234bc15c42b033c674",
    }
    for name, checksum in expected.items():
        contents = (ROOT / "app" / "tradingagents_web" / "assets" / "fonts" / name).read_bytes()
        assert hashlib.sha256(contents).hexdigest() == checksum


def test_runtime_locks_close_known_dependency_gaps() -> None:
    requirements = {
        line.split("==", 1)[0]: line.split("==", 1)[1]
        for line in (ROOT / "requirements.lock").read_text().splitlines()
        if "==" in line
    }
    assert requirements["charset-normalizer"] == "3.5.3"

    package = json.loads((ROOT / "engine" / "package.json").read_text())
    lock = json.loads((ROOT / "engine" / "package-lock.json").read_text())
    assert package["overrides"]["cross-spawn"] == "7.1.1"
    assert lock["packages"]["node_modules/cross-spawn"]["version"] == "7.1.1"
    assert lock["packages"]["node_modules/yahoo-finance2"]["version"] == "4.0.6"
    assert lock["packages"]["node_modules/@modelcontextprotocol/sdk"]["version"] == "1.32.2"

    runtime = json.loads((ROOT / "THIRD_PARTY_LICENSES" / "runtime-packages.json").read_text())
    bundled = {item["name"] for item in runtime["packages"]}
    assert "cross-spawn" not in bundled
    assert "@modelcontextprotocol/sdk" not in bundled


def test_beginner_korean_readme_covers_release_operation_and_privacy() -> None:
    readme = (ROOT / "README.md").read_text()
    assert readme.startswith("# TradingAgents-KR Web v1.0.2\n")
    assert "v1.0.2의 유일한 지원 환경" in readme
    assert "tradingagents-kr-web-1.0.2-darwin-arm64.zip" in readme
    required = (
        "GitHub Release 압축 파일",
        "Python 설치 또는 업그레이드",
        "./start",
        "./start stop",
        "./start.sh",
        "start.command",
        "Tauric API Key",
        "Amazon Bedrock API Key",
        "중지, 다시 시작, 업데이트, 백업, 제거",
        "보안과 개인정보 보호",
        "체크섬 확인",
        "문제 해결",
        "소스에서 개발 및 재빌드",
        "Node.js 22",
        "127.0.0.1:8765",
        "GitHub Pages는 이 애플리케이션의 런타임이 아닙니다",
        "macOS Apple Silicon",
        "Source code (zip)",
        "credentials.json",
        "provider-coordination/",
        "Control-클릭",
        "wheel hash",
        "리포트 만들기",
        "종합 분석",
        "형식 A",
        "형식 C",
        "확인되지 않음",
        "리서치 검토가 완료되었습니다",
        "리서치 보고서 생성",
        "종합 보고서 생성",
        "조사된 결과 중 평가 단계에서 거부된 항목",
        "승인 순간 계획 단계에는 고정 ID",
        "가격·정량 분석",
        "시나리오·논지 검증",
        "semantic `APPROVED`",
        "리서치 판정 및 구조화 보고서 계약 v2",
        "구조화 보고서 계약 v1",
        "미국 증권을 심층 분석합니다.",
        "최근 20개",
        "sessions",
        "비정상 종료로 남은 세션",
        "Bun 1.4.5",
        "Tauric 요청 조정",
        "정확한 60초 구간당 최대 48회",
        "TRADINGAGENTS_PROVIDER_COORDINATION=enforce|observe|off",
        "다른 컴퓨터나 다른 Tauric 클라이언트를 제어하지 못합니다",
        "tradingagents-web.log",
        "tradingagents-web-engine",
        "X-TradingAgents-Web-Request",
        "charset-normalizer==3.5.3",
        "bedrock-mantle.<리전>.api.aws/v1",
        "OpenAI-compatible **Responses API**",
        "openai.gpt-6.2-sol",
        "global.openai.gpt-5.6-sol",
        "Chat Completions `max_tokens`",
        "ad-hoc 서명",
        "notarization이 없습니다",
    )
    for phrase in required:
        assert phrase in readme
    assert "Python **3.11**" in readme
    assert "Python **3.11, 3.12, 3.13**" not in readme
    interface = (ROOT / "app" / "tradingagents_web" / "static" / "index.html").read_text()
    assert "<title>TradingAgents-KR Web</title>" in interface
    assert 'aria-label="TradingAgents-KR Web 홈">TradingAgents-KR Web</a>' in interface
    assert "OpenAI-compatible Responses API" in interface
    for model in (
        "openai.gpt-5",
        "openai.gpt-5-mini",
        "global.openai.gpt-5.6-sol",
        "openai.gpt-6-luna",
        "openai.gpt-6.1-terra",
        "openai.gpt-6.2-astra",
        "openai.gpt-6.2-sol",
    ):
        assert f'value="{model}"' in interface
    app_source = (ROOT / "app" / "tradingagents_web" / "app.py").read_text()
    assert 'title="TradingAgents-KR Web"' in app_source
    assert "미국 증권을 심층 분석합니다." in readme
    assert "미국 증권을<br>심층 분석합니다." in interface
    assert "미국 증권을 더 깊게 읽습니다." not in readme + interface
    assert "이전의 APPROVED 표시는 코드 검토 승인" in interface


def test_report_contract_v1_preserves_historical_formats_and_points_to_v2() -> None:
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
        "확인되지 않음",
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

    assert "[리서치 판정 및 구조화 보고서 계약 v2](report-contract-v2.md)" in contract


def test_report_contract_v2_documents_adjudication_gate_and_safe_rendering() -> None:
    contract = (ROOT / "docs" / "report-contract-v2.md").read_text()
    required = (
        "보고서 `report.schema_version` | `2`",
        "대시보드 `adjudication.schema_version` | `1`",
        "개발 과정의 독립 코드 검토가 변경 사항을 승인",
        "개별 조사 결과가 모두 채택되었다는 뜻이 아닙니다",
        "조사된 결과 중 평가 단계에서 거부된 항목",
        "`accepted`, `rejected`, `unverified`",
        "모델이 자신의 주장을 `accepted`로 선언할 수 없습니다",
        "`plan.updated`, `tool.failed`, `agent.capped`",
        "승인 순간의 각 단계는 안정된 `plan-step-N` ID로 잠기며",
        "`Equity Research`를 `기업 분석`",
        "`Quant Research`를 `가격·정량 분석`",
        "`Macro Strategy`를 `거시환경 분석`",
        "`Risk Analysis`를 `위험 분석`",
        "Bull/Bear 검토를 `시나리오·논지 검증`",
        "`Report Synthesis`를 `보고서 구성`",
        "조사 실패/제한/건너뜀",
        "리서치 보고서 생성",
        "종합 보고서 생성",
        "`POST /api/research/{research_id}/generate-report`",
        '"state": "adjudication_ready"',
        '"report_ready": false',
        "확인되지 않은 항목",
        "hover, 키보드 focus, touch click",
        "`textContent`",
        "ReportLab",
        "PDF endpoint는 gate 전 요청에 `409`",
        "한 줄 요약 판정",
        "문장 종결 부호가 1개 이하",
        "정확한 원문을 `text`와 `original_text`에 보존",
        "안정된 단조 증가 시작 순서",
        "종료 이벤트 도착 순서와 무관하게",
    )
    for phrase in required:
        assert phrase in contract

    report_section = contract[contract.index("## 보고서 schema v2"):contract.index("### finding 공통 필드")]
    match = re.search(r"```json\n(.*?)\n```", report_section, re.DOTALL)
    assert match is not None
    documented_report = json.loads(match.group(1))
    documented_sources = [
        {
            "n": 1,
            "id": "e1",
            "tool": "price_history",
            "label": "NVDA 시장 자료",
            "subject": "NVDA-US",
            "source": "self-test-market",
            "asOf": "2026-01-02",
        },
        {
            "n": 2,
            "id": "e2",
            "tool": "filings",
            "label": "NVIDIA 공시",
            "subject": "NVIDIA-FILING",
            "source": "self-test-filing",
            "asOf": "2026-01-02",
        },
    ]
    validated = validate_structured_report(
        documented_report,
        sources=documented_sources,
        analysis_type="report",
        verified_model="openai.gpt-5",
    )
    assert validated["plan_execution"]["completed_steps"][0]["actor"] == "조사 에이전트"
    assert validated["plan_execution"]["completed_steps"][0]["stage"] == "리서치 실행"
    assert all(validated["sections"][name] for name in validated["sections"])

    format_a = [
        "`one_line_summary`", "`key_metrics`", "`investment_thesis`", "`upside_factors`", "`key_risks`",
    ]
    format_c = [
        "`one_line_summary`", "`executive_summary`", "`company_business_model`",
        "`industry_competition`", "`results_financial_condition`", "`valuation`",
        "`price_technical_analysis`", "`catalysts_and_risks`", "`monitoring_indicators`",
    ]
    a_text = contract[contract.index("형식 A의 렌더링 순서"):contract.index("형식 C의 렌더링 순서")]
    c_text = contract[contract.index("형식 C의 렌더링 순서"):contract.index("## 대시보드")]
    assert [a_text.index(field) for field in format_a] == sorted(a_text.index(field) for field in format_a)
    assert [c_text.index(field) for field in format_c] == sorted(c_text.index(field) for field in format_c)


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


def test_public_release_docs_and_archive_manifest_are_complete() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text()
    credits = (ROOT / "CREDITS.md").read_text()
    release_notes = (ROOT / "docs" / "releases" / "v1.0.2.md").read_text()
    historical_v101 = (ROOT / "docs" / "releases" / "v1.0.1.md").read_text()
    release_builder = (ROOT / "scripts" / "build_release.py").read_text()
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text()

    for phrase in (
        "## [1.0.2]",
        "## [1.0.1]",
        "Apple Silicon macOS",
        "ad-hoc",
        "notarization",
        "기존 한국 주식 CLI 구현과 문서",
    ):
        assert phrase in changelog
    for phrase in (
        "647ae8b7dde9571767a466cae08fe4290ef58f22",
        "ce0aa456419800c29325516f984fc55a9a8f14dd",
        "GPT-5.x/6.x model catalog",
        "Chat Completions `max_tokens`",
        "THIRD_PARTY_LICENSES",
    ):
        assert phrase in credits
    for phrase in (
        "# TradingAgents-KR Web v1.0.2",
        "tradingagents-kr-web-1.0.2-darwin-arm64.zip",
        "Source code (zip)",
        "GPT-5.x/6.x",
        "Chat Completions `max_tokens`",
        "openai.gpt-6.2-sol",
        "global.openai.gpt-5.6-sol",
        "http://127.0.0.1:8765/",
        "SHA256SUMS",
        "Control-클릭",
        "Security → Report a vulnerability",
        "실제 provider와 실제 키",
        "LICENSE`, `NOTICE`와 `THIRD_PARTY_LICENSES/",
        "report_schema_mismatch",
        "265.976초",
        "top-level timeout",
        "global.openai.gpt-5.6-sol",
    ):
        assert phrase in release_notes
    assert "ZIP 크기와 SHA-256은 이 문서 안에 고정하지 않습니다" in release_notes
    assert "# TradingAgents-KR Web v1.0.1" in historical_v101
    assert "tradingagents-kr-web-1.0.1-darwin-arm64.zip" in historical_v101
    assert '"CHANGELOG.md"' in release_builder
    assert '"CREDITS.md"' in release_builder
    assert '"docs/releases/v1.0.0.md"' in release_builder
    assert '"docs/releases/v1.0.1.md"' in release_builder
    assert '"docs/releases/v1.0.2.md"' in release_builder
    assert '--notes-file "docs/releases/v${VERSION}.md"' in workflow


def test_legacy_korean_cli_tree_and_guidance_are_absent() -> None:
    legacy_paths = (
        "README.ko.md",
        "README.ja.md",
        "README.zh.md",
        ".env.example",
        "main.py",
        "pyproject.toml",
        "requirements.txt",
        "llm.txt",
        "cli",
        "tradingagents",
        "examples",
        "skill-ports",
        "SECURITY_PUBLIC_RELEASE_CHECKLIST.md",
        "docs/api-keys.ko.md",
        "docs/configuration.ko.md",
        "scripts/run_self_loop.py",
    )
    for relative in legacy_paths:
        assert not (ROOT / relative).exists(), relative

    public_files = (
        ROOT / "README.md",
        ROOT / "SECURITY.md",
        ROOT / "CODE_OF_CONDUCT.md",
        ROOT / "docs" / "report-contract-v1.md",
        ROOT / "docs" / "report-contract-v2.md",
        ROOT / ".github" / "workflows" / "ci.yml",
        ROOT / ".github" / "workflows" / "release.yml",
        ROOT / "start.sh",
    )
    stale_phrases = (
        "README.ko.md",
        "python main.py",
        "tradingagents doctor",
        "TRADINGAGENTS_LLM_PROVIDER",
        "KIS_APP_KEY",
        "DART_API_KEY",
        "NAVER_CLIENT_ID",
        "run_self_loop.py",
        "release-notes-v0.1.0",
        "Darwin-x86_64",
        "Linux-x86_64",
        "Linux-aarch64",
        "xdg-open",
    )
    for path in public_files:
        text = path.read_text()
        for phrase in stale_phrases:
            assert phrase not in text, (path, phrase)
