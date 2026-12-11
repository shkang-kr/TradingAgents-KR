# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import hmac
import secrets
from typing import Protocol

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response

from .bridge import BridgeError, EngineBridge
from .paths import state_home
from .settings import ModelCandidate, SettingsStore, TauricCandidate

HOST = "127.0.0.1"
PORT = 8765
ORIGIN = f"http://{HOST}:{PORT}"
EXPECTED_HOST = f"{HOST}:{PORT}"
SESSION_COOKIE = "tradingagents_web_session"
REQUEST_HEADER = "X-TradingAgents-Web-Request"


class Verifier(Protocol):
    def verify_tauric(self, candidate: str) -> None: ...
    def verify_model(self, candidate: str, base_url: str, model: str) -> None: ...


def create_app(*, verifier: Verifier | None = None) -> FastAPI:
    app = FastAPI(title="TradingAgents Web", docs_url=None, redoc_url=None, openapi_url=None)
    home = state_home()
    store = SettingsStore(home)
    bridge = verifier or EngineBridge(home)
    session_token = secrets.token_urlsafe(32)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, _error: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": "요청 형식이 올바르지 않습니다"}, status_code=422)

    @app.middleware("http")
    async def local_boundary(request: Request, call_next):  # type: ignore[no-untyped-def]
        if request.headers.get("host") != EXPECTED_HOST:
            response: Response = JSONResponse({"detail": "허용되지 않은 요청입니다"}, status_code=403)
        elif request.method not in {"GET", "HEAD", "OPTIONS"} and not _valid_mutation(request, session_token):
            response = JSONResponse({"detail": "허용되지 않은 요청입니다"}, status_code=403)
        else:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.get("/", response_class=HTMLResponse)
    async def landing(response: Response) -> str:
        _set_session(response, session_token)
        return "<!doctype html><html lang='ko'><meta charset='utf-8'><title>TradingAgents Web</title><body><h1>TradingAgents Web</h1></body></html>"

    @app.get("/api/settings")
    async def get_settings(response: Response) -> dict[str, object]:
        _set_session(response, session_token)
        return store.public()

    @app.post("/api/settings/tauric")
    async def save_tauric(payload: TauricCandidate) -> dict[str, object]:
        candidate = payload.candidate.get_secret_value()
        try:
            bridge.verify_tauric(candidate)
        except BridgeError:
            return JSONResponse({"detail": "Tauric 키를 확인하지 못했습니다"}, status_code=400)
        return store.public()

    @app.post("/api/settings/model")
    async def save_model(payload: ModelCandidate) -> dict[str, object]:
        candidate = payload.candidate.get_secret_value()
        endpoint = str(payload.base_url).rstrip("/")
        try:
            bridge.verify_model(candidate, endpoint, payload.model)
        except BridgeError:
            return JSONResponse({"detail": "Bedrock 자격 증명을 확인하지 못했습니다"}, status_code=400)
        store.save_model_metadata(endpoint=endpoint, model=payload.model)
        return store.public()

    return app


def _valid_mutation(request: Request, token: str) -> bool:
    supplied = request.cookies.get(SESSION_COOKIE, "")
    return (
        request.headers.get("origin") == ORIGIN
        and request.headers.get(REQUEST_HEADER) == "1"
        and bool(supplied)
        and hmac.compare_digest(supplied, token)
    )


def _set_session(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        samesite="strict",
        secure=False,
        path="/",
    )
