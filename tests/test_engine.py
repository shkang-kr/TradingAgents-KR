# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

import json
import os
import stat
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engine" / "dist-bin" / "tradingagents-web-engine"


def test_self_test_emits_complete_schema_v1_flow() -> None:
    result = subprocess.run([str(ENGINE), "self-test"], text=True, capture_output=True, check=True)
    events = [json.loads(line) for line in result.stdout.splitlines()]
    assert events and all(event["v"] == 1 for event in events)
    types = [event["event"]["type"] for event in events]
    assert types.count("plan.updated") == 2
    assert "tool.called" in types and "tool.completed" in types
    completed = [event for event in events if event["event"]["type"] == "turn.completed"]
    approved = [event["event"] for event in completed if event["event"].get("report")]
    assert len(approved) == 1
    assert approved[0]["report"]["format"] == "C"
    assert approved[0]["report"]["metadata"]["verified_model"] == "deterministic-self-test"
    assert "[1]" in approved[0]["answer"] and "[e1]" not in approved[0]["answer"]
    assert approved[0].get("sources")
    assert events[-2]["event"]["type"] == "turn.started"
    assert result.stderr == ""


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
