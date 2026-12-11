# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

import socket
import threading
import time
import urllib.request
from pathlib import Path

import pytest
import tradingagents_web.app as app_module
import uvicorn
from fake_engine import FixtureEngine
from playwright.sync_api import sync_playwright
from tradingagents_web.app import create_app
from tradingagents_web.bridge import BridgeError
from tradingagents_web.private_file import write_private_json


class RejectingVerifier:
    def verify_tauric(self, candidate: str) -> None:
        raise BridgeError("rejected")

    def verify_model(self, candidate: str, base_url: str, model: str) -> None:
        raise BridgeError("rejected")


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


@pytest.mark.parametrize("viewport", [{"width": 1440, "height": 1000}, {"width": 390, "height": 844}])
@pytest.mark.parametrize(
    ("analysis_type", "title", "completion_text", "section_order"),
    [
        (
            "report",
            "리서치 보고서",
            "한국어 투자 의견입니다.",
            ["metadata", "key_metrics", "investment_thesis", "upside_factors", "key_risks", "sources"],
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
        page.get_by_text(completion_text, exact=False).wait_for()
        assert page.locator("#report-title").text_content() == title
        assert page.locator("#report-body [data-section]").evaluate_all(
            "nodes => nodes.map(node => node.dataset.section)"
        ) == section_order
        report = page.locator("#report-body").text_content()
        assert "<img src=x onerror=alert(1)>" in report
        assert "<script>alert(1)</script>" in report
        assert "확인할 수 없습니다." in report
        assert "[1]" in report
        assert page.locator("#report-body img").count() == 0
        assert page.locator("#report-body script").count() == 0
        assert page.locator("a[href^='javascript:']").count() == 0
        source_text = page.locator("#source-list").text_content()
        assert "[1]" in source_text
        assert "자료: NVDA <script>alert(1)</script>" in source_text
        assert "원문: javascript:alert(1)" in source_text
        assert page.locator("#pdf-button").is_enabled()
        progress = page.locator("#progress-list").text_content()
        assert "종합 분석 에이전트" in progress
        assert "가격 이력 조회 · NVDA 시작" in progress
        assert "가격 이력 조회 · NVDA 완료" in progress
        assert "Main Research Agent" not in progress
        assert "daily price history" not in progress
        assert "Market data ready" not in progress

        page.locator("#followup").fill("핵심 위험만 다시 설명해 줘")
        page.locator("#followup-form button").click()
        page.get_by_text("질문 범위: 핵심 위험만 다시 설명해 줘", exact=True).wait_for()
        assert page.locator("#progress-list li").count() == 0
        assert page.locator("#report-sections").text_content() == ""
        assert page.locator("#source-list li").count() == 0
        assert page.locator("#pdf-button").is_disabled()
        page.locator("#approve-plan").click()
        page.get_by_text(completion_text, exact=False).wait_for()
        assert page.locator("#report-body [data-section]").evaluate_all(
            "nodes => nodes.map(node => node.dataset.section)"
        ) == section_order
        assert page.locator("#progress-list li").count() == 3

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
