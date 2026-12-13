# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path

import pytest
from endpoint_cases import REJECTED_ENDPOINTS
from fastapi.testclient import TestClient
from tradingagents_web.app import ORIGIN, REQUEST_HEADER, create_app
from tradingagents_web.bridge import BridgeError, validate_event_envelope
from tradingagents_web.private_file import write_private_json


class RejectingVerifier:
    def verify_tauric(self, candidate: str) -> None:
        raise BridgeError("rejected")

    def verify_model(self, candidate: str, base_url: str, model: str) -> None:
        raise BridgeError("rejected")


class RecordingVerifier(RejectingVerifier):
    def __init__(self) -> None:
        self.called = False

    def verify_model(self, candidate: str, base_url: str, model: str) -> None:
        self.called = True
        super().verify_model(candidate, base_url, model)


class SavingVerifier:
    def __init__(self, home: Path) -> None:
        self.home = home

    def verify_tauric(self, candidate: str) -> None:
        write_private_json(self.home / "credentials.json", {"tauric": candidate})

    def verify_model(self, candidate: str, base_url: str, model: str) -> None:
        write_private_json(
            self.home / "credentials.json",
            {"model": candidate, "modelEndpoint": base_url, "modelName": model},
        )


def client(monkeypatch, tmp_path: Path, verifier=None) -> TestClient:
    monkeypatch.setenv("TRADINGAGENTS_WEB_HOME", str(tmp_path))
    return TestClient(create_app(verifier=verifier or RejectingVerifier()), base_url=ORIGIN)


def mutation_headers() -> dict[str, str]:
    return {"Origin": ORIGIN, REQUEST_HEADER: "1"}


def test_foreign_host_and_origin_are_rejected(monkeypatch, tmp_path: Path) -> None:
    with client(monkeypatch, tmp_path) as local:
        assert local.get("/api/settings", headers={"Host": "evil.example"}).status_code == 403
        local.get("/api/settings")
        payload = {"candidate": "sentinel-secret-value"}
        assert local.post("/api/settings/tauric", json=payload).status_code == 403
        assert local.post(
            "/api/settings/tauric",
            json=payload,
            headers={"Origin": "https://evil.example", REQUEST_HEADER: "1"},
        ).status_code == 403


def test_mutation_requires_cookie_and_custom_header(monkeypatch, tmp_path: Path) -> None:
    with client(monkeypatch, tmp_path) as local:
        payload = {"candidate": "sentinel-secret-value"}
        assert local.post("/api/settings/tauric", json=payload, headers=mutation_headers()).status_code == 403
        response = local.get("/api/settings")
        assert "HttpOnly" in response.headers["set-cookie"]
        assert "SameSite=strict" in response.headers["set-cookie"]
        assert local.post(
            "/api/settings/tauric", json=payload, headers={"Origin": ORIGIN}
        ).status_code == 403


def test_failed_candidate_is_not_saved_or_reflected(monkeypatch, tmp_path: Path, capsys) -> None:
    sentinel = "sentinel-secret-value"
    with client(monkeypatch, tmp_path) as local:
        local.get("/api/settings")
        response = local.post(
            "/api/settings/tauric",
            json={"candidate": sentinel},
            headers=mutation_headers(),
        )
    assert response.status_code == 400
    assert sentinel not in response.text
    assert not (tmp_path / "credentials.json").exists()
    captured = capsys.readouterr()
    assert sentinel not in captured.out
    assert sentinel not in captured.err


def test_success_exposes_only_fixed_mask(monkeypatch, tmp_path: Path) -> None:
    sentinel = "sentinel-secret-value"
    monkeypatch.setenv("TRADINGAGENTS_WEB_HOME", str(tmp_path))
    with TestClient(create_app(verifier=SavingVerifier(tmp_path)), base_url=ORIGIN) as local:
        local.get("/api/settings")
        response = local.post(
            "/api/settings/model",
            json={
                "candidate": sentinel,
                "base_url": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
                "model": "openai.gpt-5",
            },
            headers=mutation_headers(),
        )
    assert response.status_code == 200
    assert sentinel not in response.text
    assert response.json()["model"]["mask"] == "••••••••"
    assert response.json()["model"]["configured"] is True
    assert response.json()["model"]["models"] == ["openai.gpt-5"]
    assert "endpoint" not in response.json()["model"]


def test_validation_errors_do_not_echo_body(monkeypatch, tmp_path: Path) -> None:
    sentinel = "short-secret-sentinel"
    with client(monkeypatch, tmp_path) as local:
        local.get("/api/settings")
        response = local.post(
            "/api/settings/model",
            json={"candidate": sentinel, "base_url": "https://evil.example", "model": "x"},
            headers=mutation_headers(),
        )
    assert response.status_code == 422
    assert sentinel not in response.text


@pytest.mark.parametrize("endpoint", REJECTED_ENDPOINTS)
def test_malicious_endpoint_never_reaches_credential_verifier(
    monkeypatch, tmp_path: Path, endpoint: str
) -> None:
    sentinel = "sentinel-model-secret"
    verifier = RecordingVerifier()
    with client(monkeypatch, tmp_path, verifier=verifier) as local:
        local.get("/api/settings")
        response = local.post(
            "/api/settings/model",
            json={"candidate": sentinel, "base_url": endpoint, "model": "openai.gpt-5"},
            headers=mutation_headers(),
        )
    assert response.status_code == 422
    assert sentinel not in response.text
    assert verifier.called is False
    assert not (tmp_path / "credentials.json").exists()


def test_sensitive_coordination_fields_are_rejected_without_reflection(capsys) -> None:
    base = {
        "v": 1,
        "seq": 0,
        "ts": "2026-01-02T15:04:05.000Z",
        "session": "fixture-session",
        "turn": "t1",
        "event": {
            "type": "tool.coordination",
            "call": "call-1",
            "state": "queued",
            "attempt": 0,
        },
    }
    sentinels = {
        "quotaIdentity": "opaque-identity-sentinel",
        "accountId": "raw-account-sentinel",
        "apiKey": "raw-key-sentinel",
        "question": "private-question-sentinel",
        "requestArgs": "full-request-sentinel",
        "url": "https://private-url-sentinel.invalid/path",
        "sourceContent": "private-source-sentinel",
    }
    for field, sentinel in sentinels.items():
        try:
            validate_event_envelope(
                {**base, "event": {**base["event"], field: sentinel}}
            )
        except BridgeError as error:
            assert sentinel not in str(error)
        else:
            raise AssertionError(f"sensitive coordination field was accepted: {field}")
    captured = capsys.readouterr()
    for sentinel in sentinels.values():
        assert sentinel not in captured.out
        assert sentinel not in captured.err
