# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

import re
from pathlib import Path

from fastapi.testclient import TestClient
from tradingagents_web.app import ORIGIN, create_app
from tradingagents_web.bridge import BridgeError

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "app" / "tradingagents_web" / "static"


class RejectingVerifier:
    def verify_tauric(self, candidate: str) -> None:
        raise BridgeError("rejected")

    def verify_model(self, candidate: str, base_url: str, model: str) -> None:
        raise BridgeError("rejected")


class IdleEngine:
    async def stream_turn(self, **_kwargs):
        raise BridgeError("unused")

    async def delete_session(self, _session):
        return None

    async def purge_sessions(self):
        return None

    async def cancel_all(self):
        return None


def test_static_client_uses_text_only_rendering_and_no_browser_storage() -> None:
    javascript = (STATIC / "app.js").read_text(encoding="utf-8")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    forbidden = (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "localStorage",
        "sessionStorage",
        "eval(",
        "window.open(",
    )
    for token in forbidden:
        assert token not in javascript
    assert "textContent" in javascript
    assert "createElement" in javascript
    assert "activityStatusLabel" in javascript
    assert 'retry_wait")' in javascript
    assert "quotaIdentity" not in javascript
    assert "accountId" not in javascript
    assert "sourceContent" not in javascript
    assert "numberCitations" not in javascript
    assert "renderReport(payload.report, payload.sources || [])" in javascript
    assert 'payload.state === "adjudication_ready"' in javascript
    assert "text-decoration-line:line-through" in (STATIC / "styles.css").read_text(encoding="utf-8")
    assert "data-section=\"sources\"" in html
    assert 'id="report-metadata"' in html
    assert 'id="report-sections"' in html
    assert "window.location.assign(`/api/research/${encodeURIComponent(state.researchId)}/pdf`)" in javascript
    assert not re.search(r"\son[a-z]+\s*=", html, re.IGNORECASE)
    assert "<script src=\"/app.js\" defer></script>" in html
    assert "<style" not in html


def test_untrusted_sources_are_never_assigned_to_navigation_properties() -> None:
    javascript = (STATIC / "app.js").read_text(encoding="utf-8")
    assert ".href =" not in javascript
    assert ".src =" not in javascript
    assert "setAttribute(\"href\"" not in javascript
    assert "setAttribute('href'" not in javascript
    assert "javascript:" not in javascript


def test_static_assets_have_strict_headers_and_no_inline_script(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("TRADINGAGENTS_WEB_HOME", str(tmp_path))
    app = create_app(verifier=RejectingVerifier(), research_engine=IdleEngine())
    with TestClient(app, base_url=ORIGIN) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        csp = response.headers["content-security-policy"]
        assert "default-src 'self'" in csp
        assert "object-src 'none'" in csp
        assert "unsafe-inline" not in csp
        assert client.get("/app.js").status_code == 200
        assert client.get("/styles.css").status_code == 200
        assert client.get("/icons.svg").status_code == 200
