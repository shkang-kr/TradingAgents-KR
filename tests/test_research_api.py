# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

import asyncio
import copy
import io
import json
import re
import subprocess
import threading
import time
from pathlib import Path

import pytest
from fake_engine import FixtureEngine, structured_report_fixture
from fastapi.testclient import TestClient
from live_failure_fixture import live_failure_fixture
from pypdf import PdfReader
from tradingagents_web.app import ORIGIN, REQUEST_HEADER, create_app
from tradingagents_web.bridge import BridgeError, validate_event_envelope
from tradingagents_web.instance_lock import InstanceAlreadyRunning
from tradingagents_web.private_file import write_private_json
from tradingagents_web.report_contract import (
    ReportContractError,
    validate_structured_report,
)
from tradingagents_web.research import Research, ResearchManager, StreamItem

HEADERS = {"Origin": ORIGIN, REQUEST_HEADER: "1"}


class RejectingVerifier:
    def verify_tauric(self, candidate: str) -> None:
        raise BridgeError("rejected")

    def verify_model(self, candidate: str, base_url: str, model: str) -> None:
        raise BridgeError("rejected")


def configured_client(monkeypatch, tmp_path: Path, engine: FixtureEngine):
    monkeypatch.setenv("TRADINGAGENTS_WEB_HOME", str(tmp_path))
    write_private_json(
        tmp_path / "credentials.json",
        {
            "model": "sentinel-model-secret",
            "modelEndpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
            "modelName": "openai.gpt-5",
        },
    )
    write_private_json(
        tmp_path / "settings.json",
        {
            "model_endpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
            "model": "openai.gpt-5",
        },
    )
    return TestClient(
        create_app(verifier=RejectingVerifier(), research_engine=engine),
        base_url=ORIGIN,
    )


class ParallelPlanFixtureEngine(FixtureEngine):
    def __init__(self, fixture: dict) -> None:
        super().__init__()
        self.fixture = fixture

    async def stream_turn(
        self, *, request_id, question, phase, analysis_type, model, session, on_event
    ) -> str:
        self.calls.append(
            {
                "request_id": request_id,
                "question": question,
                "phase": phase,
                "analysis_type": analysis_type,
                "model": model,
                "session": session,
            }
        )
        current_session = session or "parallel-plan-fixture-session"
        turn = f"t{len(self.calls)}"
        await on_event(
            self._event(
                current_session,
                turn,
                {"type": "turn.started", "question": question, "mode": "auto" if phase == "approve" else "plan"},
            )
        )
        if phase == "plan":
            self.last_plan_steps = [
                {"text": text, "status": "pending"} for text in self.fixture["plan_steps"]
            ]
            await on_event(
                self._event(
                    current_session,
                    turn,
                    {"type": "plan.updated", "steps": copy.deepcopy(self.last_plan_steps)},
                )
            )
            await on_event(
                self._event(
                    current_session,
                    turn,
                    {
                        "type": "turn.completed",
                        "answer": "조사 계획입니다.",
                        "usage": {"inputTokens": 1, "outputTokens": 1},
                        "durationMs": 1,
                    },
                )
            )
            return current_session

        for raw_event in self.fixture["events"]:
            event = copy.deepcopy(raw_event)
            run = event.pop("event_run", None)
            await on_event(self._event(current_session, turn, event, run=run))
        report = structured_report_fixture(
            analysis_type,
            model["model"],
            plan_texts=self.fixture["plan_steps"],
        )
        report["plan_execution"] = copy.deepcopy(self.fixture["expected_plan_execution"])
        await on_event(
            self._event(
                current_session,
                turn,
                {
                    "type": "turn.completed",
                    "answer": "병렬 계획 회귀 fixture 결과입니다.",
                    "report": report,
                    "sources": [
                        {
                            "n": 1,
                            "id": "e1",
                            "tool": "fixture",
                            "label": "결정적 fixture",
                            "subject": "fixture",
                            "source": "fixture",
                            "asOf": "2026-01-02",
                        }
                    ],
                    "usage": {"inputTokens": 2, "outputTokens": 2},
                    "durationMs": 2,
                },
            )
        )
        return current_session


def wait_for_state(client: TestClient, research_id: str, expected: str) -> dict:
    for _ in range(100):
        response = client.get(f"/api/research/{research_id}")
        assert response.status_code == 200
        payload = response.json()
        if payload["state"] == expected and not payload["active"]:
            return payload
        time.sleep(0.01)
    raise AssertionError(f"research did not reach {expected}")


def generate_report(client: TestClient, research_id: str) -> None:
    wait_for_state(client, research_id, "adjudication_ready")
    response = client.post(f"/api/research/{research_id}/generate-report", headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["report_ready"] is True
    wait_for_state(client, research_id, "ready_for_followup")


def stream_payloads(client: TestClient, research_id: str, **kwargs) -> list[dict]:
    response = client.get(f"/api/research/{research_id}/events", params={"once": "true", **kwargs})
    assert response.status_code == 200
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def start(
    client: TestClient,
    question: str = "NVDA를 분석해 줘",
    analysis_type: str = "comprehensive",
) -> str:
    response = client.post(
        "/api/research",
        json={"question": question, "model": "openai.gpt-5", "analysis_type": analysis_type},
        headers=HEADERS,
    )
    assert response.status_code == 202
    return response.json()["research_id"]


def normalize_report_fixture() -> tuple[dict, dict]:
    fixture_path = Path(__file__).parent / "fixtures" / "report-normalization-v1.0.2.json"
    script = r'''
import { readFileSync } from "node:fs";
import { normalizeModelReport } from "./engine/src/report-contract.ts";
const fixture = JSON.parse(readFileSync(process.argv[1], "utf8"));
console.log(JSON.stringify(normalizeModelReport(
  JSON.stringify(fixture.raw_report), fixture.analysis_type, fixture.sources,
  {reportDate: "2026-01-02", verifiedModel: "openai.gpt-5"}, fixture.execution_events,
)));
'''
    result = subprocess.run(
        [str(Path(__file__).parents[1] / "engine" / "node_modules" / ".bin" / "bun"), "-e", script, str(fixture_path)],
        cwd=Path(__file__).parents[1],
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(fixture_path.read_text()), json.loads(result.stdout)


def test_plan_revision_approval_and_follow_up_keep_one_upstream_session(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    engine.report_dates = ["2026-01-02", "2026-01-03"]
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        events = stream_payloads(client, research_id)
        assert any(item.get("event", {}).get("type") == "plan.updated" for item in events)

        response = client.post(
            f"/api/research/{research_id}/revise",
            json={"revision": "위험 요인을 먼저 검토해 줘"},
            headers=HEADERS,
        )
        assert response.status_code == 202
        wait_for_state(client, research_id, "awaiting_approval")

        response = client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        assert response.status_code == 202
        generate_report(client, research_id)
        events = stream_payloads(client, research_id)
        assert not any(
            item.get("event", {}).get("type") == "turn.completed"
            and "report" in item.get("event", {})
            for item in events
        )
        report_state = events[-1]
        assert report_state["state"] == "ready_for_followup"
        assert report_state["sources"][0]["source"] == "javascript:alert(1)"
        assert report_state["report"]["format"] == "C"
        assert list(report_state["report"]["sections"]) == [
            "executive_summary",
            "company_business_model",
            "industry_competition",
            "results_financial_condition",
            "valuation",
            "price_technical_analysis",
            "catalysts_and_risks",
            "monitoring_indicators",
        ]

        response = client.post(
            f"/api/research/{research_id}/follow-up",
            json={"question": "핵심 위험을 다시 설명해 줘"},
            headers=HEADERS,
        )
        assert response.status_code == 202
        wait_for_state(client, research_id, "awaiting_approval")
        assert [call["phase"] for call in engine.calls] == ["plan", "revise", "approve", "plan"]
        assert all(call["analysis_type"] == "comprehensive" for call in engine.calls)
        assert engine.calls[0]["session"] is None
        assert all(call["session"] == "fixture-session" for call in engine.calls[1:])

        research = client.app.state.research_manager.researches[research_id]
        assert research.question == "핵심 위험을 다시 설명해 줘"
        assert research.revisions == []
        assert research.approved_plan == []
        assert research.answer is None
        assert research.report is None
        assert research.sources == []
        assert research.adjudication is None
        assert research.adjudication_ready is False
        assert research.report_ready is False

        response = client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        assert response.status_code == 202
        generate_report(client, research_id)
        pdf = client.get(f"/api/research/{research_id}/pdf")
        assert pdf.status_code == 200
        assert "tradingagents-report-20260103-" in pdf.headers["content-disposition"]
        pdf_text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf.content)).pages)
        assert "작성일 2026-01-03" in pdf_text
        assert "작성일 2026-01-02" not in pdf_text
        assert "핵심 위험을 다시 설명해 줘" in pdf_text
        assert "위험 요인을 먼저 검토해 줘" not in pdf_text
        expected_sections = [
            "핵심 요약",
            "기업과 사업 모델",
            "산업 및 경쟁 구도",
            "실적 및 재무 상태",
            "밸류에이션",
            "가격 및 기술적 분석",
            "촉매와 위험",
            "모니터링 지표",
            "Sources",
        ]
        positions = [pdf_text.index(section) for section in expected_sections]
        assert positions == sorted(positions)
        assert "한국어 종합 분석 요약입니다. <script>alert(1)</script> [1]" in pdf_text
        assert "[1] 자료: NVDA <script>alert(1)</script>" in pdf_text


def test_approval_completion_waits_for_engine_settlement(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    engine.settle_gate = threading.Event()
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        research = client.app.state.research_manager.researches[research_id]
        cursor = research.events[-1].id
        assert client.post(f"/api/research/{research_id}/approve", headers=HEADERS).status_code == 202
        try:
            assert engine.completion_sent.wait(timeout=2)
            assert research.state == "running"
            assert research.active is True
            assert research.report is None
            unsettled = stream_payloads(client, research_id, after=cursor)
            assert not any(item.get("event", {}).get("type") == "turn.completed" for item in unsettled)
            assert not any(item.get("state") == "ready_for_followup" for item in unsettled)
        finally:
            engine.settle_gate.set()

        wait_for_state(client, research_id, "adjudication_ready")
        settled = stream_payloads(client, research_id, after=cursor)
        assert not any(item.get("event", {}).get("type") == "turn.completed" for item in settled)
        assert settled[-1]["state"] == "adjudication_ready"
        assert settled[-1]["adjudication_ready"] is True
        assert settled[-1]["report_ready"] is False
        assert "report" not in settled[-1]
        assert all(step["status"] in {"done", "skipped"} for step in settled[-1]["plan_steps"])
        assert client.get(f"/api/research/{research_id}/pdf").status_code == 409
        generate_report(client, research_id)


def test_mixed_adjudication_is_ready_before_report_and_uses_actual_events(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    engine.mixed_plan_outcomes = True
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        assert client.post(f"/api/research/{research_id}/approve", headers=HEADERS).status_code == 202
        status = wait_for_state(client, research_id, "adjudication_ready")
        assert status["adjudication_ready"] is True
        assert status["report_ready"] is False
        final = stream_payloads(client, research_id)[-1]
        assert final["state"] == "adjudication_ready"
        assert "report" not in final and "sources" not in final
        execution = final["adjudication"]["plan_execution"]
        assert {name: len(execution[name]) for name in execution} == {
            "approved_plan": 4,
            "completed_steps": 3,
            "failed_steps": 1,
            "capped_steps": 1,
            "skipped_steps": 1,
        }
        findings = final["adjudication"]["findings"]
        assert {
            disposition: sum(item["disposition"] == disposition for item in findings)
            for disposition in ("accepted", "rejected", "unverified")
        } == {"accepted": 8, "rejected": 1, "unverified": 2}
        assert any(item["original_text"] == "영업이익은 900% 증가했습니다." for item in findings)
        assert all(item["reason"] and item["actor"] and item["stage"] for item in findings)
        assert client.get(f"/api/research/{research_id}/pdf").status_code == 409
        assert client.post(
            f"/api/research/{research_id}/follow-up",
            json={"question": "아직 후속 질문 불가"},
            headers=HEADERS,
        ).status_code == 409
        generate_report(client, research_id)
        assert client.get(f"/api/research/{research_id}/pdf").status_code == 200


def test_parallel_plan_with_repeated_text_matches_typescript_and_reaches_adjudication(
    monkeypatch, tmp_path: Path
) -> None:
    fixture = json.loads(
        (Path(__file__).parent / "fixtures" / "parallel-plan-activity.json").read_text()
    )
    engine = ParallelPlanFixtureEngine(fixture)
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        assert client.post(f"/api/research/{research_id}/approve", headers=HEADERS).status_code == 202
        status = wait_for_state(client, research_id, "adjudication_ready")
        assert status["adjudication_ready"] is True
        final = stream_payloads(client, research_id)[-1]
        assert final["state"] == "adjudication_ready"
        assert final["adjudication"]["plan_execution"] == fixture["expected_plan_execution"]
        assert not any(
            event.get("type") == "web.error"
            for event in stream_payloads(client, research_id)
        )


def test_reverse_terminal_order_matches_typescript_start_order_and_reaches_adjudication(
    monkeypatch, tmp_path: Path
) -> None:
    fixture = json.loads(
        (Path(__file__).parent / "fixtures" / "terminal-order-activity.json").read_text()
    )
    engine = ParallelPlanFixtureEngine(fixture)
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        assert client.post(f"/api/research/{research_id}/approve", headers=HEADERS).status_code == 202
        wait_for_state(client, research_id, "adjudication_ready")
        final = stream_payloads(client, research_id)[-1]
        execution = final["adjudication"]["plan_execution"]
        assert execution == fixture["expected_plan_execution"]
        assert execution["failed_steps"][0]["detail"] == "먼저 시작한 도구"
        assert execution["capped_steps"][0]["detail"] == "먼저 시작한 에이전트"
        assert not any(event.get("type") == "web.error" for event in stream_payloads(client, research_id))


def test_live_shaped_invalid_summary_reaches_adjudication_without_web_error(
    monkeypatch, tmp_path: Path
) -> None:
    fixture, report = normalize_report_fixture()
    assert len(fixture["summary_text"]) == 145
    assert report["one_line_summary"] == {
        "text": fixture["summary_text"],
        "original_text": fixture["summary_text"],
        "disposition": "rejected",
        "reason": "한 줄 요약이 한 문장 한국어 형식을 충족하지 않아 평가에서 제외했습니다.",
        "actor": "계약 검증기",
        "stage": "근거 및 인용 평가",
        "source_ids": ["e1"],
        "plan_step": "미국 시장 자료와 기업 공시 종합",
        "plan_step_id": "plan-step-2",
        "unavailable": False,
    }
    assert len(report["sections"]) == 8
    assert all(
        item["disposition"] == "accepted"
        for items in report["sections"].values()
        for item in items
    )
    validated = validate_structured_report(
        report,
        sources=fixture["sources"],
        analysis_type="comprehensive",
        verified_model="openai.gpt-5",
    )
    assert validated == report

    engine = FixtureEngine()
    engine.report_override = report
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client, question="보고서 정규화", analysis_type="comprehensive")
        wait_for_state(client, research_id, "awaiting_approval")
        assert client.post(f"/api/research/{research_id}/approve", headers=HEADERS).status_code == 202
        state = wait_for_state(client, research_id, "adjudication_ready")
        assert state["adjudication_ready"] is True
        events = stream_payloads(client, research_id)
        assert not any(event.get("type") == "web.error" for event in events)
        assert events[-1]["adjudication"]["findings"][0]["disposition"] == "rejected"


def test_report_plan_outcomes_must_match_server_events(monkeypatch, tmp_path: Path, caplog) -> None:
    engine = FixtureEngine()
    engine.mismatched_plan_execution = True
    caplog.set_level("WARNING", logger="tradingagents_web.research")
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        assert client.post(f"/api/research/{research_id}/approve", headers=HEADERS).status_code == 202
        wait_for_state(client, research_id, "error")
        research = client.app.state.research_manager.researches[research_id]
        assert research.adjudication is None
        assert research.report is None
        assert client.get(f"/api/research/{research_id}/pdf").status_code == 409
    diagnostics = [
        record.getMessage()
        for record in caplog.records
        if record.name == "tradingagents_web.research"
    ]
    assert len(diagnostics) == 1
    assert "reason=plan_execution_mismatch" in diagnostics[0]
    assert "report_counts=" in diagnostics[0] and "manager_counts=" in diagnostics[0]
    assert "보고서가 만든 다른 실행 결과" not in diagnostics[0]
    assert "NVDA" not in diagnostics[0]


def test_changed_execution_plan_returns_to_user_approval(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    engine.change_plan_after_approval = True
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        assert client.post(f"/api/research/{research_id}/approve", headers=HEADERS).status_code == 202
        wait_for_state(client, research_id, "awaiting_approval")
        status = stream_payloads(client, research_id)[-1]
        assert status["state"] == "awaiting_approval"
        assert status["plan"] == ["새 범위 재검토", "보고서 구성"]
        assert status["adjudication_ready"] is False
        assert status["report_ready"] is False
        research = client.app.state.research_manager.researches[research_id]
        assert research.approved_plan_steps == []
        assert all(step["status"] == "pending" and "id" not in step for step in research.plan_steps)
        events = stream_payloads(client, research_id)
        assert any(event.get("type") == "web.notice" for event in events)
        assert not any(event.get("type") == "web.error" for event in events)


def test_delayed_terminal_events_keep_starting_plan_step(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    engine.mixed_plan_outcomes = True
    engine.delay_terminal_events = True
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        assert client.post(f"/api/research/{research_id}/approve", headers=HEADERS).status_code == 202
        wait_for_state(client, research_id, "adjudication_ready")
        final = stream_payloads(client, research_id)[-1]
        assert final["state"] == "adjudication_ready"
        execution = final["adjudication"]["plan_execution"]
        assert execution["failed_steps"][0]["plan_step_id"] == "plan-step-1"
        assert execution["failed_steps"][0]["detail"] == "NVDA daily price history"
        assert execution["capped_steps"][0]["plan_step_id"] == "plan-step-2"
        assert execution["capped_steps"][0]["detail"] == "Equity Research"


def test_reconnect_buffer_busy_rejection_and_cancel(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        first = client.get(f"/api/research/{research_id}/events", params={"once": "true"})
        ids = [int(line[4:]) for line in first.text.splitlines() if line.startswith("id: ")]
        assert ids
        reconnect = client.get(
            f"/api/research/{research_id}/events",
            params={"once": "true"},
            headers={"Last-Event-ID": str(ids[-2])},
        )
        replayed = [int(line[4:]) for line in reconnect.text.splitlines() if line.startswith("id: ")]
        assert replayed == [ids[-1]]

        client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        generate_report(client, research_id)
        client.post(
            f"/api/research/{research_id}/follow-up",
            json={"question": "중지 대기"},
            headers=HEADERS,
        )
        research = client.app.state.research_manager.researches[research_id]
        for index in range(501):
            research.events.append(
                StreamItem(research.next_event_id, {"event": {"type": "model.text.delta", "text": str(index)}})
            )
            research.next_event_id += 1
        replay = stream_payloads(client, research_id, after=1)
        assert replay[0] == {
            "type": "web.state",
            "state": "running",
            "phase": "plan",
            "adjudication_ready": False,
            "report_ready": False,
        }
        assert research.report is None
        response = client.post(
            f"/api/research/{research_id}/follow-up",
            json={"question": "동시에 실행"},
            headers=HEADERS,
        )
        assert response.status_code == 409
        response = client.post(f"/api/research/{research_id}/cancel", headers=HEADERS)
        assert response.status_code == 200
        assert response.json()["state"] == "cancelled"
        assert engine.cancelled is True


def test_bridge_errors_are_sanitized_and_resource_reads_need_cookie(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client, "오류 유발")
        wait_for_state(client, research_id, "error")
        text = client.get(f"/api/research/{research_id}/events", params={"once": "true"}).text
        assert "sentinel-private-provider-error" not in text
        assert "분석 엔진 요청을 완료하지 못했습니다" in text

        isolated = TestClient(client.app, base_url=ORIGIN)
        response = isolated.get(f"/api/research/{research_id}")
        assert response.status_code == 403


def test_malformed_report_discriminator_ends_turn_and_keeps_pdf_disabled(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    engine.invalid_report_format = True
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client, analysis_type="report")
        wait_for_state(client, research_id, "awaiting_approval")
        response = client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        assert response.status_code == 202
        wait_for_state(client, research_id, "error")
        research = client.app.state.research_manager.researches[research_id]
        assert research.report is None
        assert client.get(f"/api/research/{research_id}/pdf").status_code == 409
        events = stream_payloads(client, research_id)
        errors = [event for event in events if event.get("type") == "web.error"]
        assert errors == [{"type": "web.error", "message": "분석 엔진 요청을 완료하지 못했습니다."}]


def test_approval_without_structured_completion_ends_in_error(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    engine.omit_approval_completion = True
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client, analysis_type="report")
        wait_for_state(client, research_id, "awaiting_approval")
        client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        wait_for_state(client, research_id, "error")
        research = client.app.state.research_manager.researches[research_id]
        assert research.report is None
        assert client.get(f"/api/research/{research_id}/pdf").status_code == 409
        events = stream_payloads(client, research_id)
        assert any(event.get("type") == "web.error" for event in events)
        assert not any(event.get("state") == "ready_for_followup" for event in events)


def test_dangling_agent_activity_blocks_report_readiness(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    engine.omit_agent_completion = True
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        research = client.app.state.research_manager.researches[research_id]
        cursor = research.events[-1].id
        client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        wait_for_state(client, research_id, "error")
        assert research.report is None
        assert client.get(f"/api/research/{research_id}/pdf").status_code == 409
        events = stream_payloads(client, research_id, after=cursor)
        assert not any(item.get("event", {}).get("type") == "turn.completed" for item in events)
        assert not any(item.get("state") == "ready_for_followup" for item in events)


def test_dangling_tool_activity_blocks_report_readiness(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    engine.omit_tool_completion = True
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        research = client.app.state.research_manager.researches[research_id]
        cursor = research.events[-1].id
        client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        wait_for_state(client, research_id, "error")
        assert research.report is None
        assert client.get(f"/api/research/{research_id}/pdf").status_code == 409
        events = stream_payloads(client, research_id, after=cursor)
        assert not any(item.get("event", {}).get("type") == "turn.completed" for item in events)
        assert not any(item.get("state") == "ready_for_followup" for item in events)


def test_duplicate_approval_completion_blocks_report_readiness(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    engine.duplicate_approval_completion = True
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        research = client.app.state.research_manager.researches[research_id]
        cursor = research.events[-1].id
        client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        wait_for_state(client, research_id, "error")
        assert research.report is None
        assert client.get(f"/api/research/{research_id}/pdf").status_code == 409
        events = stream_payloads(client, research_id, after=cursor)
        assert not any(item.get("event", {}).get("type") == "turn.completed" for item in events)
        assert not any(item.get("state") == "ready_for_followup" for item in events)


def test_completion_followed_by_failure_never_exposes_report(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    engine.fail_after_approval_completion = True
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        research = client.app.state.research_manager.researches[research_id]
        cursor = research.events[-1].id
        client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        wait_for_state(client, research_id, "error")
        assert research.report is None
        assert research.answer is None
        assert research.sources == []
        assert client.get(f"/api/research/{research_id}/pdf").status_code == 409
        events = stream_payloads(client, research_id, after=cursor)
        assert any(item.get("event", {}).get("type") == "turn.failed" for item in events)
        assert not any(item.get("event", {}).get("type") == "turn.completed" for item in events)
        assert not any(item.get("state") == "ready_for_followup" for item in events)


def test_captured_failure_fixture_replays_through_api_and_pdf(monkeypatch, tmp_path: Path) -> None:
    fixture = live_failure_fixture()
    engine = FixtureEngine()
    engine.live_failure_fixture = fixture
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client, analysis_type=fixture["analysis_type"])
        wait_for_state(client, research_id, "awaiting_approval")
        client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        generate_report(client, research_id)

        research = client.app.state.research_manager.researches[research_id]
        assert research.report == fixture["normalized_report"]
        assert research.sources == fixture["sources"]
        events = stream_payloads(client, research_id)
        plan_statuses = [
            [step["status"] for step in item["event"]["steps"]]
            for item in events
            if item.get("event", {}).get("type") == "plan.updated"
        ]
        assert plan_statuses == [
            [step["status"] for step in transition["steps"]]
            for transition in fixture["plan_transitions"]
        ]
        approval_events = [
            item["event"] for item in events
            if item.get("event", {}).get("type") in {
                "plan.updated", "notice", "agent.capped"
            }
        ]
        assert any(
            event["type"] == "plan.updated" and all(step["status"] == "done" for step in event["steps"])
            for event in approval_events
        )
        assert any(event["type"] == "notice" and event.get("code") == "cap_steps" for event in approval_events)
        assert any(event["type"] == "agent.capped" for event in approval_events)
        final = events[-1]
        assert final["state"] == "ready_for_followup"
        assert [step["status"] for step in final["plan_steps"]] == ["done"] * 6
        assert {item["status"] for item in final["activity"]} == {"done", "failed", "capped"}

        response = client.get(f"/api/research/{research_id}/pdf")
        assert response.status_code == 200
        pdf_text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(response.content)).pages)
        summary = fixture["normalized_report"]["sections"]["executive_summary"]
        assert "핵심 요약" in pdf_text
        assert summary[0]["text"] in pdf_text
        assert "AWS 매출은 전년 동기 대비 39% 증가" in pdf_text
        assert len(re.findall(r"\[([0-9, ]+)\]", pdf_text.split("Sources", 1)[0])) > 0
        assert all(f"[{source['n']}]" in pdf_text for source in fixture["sources"])


def test_progress_events_replace_lone_surrogates_and_replay_valid_unicode(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    engine.tool_summary = "완료 😀 \ud83d"
    engine.tool_args = {"\ud83d": "😀"}
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        generate_report(client, research_id)
        events = stream_payloads(client, research_id)
        summaries = [
            item["event"]["summary"]
            for item in events
            if item.get("event", {}).get("type") == "tool.completed"
        ]
        assert summaries == ["완료 😀 �"]
        calls = [item["event"] for item in events if item.get("event", {}).get("type") == "tool.called"]
        assert calls[0]["args"] == {"�": "😀"}
        assert any(item.get("report") for item in events if item.get("state") == "ready_for_followup")
        replay = stream_payloads(client, research_id, after=0)
        assert any(item.get("event", {}).get("summary") == "완료 😀 �" for item in replay)


def test_verified_model_and_closed_analysis_type_are_enforced(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        response = client.post(
            "/api/research",
            json={
                "question": "NVDA를 분석해 줘",
                "model": "openai.gpt-5-mini",
                "analysis_type": "comprehensive",
            },
            headers=HEADERS,
        )
        assert response.status_code == 409
        assert engine.calls == []

        response = client.post(
            "/api/research",
            json={"question": "NVDA", "model": "openai.gpt-5", "analysis_type": "summary"},
            headers=HEADERS,
        )
        assert response.status_code == 422

        research_id = start(client, analysis_type="report")
        wait_for_state(client, research_id, "awaiting_approval")
        assert engine.calls[0]["analysis_type"] == "report"
        response = client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        assert response.status_code == 202
        generate_report(client, research_id)
        research = client.app.state.research_manager.researches[research_id]
        assert research.report["format"] == "A"
        assert list(research.report["sections"]) == [
            "key_metrics",
            "investment_thesis",
            "upside_factors",
            "key_risks",
        ]
        assert research.report["metadata"]["verified_model"] == "openai.gpt-5"


def test_stream_restores_state_after_each_replay_overrun() -> None:
    async def scenario() -> tuple[str, str]:
        manager = ResearchManager(FixtureEngine())
        research = Research(
            id="replay",
            owner="owner",
            question="후속 계획",
            model={"model": "openai.gpt-5"},
            analysis_type="comprehensive",
            state="running",
            phase="plan",
        )
        for index in range(501):
            await research.publish({"event": {"type": "model.text.delta", "text": str(index)}})
        stream = manager.stream(research, after=0)
        assert await anext(stream) == "retry: 1500\n\n"
        first_snapshot = await anext(stream)
        for index in range(501, 1002):
            await research.publish({"event": {"type": "model.text.delta", "text": str(index)}})
        second_snapshot = await anext(stream)
        await stream.aclose()
        return first_snapshot, second_snapshot

    first, second = asyncio.run(scenario())
    assert '"type":"web.state","state":"running","phase":"plan"' in first
    assert '"type":"web.state","state":"running","phase":"plan"' in second
    assert first.startswith("id: 501\n")
    assert second.startswith("id: 1002\n")


def test_inactive_research_retention_is_bounded(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        client.app.state.research_manager.max_inactive = 2
        research_ids = []
        for question in ("첫 번째", "두 번째", "세 번째"):
            research_id = start(client, question)
            wait_for_state(client, research_id, "awaiting_approval")
            research_ids.append(research_id)

        assert client.get(f"/api/research/{research_ids[0]}").status_code == 404
        assert client.get(f"/api/research/{research_ids[1]}").status_code == 200
        assert client.get(f"/api/research/{research_ids[2]}/events", params={"once": "true"}).status_code == 200
        assert engine.purge_count == 1
        assert engine.deleted_sessions == ["fixture-session"]


def test_duplicate_start_does_not_purge_running_instance_sessions(monkeypatch, tmp_path: Path) -> None:
    running_engine = FixtureEngine()
    duplicate_engine = FixtureEngine()
    running_client = configured_client(monkeypatch, tmp_path, running_engine)
    duplicate_client = configured_client(monkeypatch, tmp_path, duplicate_engine)

    with running_client as running:
        running.get("/")
        research_id = start(running)
        wait_for_state(running, research_id, "awaiting_approval")

        with pytest.raises(InstanceAlreadyRunning), duplicate_client:
            pass

        assert duplicate_engine.purge_count == 0
        assert running.get(f"/api/research/{research_id}").status_code == 200

    replacement_engine = FixtureEngine()
    with configured_client(monkeypatch, tmp_path, replacement_engine):
        assert replacement_engine.purge_count == 1


def test_report_contract_rejects_ambiguous_sources_dates_and_invalid_adjudication() -> None:
    source = {"n": 1, "id": "e1", "tool": "market_data", "label": "NVDA", "source": "fixture"}
    report = structured_report_fixture("report", "openai.gpt-5")

    duplicate_number = {**source, "id": "e2"}
    duplicate_id = {**source, "n": 2}
    for sources in ([source, duplicate_number], [source, duplicate_id]):
        with pytest.raises(ReportContractError):
            validate_structured_report(report, sources=sources, analysis_type="report")

    for invalid_date in ("2026-W01-5", "20260102"):
        invalid = copy.deepcopy(report)
        invalid["metadata"]["report_date"] = invalid_date
        with pytest.raises(ReportContractError):
            validate_structured_report(invalid, sources=[source], analysis_type="report")

    accepted = report["sections"]["investment_thesis"][0]
    for invalid_text in (
        "전각 인용 [２]", "혼합 인용 [1, e2]", "중첩 근거 [예[e99]]",
        "미완성 번호 [99", "범위 번호 [1–99]", "[1]",
    ):
        invalid = copy.deepcopy(report)
        invalid["sections"]["investment_thesis"][0]["text"] = invalid_text
        with pytest.raises(ReportContractError):
            validate_structured_report(invalid, sources=[source], analysis_type="report")

    self_declared = copy.deepcopy(report)
    self_declared["sections"]["investment_thesis"][0]["source_ids"] = []
    with pytest.raises(ReportContractError, match="채택 항목"):
        validate_structured_report(self_declared, sources=[source], analysis_type="report")

    hidden_verdict = copy.deepcopy(report)
    hidden_verdict["sections"]["investment_thesis"][0]["disposition"] = "approved"
    with pytest.raises(ReportContractError, match="평가 상태"):
        validate_structured_report(hidden_verdict, sources=[source], analysis_type="report")

    bad_reason = copy.deepcopy(report)
    bad_reason["sections"]["investment_thesis"][0]["reason"] = "accepted"
    with pytest.raises(ReportContractError, match="평가 사유"):
        validate_structured_report(bad_reason, sources=[source], analysis_type="report")

    bad_summary = copy.deepcopy(report)
    bad_summary["one_line_summary"]["text"] = "첫 문장입니다. 둘째 문장입니다. [1]"
    bad_summary["one_line_summary"]["original_text"] = "첫 문장입니다. 둘째 문장입니다. [e1]"
    with pytest.raises(ReportContractError, match="한 줄 요약"):
        validate_structured_report(bad_summary, sources=[source], analysis_type="report")

    bad_step = copy.deepcopy(report)
    bad_step["sections"]["investment_thesis"][0]["plan_step_id"] = "plan-step-99"
    with pytest.raises(ReportContractError, match="계획 단계"):
        validate_structured_report(bad_step, sources=[source], analysis_type="report")

    unsupported = copy.deepcopy(report)
    unsupported_item = unsupported["sections"]["investment_thesis"][0]
    unsupported_item["text"] = "영업이익은 900% 늘었다"
    unsupported_item["original_text"] = "영업이익은 900% 늘었다"
    with pytest.raises(ReportContractError, match="수치 항목"):
        validate_structured_report(unsupported, sources=[source], analysis_type="report")

    supported = copy.deepcopy(report)
    supported_item = supported["sections"]["investment_thesis"][0]
    supported_item["text"] = "매출은 12.5% 늘었다. [1]"
    supported_item["original_text"] = "매출은 12.5% 늘었다. [e1]"
    assert validate_structured_report(supported, sources=[source], analysis_type="report") == supported

    rejected = copy.deepcopy(report)
    rejected_item = rejected["sections"]["investment_thesis"][0]
    rejected_item.update(
        text="영업이익은 900% 늘었다",
        original_text="영업이익은 900% 늘었다",
        disposition="rejected",
        reason="수치 주장을 뒷받침하는 출처를 확인할 수 없어 평가에서 제외했습니다.",
        source_ids=[],
        unavailable=False,
    )
    assert validate_structured_report(rejected, sources=[source], analysis_type="report") == rejected
    assert rejected_item["original_text"] == "영업이익은 900% 늘었다"

    invalid_unicode = copy.deepcopy(report)
    invalid_unicode["sections"]["investment_thesis"][0]["original_text"] = "깨짐 \ud800"
    with pytest.raises(ReportContractError):
        validate_structured_report(invalid_unicode, sources=[source], analysis_type="report")

    assert accepted["actor"] == "계약 검증기"
    assert accepted["stage"] == "근거 및 인용 평가"

def test_event_envelope_validation_rejects_malformed_known_events() -> None:
    valid = {
        "v": 1,
        "seq": 0,
        "ts": "2026-01-02T15:04:05.000Z",
        "session": "fixture-session",
        "turn": "t1",
        "event": {"type": "plan.updated", "steps": [{"text": "자료 조사", "status": "pending"}]},
    }
    assert validate_event_envelope(valid) is valid
    malformed = {**valid, "event": {"type": "plan.updated", "steps": [{"text": 7, "status": "pending"}]}}
    try:
        validate_event_envelope(malformed)
    except BridgeError:
        pass
    else:
        raise AssertionError("malformed plan event was accepted")

    source = {
        "n": 1,
        "id": "e1",
        "tool": "market_data",
        "label": "NVDA",
        "source": "fixture",
    }
    completion = {
        **valid,
        "event": {
            "type": "turn.completed",
            "answer": "검증 [1]",
            "report": structured_report_fixture("report", "openai.gpt-5"),
            "sources": [source],
            "usage": {"inputTokens": 1, "outputTokens": 1},
            "durationMs": 1,
        },
    }
    assert validate_event_envelope(completion) is completion
    completion["event"]["report"]["format"] = "B"
    with pytest.raises(BridgeError):
        validate_event_envelope(completion)
    completion["event"]["report"]["format"] = []
    with pytest.raises(BridgeError):
        validate_event_envelope(completion)


def test_coordination_event_validation_is_closed_and_bounded() -> None:
    envelope = {
        "v": 1,
        "seq": 0,
        "ts": "2026-01-02T15:04:05.000Z",
        "session": "fixture-session",
        "turn": "t1",
        "event": {
            "type": "tool.coordination",
            "call": "call-1",
            "state": "waiting_cooldown",
            "attempt": 1,
            "waitMs": 500,
            "code": "cooldown",
        },
    }
    assert validate_event_envelope(envelope) is envelope
    sentinels = {
        "quotaIdentity": "identity-sentinel",
        "accountId": "account-sentinel",
        "apiKey": "key-sentinel",
        "question": "question-sentinel",
        "requestArgs": {"symbol": "request-sentinel"},
        "url": "https://url-sentinel.invalid/private",
        "sourceContent": "source-sentinel",
    }
    for field, sentinel in sentinels.items():
        with pytest.raises(BridgeError):
            validate_event_envelope(
                {**envelope, "event": {**envelope["event"], field: sentinel}}
            )
    for invalid in (
        {**envelope["event"], "state": "failed"},
        {**envelope["event"], "attempt": 5},
        {**envelope["event"], "waitMs": 600_001},
    ):
        with pytest.raises(BridgeError):
            validate_event_envelope({**envelope, "event": invalid})

    completed = {
        **envelope,
        "event": {
            "type": "tool.completed",
            "call": "call-1",
            "summary": "재시도 후 완료",
            "result": "success",
            "attempts": 2,
            "waitMs": 500,
        },
    }
    completed["event"].update(attempts=25, waitMs=1_200_000)
    assert validate_event_envelope(completed) is completed
    completed["event"]["attempts"] = 10_001
    with pytest.raises(BridgeError):
        validate_event_envelope(completed)
    completed["event"].update(result="final_failure", attempts=2, waitMs=500)
    with pytest.raises(BridgeError):
        validate_event_envelope(completed)

    failed = {
        **envelope,
        "event": {
            "type": "tool.failed",
            "call": "call-1",
            "result": "deadline_exceeded",
            "attempts": 2,
            "waitMs": 500,
            "error": {"kind": "timeout", "message": "private upstream detail"},
        },
    }
    assert validate_event_envelope(failed) is failed
    for result in ("success", "budget_skipped", "cache_hit"):
        with pytest.raises(BridgeError):
            validate_event_envelope(
                {**failed, "event": {**failed["event"], "result": result}}
            )
    with pytest.raises(BridgeError):
        validate_event_envelope(
            {**failed, "event": {**failed["event"], "url": "https://private.invalid"}}
        )


def test_retry_success_keeps_wait_metrics_without_plan_failure(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
    engine.coordination_events = [
        {"type": "tool.coordination", "call": "call-1", "state": "queued", "attempt": 0},
        {
            "type": "tool.coordination",
            "call": "call-1",
            "state": "waiting_quota",
            "attempt": 1,
            "waitMs": 1250,
            "code": "quota",
        },
        {
            "type": "tool.coordination",
            "call": "call-1",
            "state": "waiting_cooldown",
            "attempt": 1,
            "waitMs": 1400,
            "code": "cooldown",
        },
        {
            "type": "tool.coordination",
            "call": "call-1",
            "state": "retry_wait",
            "attempt": 1,
            "waitMs": 1500,
            "code": "rate_limited",
        },
    ]
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        assert client.post(f"/api/research/{research_id}/approve", headers=HEADERS).status_code == 202
        wait_for_state(client, research_id, "adjudication_ready")
        events = stream_payloads(client, research_id)
        states = [
            item["event"]["state"]
            for item in events
            if item.get("event", {}).get("type") == "tool.coordination"
        ]
        assert states == ["queued", "waiting_quota", "waiting_cooldown", "retry_wait"]
        final = events[-1]
        tool = next(item for item in final["activity"] if item["kind"] == "tool")
        assert tool["status"] == "done"
        assert tool["terminal_result"] == "success"
        assert tool["coordination_state"] == "retry_wait"
        assert tool["attempts"] == 2
        assert tool["wait_ms"] == 1500
        assert tool["event"]["label"] == "NVDA daily price history"
        assert final["adjudication"]["plan_execution"]["failed_steps"] == []
        assert not any(item.get("event", {}).get("type") == "tool.failed" for item in events)


@pytest.mark.parametrize("terminal_result", ["cancelled", "deadline_exceeded", "final_failure"])
def test_terminal_coordination_results_are_sanitized_and_replayed(
    monkeypatch, tmp_path: Path, terminal_result: str
) -> None:
    engine = FixtureEngine()
    engine.mixed_plan_outcomes = True
    engine.tool_failure_result = terminal_result
    engine.coordination_events = [
        {
            "type": "tool.coordination",
            "call": "call-1",
            "state": "waiting_cooldown",
            "attempt": 1,
            "waitMs": 1250,
            "code": "cooldown",
        }
    ]
    with configured_client(monkeypatch, tmp_path, engine) as client:
        client.get("/")
        research_id = start(client)
        wait_for_state(client, research_id, "awaiting_approval")
        assert client.post(f"/api/research/{research_id}/approve", headers=HEADERS).status_code == 202
        wait_for_state(client, research_id, "adjudication_ready")
        final = stream_payloads(client, research_id)[-1]
        tool = next(item for item in final["activity"] if item["kind"] == "tool")
        assert tool["status"] == "failed"
        assert tool["terminal_result"] == terminal_result
        assert tool["coordination_state"] == "waiting_cooldown"
        assert tool["event"]["label"] == "NVDA daily price history"
        assert tool["event"]["error"]["message"] == "분석 단계에서 오류가 발생했습니다."
        assert "captured tool failure" not in json.dumps(final, ensure_ascii=False)
        execution = final["adjudication"]["plan_execution"]
        assert len(execution["failed_steps"]) == 1
