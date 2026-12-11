# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

import io
import json
import time
from pathlib import Path

import pytest
from fake_engine import FixtureEngine, structured_report_fixture
from fastapi.testclient import TestClient
from pypdf import PdfReader
from tradingagents_web.app import ORIGIN, REQUEST_HEADER, create_app
from tradingagents_web.bridge import BridgeError, validate_event_envelope
from tradingagents_web.instance_lock import InstanceAlreadyRunning
from tradingagents_web.private_file import write_private_json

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


def wait_for_state(client: TestClient, research_id: str, expected: str) -> dict:
    for _ in range(100):
        response = client.get(f"/api/research/{research_id}")
        assert response.status_code == 200
        payload = response.json()
        if payload["state"] == expected and not payload["active"]:
            return payload
        time.sleep(0.01)
    raise AssertionError(f"research did not reach {expected}")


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


def test_plan_revision_approval_and_follow_up_keep_one_upstream_session(monkeypatch, tmp_path: Path) -> None:
    engine = FixtureEngine()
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
        wait_for_state(client, research_id, "ready_for_followup")
        events = stream_payloads(client, research_id)
        completed = [item["event"] for item in events if item.get("event", {}).get("type") == "turn.completed"]
        assert completed[-1]["sources"][0]["source"] == "javascript:alert(1)"
        assert completed[-1]["answer"].endswith("[1]")
        assert "[e1]" not in completed[-1]["answer"]
        assert completed[-1]["report"]["format"] == "C"
        assert list(completed[-1]["report"]["sections"]) == [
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

        response = client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        assert response.status_code == 202
        wait_for_state(client, research_id, "ready_for_followup")
        pdf = client.get(f"/api/research/{research_id}/pdf")
        assert pdf.status_code == 200
        pdf_text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf.content)).pages)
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
        wait_for_state(client, research_id, "ready_for_followup")
        client.post(
            f"/api/research/{research_id}/follow-up",
            json={"question": "중지 대기"},
            headers=HEADERS,
        )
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
        wait_for_state(client, research_id, "ready_for_followup")
        research = client.app.state.research_manager.researches[research_id]
        assert research.report["format"] == "A"
        assert list(research.report["sections"]) == [
            "key_metrics",
            "investment_thesis",
            "upside_factors",
            "key_risks",
        ]
        assert research.report["metadata"]["verified_model"] == "openai.gpt-5"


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
