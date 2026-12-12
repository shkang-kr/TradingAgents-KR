# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

import asyncio
import json
import os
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
from tradingagents_web.report_contract import (
    UNAVAILABLE_TEXT,
    validate_structured_report,
)
from tradingagents_web.research import ResearchManager

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engine" / "dist-bin" / "tradingagents-web-engine"


def test_self_test_emits_complete_schema_v1_flow() -> None:
    result = subprocess.run([str(ENGINE), "self-test"], text=True, capture_output=True, check=True)
    events = [validate_event_envelope(json.loads(line)) for line in result.stdout.splitlines()]
    assert events and all(event["v"] == 1 for event in events)
    types = [event["event"]["type"] for event in events]
    assert types.count("plan.updated") == 2
    assert "tool.called" in types and "tool.completed" in types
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


def test_typescript_blank_normalization_passes_python_contract() -> None:
    script = r'''
import { normalizeModelReport } from "./engine/src/report-contract.ts";
const raw = {
  schema_version: 1,
  format: "A",
  metadata: { company: "NVIDIA", ticker: "NVDA" },
  sections: {
    key_metrics: [{ label: "검증", value: "100" }],
    investment_thesis: [{ text: "깨짐 \uD800 정상 😀" }],
    upside_factors: [{ text: "상승" }],
    key_risks: [{ text: "\u0085" }],
  },
};
console.log(JSON.stringify(normalizeModelReport(
  JSON.stringify(raw), "report", [], { reportDate: "2026-01-02", verifiedModel: "verified-model" }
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
    validated = validate_structured_report(
        report,
        sources=[],
        analysis_type="report",
        verified_model="verified-model",
    )
    assert validated["sections"]["key_risks"] == [{"text": UNAVAILABLE_TEXT, "unavailable": True}]
    assert validated["sections"]["investment_thesis"][0]["text"] == "깨짐 � 정상 😀"
    json.dumps({"event": {"report": validated}}, ensure_ascii=False).encode("utf-8")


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
    "schema_version": 1,
    "format": "A",
    "metadata": {
        "company": "NVIDIA",
        "ticker": "NVDA",
        "report_date": "2026-01-02",
        "verified_model": "verified-model",
    },
    "sections": {
        "key_metrics": [{"label": "검증", "value": text, "unavailable": False}],
        "investment_thesis": [{"text": text, "unavailable": False}],
        "upside_factors": [{"text": "상승", "unavailable": False}],
        "key_risks": [{"text": "위험", "unavailable": False}],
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
