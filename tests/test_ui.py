# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

import json
import re
import socket
import threading
import time
import urllib.request
from pathlib import Path

import pytest
import tradingagents_web.app as app_module
import uvicorn
from fake_engine import FixtureEngine, structured_report_fixture
from live_failure_fixture import live_failure_fixture
from playwright.sync_api import sync_playwright
from tradingagents_web.app import create_app
from tradingagents_web.bridge import BridgeError
from tradingagents_web.private_file import write_private_json

ROOT = Path(__file__).resolve().parents[1]


class RejectingVerifier:
    def verify_tauric(self, candidate: str) -> None:
        raise BridgeError("rejected")

    def verify_model(self, candidate: str, base_url: str, model: str) -> None:
        raise BridgeError("rejected")


def test_agent_labels_use_approved_korean_product_terms() -> None:
    script = (ROOT / "app" / "tradingagents_web" / "static" / "app.js").read_text()
    for label in (
        'main: "보고서 구성"',
        'equity: "기업 분석"',
        'quant: "가격·정량 분석"',
        'macro: "거시환경 분석"',
        'risk: "위험 분석"',
        '"thesis-review": "시나리오·논지 검증"',
    ):
        assert label in script
    assert "사업 분석" not in script


@pytest.fixture(scope="module")
def live_server(tmp_path_factory):
    home: Path = tmp_path_factory.mktemp("ui-state")
    write_private_json(
        home / "credentials.json",
        {
            "modelProfiles": [
                {
                    "apiKey": "sentinel-model-secret",
                    "endpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
                    "model": "openai.gpt-5",
                },
                {
                    "apiKey": "second-model-secret",
                    "endpoint": "https://bedrock-runtime.us-west-2.amazonaws.com/openai/v1",
                    "model": "openai.gpt-5-mini",
                },
            ],
            "tauric": "tauric-secret",
        },
    )
    write_private_json(
        home / "settings.json",
        {
            "model_profiles": [
                {
                    "endpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
                    "model": "openai.gpt-5",
                },
                {
                    "endpoint": "https://bedrock-runtime.us-west-2.amazonaws.com/openai/v1",
                    "model": "openai.gpt-5-mini",
                },
            ]
        },
    )
    import os

    previous = os.environ.get("TRADINGAGENTS_WEB_HOME")
    os.environ["TRADINGAGENTS_WEB_HOME"] = str(home)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    base_url = f"http://127.0.0.1:{port}"
    previous_origin = app_module.ORIGIN
    previous_host = app_module.EXPECTED_HOST
    app_module.ORIGIN = base_url
    app_module.EXPECTED_HOST = f"127.0.0.1:{port}"
    app = create_app(verifier=RejectingVerifier(), research_engine=FixtureEngine())
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        try:
            with urllib.request.urlopen(base_url, timeout=0.2) as response:
                if response.status == 200:
                    break
        except OSError:
            time.sleep(0.05)
    else:
        pytest.fail("UI test server did not start")
    yield base_url
    server.should_exit = True
    thread.join(timeout=5)
    app_module.ORIGIN = previous_origin
    app_module.EXPECTED_HOST = previous_host
    if previous is None:
        os.environ.pop("TRADINGAGENTS_WEB_HOME", None)
    else:
        os.environ["TRADINGAGENTS_WEB_HOME"] = previous


def generate_report_from_dashboard(page, analysis_type: str) -> None:
    page.locator("#adjudication-title").wait_for()
    assert page.locator("#adjudication-panel").is_visible()
    assert page.locator("#report-panel").is_hidden()
    cards = page.locator("#adjudication-cards button")
    assert cards.count() == 6
    expected_counts = ["2", "2", "0", "3", "1", "1"] if analysis_type == "report" else ["2", "2", "0", "8", "1", "2"]
    assert cards.locator("strong").all_text_contents() == expected_counts
    assert "승인된 계획" in page.locator(".adjudication-flow").text_content()
    assert "실패·제한·건너뜀" in page.locator(".adjudication-flow").text_content()
    cards.first.focus()
    page.keyboard.press("Enter")
    assert page.locator("#adjudication-dialog").is_visible()
    assert page.locator("#adjudication-list li").count() == 2
    page.keyboard.press("Escape")
    assert page.evaluate("() => document.activeElement === document.querySelector('#adjudication-cards button')")
    for index in range(1, 6):
        cards.nth(index).click()
        assert page.locator("#adjudication-dialog").is_visible()
        assert page.locator("#adjudication-list li").count() >= 1
        if analysis_type == "report" and index == 3:
            assert "검증 지표: 100 [1]" in page.locator(
                "#adjudication-list h3"
            ).all_text_contents()
        page.locator("#close-adjudication-dialog").click()
    label = "리서치 보고서 생성" if analysis_type == "report" else "종합 보고서 생성"
    page.get_by_role("button", name=label, exact=True).click()
    page.locator("#report-panel").wait_for(state="visible")


@pytest.mark.parametrize("viewport", [{"width": 1440, "height": 1000}, {"width": 390, "height": 844}])
@pytest.mark.parametrize(
    ("analysis_type", "title", "completion_text", "section_order"),
    [
        (
            "report",
            "리서치 보고서",
            "한국어 투자 의견입니다.",
            ["metadata", "one_line_summary", "key_metrics", "investment_thesis", "upside_factors", "key_risks", "unverified", "sources"],
        ),
        (
            "comprehensive",
            "종합 분석",
            "한국어 종합 분석 요약입니다.",
            [
                "executive_summary",
                "company_business_model",
                "industry_competition",
                "results_financial_condition",
                "valuation",
                "price_technical_analysis",
                "catalysts_and_risks",
                "monitoring_indicators",
                "unverified",
                "sources",
            ],
        ),
    ],
)
def test_editorial_plan_report_follow_up_and_safe_rendering(
    live_server, viewport, analysis_type, title, completion_text, section_order
) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport=viewport)
        page.goto(live_server)
        page.locator("#model-select").select_option("openai.gpt-5-mini")
        assert page.locator("#model-select option").count() == 2
        assert page.locator("#model-select option").all_text_contents() == ["openai.gpt-5", "openai.gpt-5-mini"]
        page.locator(f"input[name='analysis-type'][value='{analysis_type}']").check()
        hostile = '<img src=x onerror=alert(1)> NVDA를 분석해 줘'
        page.locator("#question").fill(hostile)
        page.locator("#research-form button[type=submit]").click()

        page.locator("#plan-list li").first.wait_for()
        assert hostile in page.locator("#plan-list li").first.text_content()
        assert page.locator("#plan-list img").count() == 0
        page.locator("#revision").fill("위험 요인을 먼저 검토해 줘")
        page.locator("#revision-form button[type=submit]").click()
        page.get_by_text("수정된 범위: 위험 요인을 먼저 검토해 줘", exact=True).wait_for()

        page.locator("#approve-plan").click()
        generate_report_from_dashboard(page, analysis_type)
        page.get_by_text(completion_text, exact=False).wait_for()
        assert page.locator("#report-title").text_content() == title
        assert page.locator("#progress-panel").is_visible()
        assert page.locator("#progress-plan-list li[data-status='done']").count() == 2
        assert page.locator("#report-body [data-section]").evaluate_all(
            "nodes => nodes.map(node => node.dataset.section)"
        ) == section_order
        summary_line = page.locator("#report-summary-text")
        assert summary_line.text_content() == "검증된 시장 자료와 공시에 따르면 성장성과 위험을 함께 살펴야 합니다. [1]"
        assert int(summary_line.evaluate("node => getComputedStyle(node).fontWeight")) >= 700
        assert page.locator("#report-summary").evaluate(
            "node => Boolean(node.compareDocumentPosition(document.querySelector('#report-sections')) & Node.DOCUMENT_POSITION_FOLLOWING)"
        )
        if analysis_type == "comprehensive":
            summary = page.locator("[data-section='executive_summary']")
            assert summary.is_visible()
            assert summary.locator("h3").text_content() == "핵심 요약"
            assert page.locator("#report-body [data-section]").first.get_attribute("data-section") == "executive_summary"
        report = page.locator("#report-body").text_content()
        assert "<img src=x onerror=alert(1)>" in report
        assert "<script>alert(1)</script>" in report
        assert "확인되지 않은 항목" in report
        assert "경쟁사 전망은 추가 자료가 필요합니다." in report or "공식 전망 자료를 확보하지 못했습니다." in report
        rejected = page.locator(".rejected-trigger").first
        assert rejected.is_visible()
        assert rejected.evaluate("node => getComputedStyle(node).textDecorationLine") == "line-through"
        rejected.focus()
        assert page.locator(".rejection-popover").first.is_visible()
        assert "거부 사유" in page.locator(".rejection-popover").first.text_content()
        rejected.press("Escape")
        rejected.click()
        assert rejected.get_attribute("aria-expanded") == "true"
        rejected.click()
        assert rejected.get_attribute("aria-expanded") == "false"
        assert "[1]" in report
        assert page.locator("#report-body img").count() == 0
        assert page.locator("#report-body script").count() == 0
        assert page.locator("a[href^='javascript:']").count() == 0
        source_text = page.locator("#source-list").text_content()
        assert "[1]" in source_text
        assert "자료: NVDA <script>alert(1)</script>" in source_text
        assert "대상: NVDA-SUBJECT" in source_text
        assert "원문: javascript:alert(1)" in source_text
        missing_subject = page.evaluate(
            "() => sourceText({n: 1, label: '자료', tool: '도구', source: '원문'})"
        )
        assert "대상: 확인되지 않음: 내용이 제공되지 않음" in missing_subject
        assert page.locator("#pdf-button").is_enabled()
        progress = page.locator("#progress-list").text_content()
        assert "보고서 구성" in progress
        assert "가격 이력 조회 · NVDA" in progress
        assert progress.count("완료") == 2
        assert "Main Research Agent" not in progress
        assert "daily price history" not in progress
        assert "Market data ready" not in progress

        def lose_followup_response(route):
            response = route.fetch()
            assert response.status == 202
            route.abort("failed")

        page.route("**/api/research/*/follow-up", lose_followup_response)
        page.locator("#followup").fill("핵심 위험만 다시 설명해 줘")
        page.locator("#followup-form button").click()
        page.get_by_text("질문 범위: 핵심 위험만 다시 설명해 줘", exact=True).wait_for()
        page.unroute("**/api/research/*/follow-up")
        assert page.locator("#progress-list li").count() == 0
        assert page.locator("#report-sections").text_content() == ""
        assert page.locator("#source-list li").count() == 0
        assert page.locator("#pdf-button").is_disabled()
        page.locator("#approve-plan").click()
        generate_report_from_dashboard(page, analysis_type)
        page.get_by_text(completion_text, exact=False).wait_for()
        assert page.locator("#report-body [data-section]").evaluate_all(
            "nodes => nodes.map(node => node.dataset.section)"
        ) == section_order
        assert page.locator("#progress-list li").count() == 2
        assert page.locator("#progress-plan-list li[data-status='done']").count() == 2

        storage = page.evaluate("() => ({local: localStorage.length, session: sessionStorage.length})")
        assert storage == {"local": 0, "session": 0}
        page.locator("#open-settings").click()
        assert page.evaluate("() => document.activeElement.id") == "tauric-key"
        dialog_text = page.locator("#settings-dialog").text_content()
        assert "sentinel-model-secret" not in dialog_text
        assert "second-model-secret" not in dialog_text
        assert "tauric-secret" not in dialog_text
        assert "••••••••" in dialog_text

        overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 1
        browser.close()


def test_delayed_followup_response_cannot_erase_completed_report(live_server) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(live_server)
        page.locator("#model-select").select_option("openai.gpt-5")
        page.locator("#question").fill("NVDA 지연 응답 검증")
        page.locator("#research-form button[type=submit]").click()
        page.get_by_text("질문 범위: NVDA 지연 응답 검증", exact=True).wait_for()
        page.locator("#approve-plan").click()
        generate_report_from_dashboard(page, "comprehensive")
        page.get_by_text("한국어 종합 분석 요약입니다.", exact=False).wait_for()

        page.locator("#followup").fill("  공백 후속 질문  ")
        page.locator("#followup-form button").click()
        page.get_by_text("질문 범위: 공백 후속 질문", exact=True).wait_for()
        assert page.locator("#followup").input_value() == ""
        page.locator("#approve-plan").click()
        generate_report_from_dashboard(page, "comprehensive")
        page.get_by_text("한국어 종합 분석 요약입니다.", exact=False).wait_for()

        page.evaluate(
            """() => {
              const originalFetch = window.fetch.bind(window);
              window.fetch = (...args) => {
                const pending = originalFetch(...args);
                if (String(args[0]).includes("/follow-up")) {
                  return pending.then(response => new Promise(resolve => {
                    window.__releaseFollowupResponse = () => resolve(response);
                  }));
                }
                return pending;
              };
            }"""
        )
        delayed_question = "  동일 후속 질문  "
        page.locator("#followup").fill(delayed_question)
        page.locator("#followup-form button").click()
        page.get_by_text("질문 범위: 동일 후속 질문", exact=True).wait_for()
        page.locator("#approve-plan").click()
        generate_report_from_dashboard(page, "comprehensive")
        page.get_by_text("한국어 종합 분석 요약입니다.", exact=False).wait_for()
        completed = page.locator("#report-body").text_content()
        assert page.locator("#pdf-button").is_enabled()
        page.locator("#followup").fill(delayed_question)
        page.evaluate("() => window.__releaseFollowupResponse()")
        page.wait_for_timeout(100)
        assert page.locator("#report-body").text_content() == completed
        assert page.locator("#followup").input_value() == delayed_question
        assert page.locator("#pdf-button").is_enabled()
        browser.close()


def test_followup_acknowledgement_invalidates_report_when_sse_is_disconnected(live_server) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(live_server)
        page.locator("#model-select").select_option("openai.gpt-5")
        page.locator("#question").fill("NVDA SSE 단절 검증")
        page.locator("#research-form button[type=submit]").click()
        page.get_by_text("질문 범위: NVDA SSE 단절 검증", exact=True).wait_for()
        page.locator("#approve-plan").click()
        generate_report_from_dashboard(page, "comprehensive")
        page.get_by_text("한국어 종합 분석 요약입니다.", exact=False).wait_for()
        assert page.locator("#pdf-button").is_enabled()

        page.evaluate("() => { const source = state.source; source.close(); source.onerror(); state.source = null; }")
        assert page.locator("#error-box").text_content() == "분석 연결이 종료되었습니다."
        page.locator("#followup").fill("연결이 끊긴 후속 질문")
        with page.expect_response("**/api/research/*/follow-up") as response_info:
            page.locator("#followup-form button").click()
        assert response_info.value.status == 202
        assert page.locator("#report-panel").is_hidden()
        assert page.locator("#plan-list li").count() == 0
        assert page.locator("#pdf-button").is_disabled()
        assert page.locator("#followup").input_value() == ""
        browser.close()


def test_replayed_completion_renders_without_approval_start_event(live_server) -> None:
    report = structured_report_fixture("comprehensive", "openai.gpt-5")
    sources = [
        {
            "n": 1,
            "id": "e1",
            "tool": "market_data",
            "label": "NVDA",
            "source": "fixture",
            "asOf": "\u0085",
        },
        {
            "n": 2,
            "id": "e2",
            "tool": "filings",
            "label": "NVIDIA",
            "source": "fixture-2",
            "asOf": "\uFEFF",
        },
    ]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(live_server)
        page.evaluate(
            """payload => {
              beginWorkspace("재연결 보고서", "comprehensive");
              handleEvent({type: "web.state", state: "running", phase: "plan"});
              handleEvent({event: {type: "turn.completed", report: payload.report, sources: payload.sources}});
              handleEvent({
                type: "web.state", state: "ready_for_followup", phase: "approve", report_ready: true,
                report: payload.report, sources: payload.sources
              });
            }""",
            {"report": report, "sources": sources},
        )
        page.get_by_text("한국어 종합 분석 요약입니다.", exact=False).wait_for()
        assert page.locator("#report-body [data-section]").count() == 10
        assert page.locator("#pdf-button").is_enabled()
        assert (page.locator("#source-list").text_content() or "").count(
            "기준일: 확인되지 않음: 내용이 제공되지 않음"
        ) == 2
        assert page.locator("#approve-plan").is_disabled()
        assert page.locator("#followup").is_enabled()

        page.evaluate("() => handleEvent({type: 'web.state', state: 'running', phase: 'approve'})")
        assert page.locator("#report-panel").is_hidden()
        assert page.locator("#pdf-button").is_disabled()
        assert page.locator("#progress-panel").is_visible()
        assert page.locator("#status").text_content() == "분석 중"
        assert page.locator("[data-stage='run']").evaluate("node => node.classList.contains('active')")
        page.evaluate("() => handleEvent({type: 'web.state', state: 'running', phase: 'plan'})")
        assert page.locator("#progress-panel").is_hidden()
        assert page.locator("#plan-panel").is_visible()
        assert page.locator("#status").text_content() == "계획 작성 중"
        page.evaluate(
            """payload => handleEvent({
              type: "web.state", state: "ready_for_followup", phase: "approve", report_ready: true,
              report: payload.report, sources: payload.sources
            })""",
            {"report": report, "sources": sources},
        )

        page.evaluate(
            """() => {
              handleEvent({event: {type: "agent.started", agent: "main"}});
              handleEvent({
                type: "web.state", state: "awaiting_approval", phase: "plan", plan: ["재연결된 새 계획"]
              });
            }"""
        )
        page.get_by_text("재연결된 새 계획", exact=True).wait_for()
        assert page.locator("#report-panel").is_hidden()
        assert page.locator("#pdf-button").is_disabled()
        assert page.locator("#approve-plan").is_enabled()
        assert page.locator("#followup").is_disabled()
        assert page.locator("#progress-list li").count() == 0
        page.evaluate("() => handleEvent({type: 'web.state', state: 'running', phase: 'approve'})")
        assert page.locator("#progress-list li").count() == 0

        for terminal_state in ("error", "cancelled"):
            page.evaluate(
                """payload => {
                  handleEvent({
                    type: "web.state", state: "ready_for_followup", phase: "approve", report_ready: true,
                    report: payload.report, sources: payload.sources
                  });
                  handleEvent({type: "web.state", state: payload.terminal, phase: "plan"});
                }""",
                {"report": report, "sources": sources, "terminal": terminal_state},
            )
            assert page.locator("#report-panel").is_hidden()
            assert page.locator("#pdf-button").is_disabled()
            assert page.locator("#approve-plan").is_disabled()
            assert page.locator("#followup").is_disabled()
            expected_title = "분석이 중지되었습니다" if terminal_state == "cancelled" else "분석을 완료하지 못했습니다"
            assert page.locator("#research-title").text_content() == expected_title
            assert not page.locator("[data-stage='report']").evaluate("node => node.classList.contains('active')")
        browser.close()


def test_captured_progress_and_unavailable_states_remain_visible(live_server) -> None:
    fixture = live_failure_fixture()
    report = fixture["normalized_report"]
    plan_transitions = fixture["plan_transitions"]
    activity = [
        {
            "kind": "tool",
            "id": "call-1",
            "status": "failed",
            "event": {"type": "tool.failed", "call": "call-1", "name": "quote", "args": {"symbol": "AMZN"}},
        },
        {
            "kind": "agent",
            "id": "run-1",
            "status": "capped",
            "event": {"type": "agent.capped", "agent": "main", "cap": "steps"},
        },
    ]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(live_server)
        page.evaluate(
            """payload => {
              beginWorkspace("캡처 회귀", "comprehensive");
              handleEvent({event: {type: "plan.updated", steps: payload.planTransitions[0].steps}});
              handleEvent({type: "web.state", state: "running", phase: "approve"});
              handleEvent({run: "run-1", event: {type: "agent.started", agent: "main"}});
              handleEvent({event: {type: "plan.updated", steps: payload.planTransitions[1].steps}});
              handleEvent({event: {type: "tool.called", call: "call-1", name: "quote", args: {symbol: "AMZN"}}});
              handleEvent({event: {type: "tool.failed", call: "call-1", error: {message: "hidden"}}});
              handleEvent({event: {type: "notice", code: "cap_steps", level: "warn"}});
              handleEvent({run: "run-1", event: {type: "agent.capped", agent: "main", cap: "steps"}});
              handleEvent({event: {type: "plan.updated", steps: payload.planTransitions[2].steps}});
              handleEvent({event: {type: "turn.completed", report: payload.report, sources: payload.sources}});
              handleEvent({
                type: "web.state", state: "ready_for_followup", phase: "approve", report_ready: true,
                report: payload.report, sources: payload.sources,
                plan_steps: payload.planTransitions[2].steps, activity: payload.activity
              });
            }""",
            {
                "report": report,
                "sources": fixture["sources"],
                "planTransitions": plan_transitions,
                "activity": activity,
            },
        )
        assert page.locator("#progress-panel").is_visible()
        assert page.locator("#progress-plan-list li[data-status='done']").count() == 6
        assert page.locator("#progress-list li.failed").count() == 1
        assert page.locator("#progress-list li.capped").count() == 1
        assert page.locator("#report-body [data-section]").first.get_attribute("data-section") == "executive_summary"
        summary = page.locator("[data-section='executive_summary']")
        assert summary.is_visible()
        assert summary.locator("h3").text_content() == "핵심 요약"
        assert summary.locator("li").count() == 4
        summary_items = summary.locator("li").all_text_contents()
        assert "AWS 매출은 전년 동기 대비 39% 증가" in summary_items[0]
        assert page.locator("#unverified-list li").count() >= 1
        assert "확인되지 않음: 수치 근거가 확인되지 않음" in page.locator("#unverified-list").text_content()
        for section_name, items in report["sections"].items():
            visible_count = sum(item["disposition"] != "unverified" for item in items)
            assert page.locator(f"[data-section='{section_name}'] li").count() == max(visible_count, 1)
        assert page.locator("#source-list li").count() == 15
        browser_citations = {
            int(number)
            for group in re.findall(r"\[([0-9, ]+)\]", page.locator("#report-sections").text_content())
            for number in group.split(",")
        }
        fixture_citations = {
            int(number)
            for items in report["sections"].values()
            for item in items
            for group in re.findall(r"\[([0-9, ]+)\]", item.get("text", ""))
            for number in group.split(",")
        }
        assert browser_citations == fixture_citations
        assert browser_citations == set(range(1, 16))
        browser.close()


def test_coordination_wait_retry_and_terminal_statuses_use_natural_korean(live_server) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(live_server)
        page.evaluate(
            """() => {
              beginWorkspace("조정 상태", "report");
              handleEvent({type: "web.state", state: "running", phase: "approve"});
              handleEvent({event: {type: "tool.called", call: "call-1", name: "quote", args: {symbol: "TSLA"}}});
              handleEvent({event: {type: "tool.coordination", call: "call-1", state: "queued", attempt: 0}});
            }"""
        )
        row = page.locator("#progress-list li")
        assert row.locator("strong").text_content() == "대기열"
        page.evaluate(
            """() => handleEvent({event: {
              type: "tool.coordination", call: "call-1", state: "waiting_quota", attempt: 1
            }})"""
        )
        assert row.locator("strong").text_content() == "요청 간격 대기"
        page.evaluate(
            """() => handleEvent({event: {
              type: "tool.coordination", call: "call-1", state: "waiting_cooldown", attempt: 1
            }})"""
        )
        assert row.locator("strong").text_content() == "공급자 제한 해제 대기"
        for attempt in (1, 2):
            page.evaluate(
                """attempt => handleEvent({event: {
                  type: "tool.coordination", call: "call-1", state: "retry_wait", attempt
                }})""",
                attempt,
            )
            assert row.locator("strong").text_content() == f"재시도 {attempt}/2"
        page.evaluate(
            """() => handleEvent({event: {
              type: "tool.completed", call: "call-1", result: "success", attempts: 3, waitMs: 1500,
              summary: "완료", chars: 2
            }})"""
        )
        assert row.locator("strong").text_content() == "완료"
        assert page.locator("#progress-list li.final_failure").count() == 0

        terminal_labels = {
            "cancelled": "중지",
            "deadline_exceeded": "기한 초과",
            "provider_unavailable": "공급자 이용 불가",
            "final_failure": "최종 실패",
        }
        for result, label in terminal_labels.items():
            page.evaluate(
                """result => handleEvent({event: {
                  type: "tool.failed", call: "call-1", result, attempts: 1, waitMs: 10,
                  error: {kind: "fixture", message: "표시하지 않음"}
                }})""",
                result,
            )
            assert row.locator("strong").text_content() == label
            assert row.get_attribute("data-status") == result

        page.evaluate(
            """() => renderActivitySnapshot([{
              kind: "tool", id: "call-replay", status: "active",
              coordination_state: "retry_wait", attempts: 2,
              event: {type: "tool.coordination", call: "call-replay", state: "retry_wait",
                attempt: 2, name: "quote", args: {symbol: "TSLA"}, label: "TSLA quote"}
            }])"""
        )
        replay = page.locator("#progress-list li")
        assert replay.locator("span").text_content() == "시세 조회 · TSLA"
        assert replay.locator("strong").text_content() == "재시도 2/2"
        page.evaluate(
            """() => renderActivitySnapshot([{
              kind: "tool", id: "call-replay", status: "failed",
              coordination_state: "retry_wait", terminal_result: "deadline_exceeded",
              attempts: 2, wait_ms: 1500,
              event: {type: "tool.failed", call: "call-replay", name: "quote",
                args: {symbol: "TSLA"}, label: "TSLA quote"}
            }])"""
        )
        assert replay.locator("strong").text_content() == "기한 초과"
        browser.close()

def test_unverified_one_line_summary_only_appears_in_bottom_context(live_server) -> None:
    report = structured_report_fixture("report", "openai.gpt-5")
    report["one_line_summary"].update(
        text="확인되지 않음: 주장을 확인할 근거가 제공되지 않았습니다.",
        original_text="근거를 확보하지 못한 한 줄 요약",
        disposition="unverified",
        reason="주장을 확인할 근거가 제공되지 않았습니다.",
        source_ids=[],
        unavailable=True,
    )
    sources = [{"n": 1, "id": "e1", "tool": "fixture", "label": "자료", "source": "fixture"}]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(live_server)
        page.evaluate(
            """payload => {
              beginWorkspace("한 줄 요약 확인", "report");
              renderReport(payload.report, payload.sources);
              show(elements.reportPanel, true);
            }""",
            {"report": report, "sources": sources},
        )
        assert page.locator("#report-summary-text").text_content() == ""
        assert page.locator("#report-summary-detail").text_content() == ""
        unverified = page.locator("#unverified-list")
        assert unverified.get_by_text("근거를 확보하지 못한 한 줄 요약", exact=True).count() == 1
        assert "주장을 확인할 근거가 제공되지 않았습니다." in unverified.text_content()
        assert page.locator("#report-body [data-section]").first.get_attribute("data-section") == "metadata"
        assert page.locator("#report-body [data-section]").nth(1).get_attribute("data-section") == "one_line_summary"
        browser.close()


def test_rejected_one_line_summary_is_struck_with_evaluation_details(live_server) -> None:
    report = structured_report_fixture("report", "openai.gpt-5")
    normalization_fixture = json.loads(
        (ROOT / "tests" / "fixtures" / "report-normalization-v1.0.2.json").read_text()
    )
    summary_text = normalization_fixture["summary_text"]
    report["one_line_summary"].update(
        text=summary_text,
        original_text=summary_text,
        disposition="rejected",
        reason="한 줄 요약이 한 문장 한국어 형식을 충족하지 않아 평가에서 제외했습니다.",
        source_ids=["e1"],
        unavailable=False,
    )
    sources = [
        {
            "n": 1,
            "id": "e1",
            "tool": "fixture",
            "label": "자료",
            "subject": "검증 대상",
            "source": "fixture",
            "asOf": "2026-01-02",
        }
    ]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(live_server)
        page.evaluate(
            """payload => {
              beginWorkspace("한 줄 요약 거부", "report");
              renderReport(payload.report, payload.sources);
              show(elements.reportPanel, true);
            }""",
            {"report": report, "sources": sources},
        )
        assert page.locator("#report-summary-text").text_content() == ""
        rejected = page.locator("#report-summary-detail .rejected-trigger")
        assert rejected.text_content() == summary_text
        assert rejected.evaluate("node => getComputedStyle(node).textDecorationLine") == "line-through"
        rejected.focus()
        popover = page.locator("#report-summary-detail .rejection-popover")
        assert popover.is_visible()
        assert "한 줄 요약이 한 문장 한국어 형식을 충족하지 않아 평가에서 제외했습니다." in popover.text_content()
        assert "계약 검증기 · 근거 및 인용 평가" in popover.text_content()
        assert "확인되지 않음" not in page.locator("#report-summary").text_content()
        assert summary_text not in page.locator("#unverified-list").text_content()
        browser.close()


def test_zero_unverified_dashboard_has_clear_empty_state(live_server) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(live_server)
        page.evaluate(
            """() => {
              beginWorkspace("빈 판정 검증", "comprehensive");
              renderAdjudication({
                schema_version: 1,
                plan_execution: {
                  approved_plan: [], completed_steps: [], failed_steps: [], capped_steps: [], skipped_steps: []
                },
                findings: [],
                sources: []
              });
            }"""
        )
        card = page.locator("button[data-adjudication-card='unverified']")
        assert card.locator("strong").text_content() == "0"
        assert card.locator("small").text_content() == "해당 항목 없음"
        card.click()
        assert page.locator("#adjudication-list .empty-state").text_content() == "해당 항목이 없습니다."
        browser.close()


def test_new_research_waits_for_confirmed_active_turn_cancellation(live_server) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(live_server)
        page.locator("#model-select").select_option("openai.gpt-5")
        page.locator("#question").fill("중지 대기")
        page.locator("#research-form button[type=submit]").click()
        page.locator("#cancel-turn").wait_for(state="visible")

        page.once("dialog", lambda dialog: dialog.dismiss())
        page.locator("#new-research").click()
        assert page.locator("#workspace").is_visible()

        page.route(
            "**/api/research/*/cancel",
            lambda route: route.fulfill(status=500, content_type="application/json", body='{"detail":"취소 실패"}'),
        )
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#new-research").click()
        page.get_by_text("취소 실패", exact=True).wait_for()
        assert page.locator("#workspace").is_visible()

        page.unroute("**/api/research/*/cancel")
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#new-research").click()
        page.locator("#research-view").wait_for(state="visible")
        assert page.locator("#workspace").is_hidden()
        browser.close()


def test_first_run_opens_settings_and_keeps_key_fields_empty(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TRADINGAGENTS_WEB_HOME", str(tmp_path))
    assert not (tmp_path / "credentials.json").exists()
    html = (Path(__file__).resolve().parents[1] / "app" / "tradingagents_web" / "static" / "index.html").read_text()
    assert 'autocomplete="new-password"' in html
    assert 'id="settings-dialog"' in html
