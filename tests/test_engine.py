# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

import asyncio
import json
import os
import re
import stat
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from tradingagents_web.bridge import (
    MAX_JSONL_FRAME_BYTES,
    BridgeError,
    EngineBridge,
    validate_event_envelope,
)
from tradingagents_web.private_file import write_private_json
from tradingagents_web.report_contract import (
    UNAVAILABLE_TEXT,
    validate_structured_report,
)
from tradingagents_web.research import UNCONFIRMED_PLAN_STEP_REASON, ResearchManager

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engine" / "dist-bin" / "tradingagents-web-engine"


def test_self_test_emits_complete_schema_v1_flow() -> None:
    result = subprocess.run([str(ENGINE), "self-test"], text=True, capture_output=True, check=True)
    events = [validate_event_envelope(json.loads(line)) for line in result.stdout.splitlines()]
    assert events and all(event["v"] == 1 for event in events)
    types = [event["event"]["type"] for event in events]
    assert types.count("plan.updated") >= 5
    assert "tool.called" in types and "tool.completed" in types
    assert "tool.failed" in types and "agent.capped" in types
    completed = [event for event in events if event["event"]["type"] == "turn.completed"]
    approved = [event["event"] for event in completed if event["event"].get("report")]
    assert len(approved) == 1
    assert approved[0]["report"]["format"] == "C"
    assert approved[0]["report"]["metadata"]["verified_model"] == "deterministic-self-test"
    assert approved[0]["report"]["metadata"]["company"] == "NVIDIA [2]"
    assert "[1]" in approved[0]["answer"] and "[e1]" not in approved[0]["answer"]
    assert len(approved[0].get("sources", [])) == 2
    assert events[-2]["event"]["type"] == "turn.started"
    assert result.stderr == ""


def test_deterministic_subprocess_reaches_dashboard_and_report_gate(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TRADINGAGENTS_WEB_ENGINE_SELF_TEST", "1")
    write_private_json(
        tmp_path / "credentials.json",
        {
            "model": "sentinel-model-secret",
            "modelEndpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
            "modelName": "openai.gpt-5",
        },
    )

    async def scenario() -> tuple[str, bool, bool, list[dict]]:
        manager = ResearchManager(EngineBridge(tmp_path, executable=ENGINE))
        await manager.start()
        research = await manager.create(
            owner="owner",
            question="NVDA를 종합 분석해 줘",
            model={
                "model": "openai.gpt-5",
                "baseURL": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
            },
            analysis_type="comprehensive",
        )
        assert research.task is not None
        await research.task
        await manager.revise(research, "위험 요인을 먼저 검토해 줘")
        assert research.task is not None
        await research.task
        approved_steps = [dict(step) for step in research.plan_steps]
        await manager.approve(research)
        assert research.task is not None
        await research.task
        assert research.state == "adjudication_ready"
        assert research.adjudication_ready is True
        assert research.report_ready is False
        assert research.adjudication is not None
        assert research.report is not None
        assert research.adjudication["plan_execution"] == research.report["plan_execution"]
        skipped = research.adjudication["plan_execution"]["skipped_steps"]
        assert skipped == [
            {
                "plan_step_id": "plan-step-3",
                "plan_step": "가치 평가",
                "detail": "가치 평가",
                "reason": UNCONFIRMED_PLAN_STEP_REASON,
                "actor": "조사 에이전트",
                "stage": "리서치 실행",
            }
        ]
        assert research.plan_steps[2]["status"] == "skipped"
        assert research.plan_steps[2]["reason"] == UNCONFIRMED_PLAN_STEP_REASON
        assert [step["id"] for step in research.plan_steps] == [
            f"plan-step-{index}" for index in range(1, 5)
        ]
        assert [step["text"] for step in research.plan_steps] == [
            step["text"] for step in approved_steps
        ]
        await manager.generate_report(research)
        result = (
            research.state,
            research.adjudication_ready,
            research.report_ready,
            [item.data for item in research.events],
        )
        await manager.close()
        return result

    state, adjudication_ready, report_ready, events = asyncio.run(scenario())
    assert state == "ready_for_followup"
    assert adjudication_ready is True
    assert report_ready is True
    assert any(event.get("state") == "adjudication_ready" for event in events)
    assert events[-1]["state"] == "ready_for_followup"


def test_typescript_blank_normalization_passes_python_contract() -> None:
    script = r'''
import { normalizeModelReport } from "./engine/src/report-contract.ts";
const raw = {
  schema_version: 2,
  format: "A",
  metadata: { company: "NVIDIA", ticker: "NVDA" },
  one_line_summary: { text: "검증된 한 줄 요약입니다. [e1]", plan_step: "보고서 구성" },
  sections: {
    key_metrics: [{ label: "검증", value: "100 [e1]", plan_step: "보고서 구성" }],
    investment_thesis: [{ text: "깨짐 \uD800 정상 😀 [e1]", plan_step: "보고서 구성" }],
    upside_factors: [{ text: "상승 [e1]", plan_step: "보고서 구성" }],
    key_risks: [{ text: "\u0085", plan_step: "보고서 구성" }],
  },
};
const sources = [{n: 1, id: "e1", tool: "fixture", label: "fixture", source: "fixture"}];
const events = [
  {type: "plan.updated", steps: [{text: "보고서 구성", status: "active"}]},
  {type: "plan.updated", steps: [{text: "보고서 구성", status: "done"}]},
];
console.log(JSON.stringify(normalizeModelReport(
  JSON.stringify(raw), "report", sources, { reportDate: "2026-01-02", verifiedModel: "verified-model" }, events
)));
'''
    result = subprocess.run(
        [str(ROOT / "engine" / "node_modules" / ".bin" / "bun"), "-e", script],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=True,
    )
    report = json.loads(result.stdout)
    source = {"n": 1, "id": "e1", "tool": "fixture", "label": "fixture", "source": "fixture"}
    validated = validate_structured_report(
        report,
        sources=[source],
        analysis_type="report",
        verified_model="verified-model",
    )
    risk = validated["sections"]["key_risks"][0]
    assert risk["text"] == UNAVAILABLE_TEXT
    assert risk["disposition"] == "unverified"
    assert validated["sections"]["investment_thesis"][0]["text"] == "깨짐 � 정상 😀 [1]"
    json.dumps({"event": {"report": validated}}, ensure_ascii=False).encode("utf-8")


def test_typescript_and_python_accept_same_canonical_mixed_payload() -> None:
    script = r'''
import { readFileSync } from "node:fs";
import { normalizeModelReport } from "./engine/src/report-contract.ts";
const fixture = JSON.parse(readFileSync("./tests/fixtures/research-adjudication-mixed.json", "utf8"));
for (const [format, analysisType] of [["A", "report"], ["C", "comprehensive"]]) {
  const report = normalizeModelReport(
    JSON.stringify(fixture.raw_reports[format]), analysisType, fixture.sources,
    {reportDate: "2026-01-02", verifiedModel: "verified-model"}, fixture.execution_events,
  );
  console.log(JSON.stringify(report));
}
'''
    result = subprocess.run(
        [str(ROOT / "engine" / "node_modules" / ".bin" / "bun"), "-e", script],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=True,
    )
    fixture = json.loads((ROOT / "tests" / "fixtures" / "research-adjudication-mixed.json").read_text())
    reports = [json.loads(line) for line in result.stdout.splitlines()]
    for report, analysis_type in zip(reports, ("report", "comprehensive"), strict=True):
        validated = validate_structured_report(
            report,
            sources=fixture["sources"],
            analysis_type=analysis_type,
            verified_model="verified-model",
        )
        assert validated["one_line_summary"]["disposition"] == "accepted"
        assert "\n" not in validated["one_line_summary"]["text"]
        assert re.search(r"\[[0-9, ]+\]", validated["one_line_summary"]["text"])
        items = [item for section in validated["sections"].values() for item in section]
        assert {item["disposition"] for item in items} == {"accepted", "rejected", "unverified"}
        assert all(item["original_text"] is not None for item in items)
        assert [item["actor"] for item in items] == ["계약 검증기"] * len(items)


def _frame_engine(tmp_path: Path, text_size: int) -> Path:
    executable = tmp_path / f"frame-engine-{text_size}.py"
    executable.write_text(
        """#!/usr/bin/env python3
import json
import sys
command = json.loads(sys.stdin.readline())
event = {
    "v": 1,
    "seq": 0,
    "ts": "2026-01-02T15:04:05+00:00",
    "session": "frame-session",
    "turn": "t1",
    "event": {
        "type": "plan.updated",
        "steps": [{"text": "x" * TEXT_SIZE, "status": "pending"}],
    },
}
print(json.dumps({"ok": True, "requestId": command["requestId"], "event": event}, ensure_ascii=False))
print(json.dumps({"ok": True, "requestId": command["requestId"], "session": "frame-session", "done": True}))
""".replace("TEXT_SIZE", str(text_size)),
        encoding="utf-8",
    )
    executable.chmod(0o755)
    return executable


def _completion_frame_engine(tmp_path: Path, text_size: int) -> Path:
    executable = tmp_path / "completion-frame-engine.py"
    executable.write_text(
        """#!/usr/bin/env python3
import json
import sys
command = json.loads(sys.stdin.readline())
text = "x" * TEXT_SIZE
report = {
    "schema_version": 2,
    "format": "A",
    "metadata": {
        "company": "NVIDIA",
        "ticker": "NVDA",
        "report_date": "2026-01-02",
        "verified_model": "verified-model",
    },
    "plan_execution": {
        "approved_plan": [{"id": "plan-step-1", "text": "보고서 구성"}],
        "completed_steps": [{
            "plan_step_id": "plan-step-1", "plan_step": "보고서 구성", "detail": "보고서 구성",
            "reason": None, "actor": "조사 에이전트", "stage": "리서치 실행",
        }],
        "failed_steps": [], "capped_steps": [], "skipped_steps": [],
    },
    "one_line_summary": {
        "text": "확인되지 않음: 주장을 확인할 근거가 제공되지 않았습니다.",
        "original_text": None, "disposition": "unverified",
        "reason": "주장을 확인할 근거가 제공되지 않았습니다.", "actor": "계약 검증기",
        "stage": "근거 및 인용 평가", "source_ids": [], "plan_step": "보고서 구성",
        "plan_step_id": "plan-step-1", "unavailable": True,
    },
    "sections": {
        "key_metrics": [{
            "label": "검증", "value": text, "original_text": "검증: " + text,
            "original_label": "검증", "original_value": text,
            "disposition": "unverified", "reason": "주장을 확인할 근거가 제공되지 않았습니다.",
            "actor": "계약 검증기", "stage": "근거 및 인용 평가", "source_ids": [],
            "plan_step": "보고서 구성", "plan_step_id": "plan-step-1", "unavailable": True,
        }],
        "investment_thesis": [{
            "text": text, "original_text": text, "disposition": "unverified",
            "reason": "주장을 확인할 근거가 제공되지 않았습니다.", "actor": "계약 검증기",
            "stage": "근거 및 인용 평가", "source_ids": [], "plan_step": "보고서 구성",
            "plan_step_id": "plan-step-1", "unavailable": True,
        }],
        "upside_factors": [{
            "text": "상승", "original_text": "상승", "disposition": "unverified",
            "reason": "주장을 확인할 근거가 제공되지 않았습니다.", "actor": "계약 검증기",
            "stage": "근거 및 인용 평가", "source_ids": [], "plan_step": "보고서 구성",
            "plan_step_id": "plan-step-1", "unavailable": True,
        }],
        "key_risks": [{
            "text": "위험", "original_text": "위험", "disposition": "unverified",
            "reason": "주장을 확인할 근거가 제공되지 않았습니다.", "actor": "계약 검증기",
            "stage": "근거 및 인용 평가", "source_ids": [], "plan_step": "보고서 구성",
            "plan_step_id": "plan-step-1", "unavailable": True,
        }],
    },
}
event = {
    "v": 1,
    "seq": 0,
    "ts": "2026-01-02T15:04:05+00:00",
    "session": "frame-session",
    "turn": "t1",
    "event": {"type": "turn.completed", "answer": text, "report": report, "sources": []},
}
print(json.dumps({"ok": True, "requestId": command["requestId"], "event": event}, ensure_ascii=False))
print(json.dumps({"ok": True, "requestId": command["requestId"], "session": "frame-session", "done": True}))
""".replace("TEXT_SIZE", str(text_size)),
        encoding="utf-8",
    )
    executable.chmod(0o755)
    return executable


def _stream_frame(executable: Path, tmp_path: Path) -> tuple[str, list[dict]]:
    events: list[dict] = []

    async def run() -> str:
        bridge = EngineBridge(tmp_path, executable=executable)

        async def collect(event: dict) -> None:
            events.append(event)

        return await bridge.stream_turn(
            request_id="frame-request",
            question="프레임 검증",
            phase="plan",
            analysis_type="report",
            model={"model": "verified-model", "baseURL": "https://example.com"},
            session=None,
            on_event=collect,
        )

    return asyncio.run(run()), events


def test_bridge_accepts_valid_completion_frames_above_default_reader_limit(tmp_path: Path) -> None:
    session, events = _stream_frame(_completion_frame_engine(tmp_path, 70_000), tmp_path)
    assert session == "frame-session"
    event = events[0]["event"]
    assert event["type"] == "turn.completed"
    assert len(event["answer"]) == 70_000
    assert len(event["report"]["sections"]["investment_thesis"][0]["text"]) == 70_000


def test_bridge_rejects_frames_above_contract_limit_and_stops_child(tmp_path: Path) -> None:
    executable = _frame_engine(tmp_path, MAX_JSONL_FRAME_BYTES + 100_000)
    with pytest.raises(BridgeError):
        _stream_frame(executable, tmp_path)

    async def run_research() -> tuple[str, bool, list[dict]]:
        manager = ResearchManager(EngineBridge(tmp_path, executable=executable))
        research = await manager.create(
            owner="owner",
            question="큰 프레임",
            model={"model": "verified-model", "baseURL": "https://example.com"},
            analysis_type="report",
        )
        assert research.task is not None
        await research.task
        return research.state, research.active, [item.data for item in research.events]

    state, active, events = asyncio.run(run_research())
    assert state == "error"
    assert active is False
    assert any(event.get("type") == "web.error" for event in events)
    assert events[-1] == {"type": "web.state", "state": "error", "phase": "plan"}


def test_session_cleanup_commands_remove_private_research_history(tmp_path: Path) -> None:
    session = "019b7e8a-1234-7abc-8def-123456789abc"
    sessions = tmp_path / "sessions"
    sessions.mkdir(mode=0o700)
    log = sessions / f"{session}.jsonl"
    log.write_text(
        json.dumps({"kind": "session", "id": session, "created": "2026-01-02T15:04:05.000Z"}) + "\n",
        encoding="utf-8",
    )
    log.chmod(0o600)
    environment = os.environ.copy()
    environment["TRADINGAGENTS_WEB_HOME"] = str(tmp_path)
    result = subprocess.run(
        [str(ENGINE)],
        input=json.dumps({"command": "purge-sessions"}) + "\n",
        text=True,
        capture_output=True,
        env=environment,
        check=True,
    )
    assert json.loads(result.stdout)["ok"] is True
    assert not log.exists()
    assert not list(sessions.glob("*.jsonl"))


def test_model_key_is_saved_only_after_authenticated_success(tmp_path: Path) -> None:
    sentinel = "sentinel-model-secret"

    class Handler(BaseHTTPRequestHandler):
        succeed = False

        def do_POST(self):
            expected = f"Bearer {sentinel}"
            self.send_response(200 if self.succeed and self.headers.get("Authorization") == expected else 401)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, _format, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        environment = os.environ.copy()
        environment.update(
            TRADINGAGENTS_WEB_HOME=str(tmp_path),
            TRADINGAGENTS_WEB_TEST_ALLOW_ENDPOINT="1",
        )
        command = json.dumps(
            {
                "command": "verify-model",
                "candidate": sentinel,
                "baseURL": f"http://127.0.0.1:{server.server_port}",
                "model": "test-model",
            }
        ) + "\n"
        failed = subprocess.run(
            [str(ENGINE)], input=command, text=True, capture_output=True, env=environment, check=True
        )
        assert json.loads(failed.stdout)["ok"] is False
        assert not (tmp_path / "credentials.json").exists()
        Handler.succeed = True
        succeeded = subprocess.run(
            [str(ENGINE)], input=command, text=True, capture_output=True, env=environment, check=True
        )
        assert json.loads(succeeded.stdout)["ok"] is True
        assert sentinel not in succeeded.stdout
        credentials = tmp_path / "credentials.json"
        assert stat.S_IMODE(tmp_path.stat().st_mode) == 0o700
        assert stat.S_IMODE(credentials.stat().st_mode) == 0o600
        stored = json.loads(credentials.read_text())
        assert stored["modelProfiles"] == [
            {
                "apiKey": sentinel,
                "endpoint": f"http://127.0.0.1:{server.server_port}",
                "model": "test-model",
            }
        ]

        second_command = json.dumps(
            {
                "command": "verify-model",
                "candidate": sentinel,
                "baseURL": f"http://127.0.0.1:{server.server_port}",
                "model": "second-test-model",
            }
        ) + "\n"
        second = subprocess.run(
            [str(ENGINE)], input=second_command, text=True, capture_output=True, env=environment, check=True
        )
        assert json.loads(second.stdout)["ok"] is True
        stored = json.loads(credentials.read_text())
        assert [profile["model"] for profile in stored["modelProfiles"]] == [
            "test-model",
            "second-test-model",
        ]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
