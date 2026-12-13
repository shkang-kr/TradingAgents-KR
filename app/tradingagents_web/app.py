# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import hmac
import io
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Protocol

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .bridge import BridgeError, EngineBridge
from .instance_lock import InstanceLock
from .paths import state_home
from .pdf import ReportContent, build_report_pdf
from .research import (
    ResearchBusy,
    ResearchEngine,
    ResearchManager,
    ResearchNotFound,
    ResearchStateError,
)
from .settings import ModelCandidate, PdfPreferences, SettingsStore, TauricCandidate

HOST = "127.0.0.1"
PORT = 8765
ORIGIN = f"http://{HOST}:{PORT}"
EXPECTED_HOST = f"{HOST}:{PORT}"
SESSION_COOKIE = "tradingagents_web_session"
REQUEST_HEADER = "X-TradingAgents-Web-Request"
STATIC = Path(__file__).resolve().parent / "static"


class Verifier(Protocol):
    def verify_tauric(self, candidate: str) -> None: ...
    def verify_model(self, candidate: str, base_url: str, model: str) -> None: ...


class ResearchQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=10_000)
    model: str = Field(min_length=1, max_length=200)
    analysis_type: Literal["report", "comprehensive"]

    @field_validator("question", "model")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("값을 입력해 주세요")
        return value


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(min_length=1, max_length=10_000)

    @field_validator("revision")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("수정 내용을 입력해 주세요")
        return value


class FollowUp(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=10_000)

    @field_validator("question")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("후속 질문을 입력해 주세요")
        return value


def create_app(
    *,
    verifier: Verifier | None = None,
    research_engine: ResearchEngine | None = None,
) -> FastAPI:
    home = state_home()
    store = SettingsStore(home)
    engine = EngineBridge(home)
    credential_verifier = verifier or engine
    manager = ResearchManager(research_engine or engine)
    instance_lock = InstanceLock(home / "instance.lock")
    session_token = secrets.token_urlsafe(32)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):  # type: ignore[no-untyped-def]
        instance_lock.acquire()
        try:
            await manager.start()
            try:
                yield
            finally:
                await manager.close()
        finally:
            instance_lock.release()

    app = FastAPI(
        title="TradingAgents-KR Web",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.research_manager = manager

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
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; connect-src 'self'; img-src 'self'; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/")
    async def landing() -> FileResponse:
        response = FileResponse(STATIC / "index.html", media_type="text/html")
        _set_session(response, session_token)
        return response

    @app.get("/styles.css")
    async def styles() -> FileResponse:
        return FileResponse(STATIC / "styles.css", media_type="text/css")

    @app.get("/app.js")
    async def javascript() -> FileResponse:
        return FileResponse(STATIC / "app.js", media_type="text/javascript")

    @app.get("/icons.svg")
    async def icons() -> FileResponse:
        return FileResponse(STATIC / "icons.svg", media_type="image/svg+xml")

    @app.get("/api/settings")
    async def get_settings(response: Response) -> dict[str, object]:
        _set_session(response, session_token)
        return store.public()

    @app.post("/api/settings/pdf")
    async def save_pdf_preferences(payload: PdfPreferences) -> dict[str, object]:
        store.save_pdf_preferences(payload)
        return store.public()

    @app.post("/api/settings/tauric")
    async def save_tauric(payload: TauricCandidate) -> dict[str, object]:
        candidate = payload.candidate.get_secret_value()
        try:
            credential_verifier.verify_tauric(candidate)
        except BridgeError:
            return JSONResponse({"detail": "Tauric 키를 확인하지 못했습니다"}, status_code=400)
        return store.public()

    @app.post("/api/settings/model")
    async def save_model(payload: ModelCandidate) -> dict[str, object]:
        candidate = payload.candidate.get_secret_value()
        endpoint = str(payload.base_url).rstrip("/")
        try:
            credential_verifier.verify_model(candidate, endpoint, payload.model)
        except BridgeError:
            return JSONResponse({"detail": "Bedrock 자격 증명을 확인하지 못했습니다"}, status_code=400)
        store.save_model_metadata(endpoint=endpoint, model=payload.model)
        return store.public()

    @app.post("/api/research", status_code=202)
    async def new_research(request: Request, payload: ResearchQuestion) -> dict[str, str]:
        owner = _session_owner(request, session_token)
        model = store.research_model(payload.model)
        if model is None:
            raise HTTPException(status_code=409, detail="설정에서 확인한 모델만 사용할 수 있습니다")
        research = await manager.create(
            owner=owner,
            question=payload.question,
            model=model,
            analysis_type=payload.analysis_type,
        )
        return {"research_id": research.id, "state": research.state}

    @app.get("/api/research/{research_id}")
    async def research_status(request: Request, research_id: str) -> dict[str, object]:
        research = _owned_research(request, manager, research_id, session_token)
        return {
            "research_id": research.id,
            "state": research.state,
            "active": research.active,
            "adjudication_ready": research.adjudication_ready,
            "report_ready": research.report_ready,
        }

    @app.get("/api/research/{research_id}/events")
    async def research_events(
        request: Request,
        research_id: str,
        after: int = 0,
        once: bool = False,
    ) -> StreamingResponse:
        research = _owned_research(request, manager, research_id, session_token)
        header = request.headers.get("last-event-id")
        if header is not None:
            try:
                after = max(after, int(header))
            except ValueError:
                raise HTTPException(status_code=400, detail="이벤트 식별자가 올바르지 않습니다") from None
        return StreamingResponse(
            manager.stream(research, after, once=once),
            media_type="text/event-stream",
            headers={"X-Accel-Buffering": "no"},
        )

    @app.get("/api/research/{research_id}/pdf")
    async def research_pdf(request: Request, research_id: str) -> StreamingResponse:
        research = _owned_research(request, manager, research_id, session_token)
        if research.state != "ready_for_followup" or not research.report_ready or research.report is None:
            raise HTTPException(status_code=409, detail="보고서가 완성된 뒤 PDF를 만들 수 있습니다")
        preferences = store.pdf_preferences()
        model = research.model.get("model")
        content = ReportContent(
            question=research.question,
            model=model if isinstance(model, str) else "알 수 없음",
            analysis_type=research.analysis_type,
            created_at=research.created_at,
            approved_scope=research.approved_plan,
            revisions=research.revisions,
            report=research.report,
            sources=research.sources,
        )
        try:
            payload = build_report_pdf(
                content,
                include_cover=preferences.include_cover,
                include_approved_scope=preferences.include_approved_scope,
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        report_date = research.report["metadata"]["report_date"].replace("-", "")
        filename = f"tradingagents-report-{report_date}-{research.id[:8]}.pdf"
        return StreamingResponse(
            io.BytesIO(payload),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.post("/api/research/{research_id}/revise", status_code=202)
    async def revise_research(request: Request, research_id: str, payload: Revision) -> dict[str, str]:
        research = _owned_research(request, manager, research_id, session_token)
        await _research_action(manager.revise(research, payload.revision))
        return {"research_id": research.id, "state": research.state}

    @app.post("/api/research/{research_id}/approve", status_code=202)
    async def approve_research(request: Request, research_id: str) -> dict[str, str]:
        research = _owned_research(request, manager, research_id, session_token)
        await _research_action(manager.approve(research))
        return {"research_id": research.id, "state": research.state}

    @app.post("/api/research/{research_id}/generate-report")
    async def generate_report(request: Request, research_id: str) -> dict[str, object]:
        research = _owned_research(request, manager, research_id, session_token)
        await _research_action(manager.generate_report(research))
        return {
            "research_id": research.id,
            "state": research.state,
            "report_ready": research.report_ready,
        }

    @app.post("/api/research/{research_id}/follow-up", status_code=202)
    async def follow_up(request: Request, research_id: str, payload: FollowUp) -> dict[str, str]:
        research = _owned_research(request, manager, research_id, session_token)
        await _research_action(manager.follow_up(research, payload.question))
        return {"research_id": research.id, "state": research.state}

    @app.post("/api/research/{research_id}/cancel")
    async def cancel_research(request: Request, research_id: str) -> dict[str, str]:
        research = _owned_research(request, manager, research_id, session_token)
        await _research_action(manager.cancel(research))
        return {"research_id": research.id, "state": research.state}

    return app


async def _research_action(action) -> None:  # type: ignore[no-untyped-def]
    try:
        await action
    except ResearchBusy:
        raise HTTPException(status_code=409, detail="이 세션에서 다른 분석이 실행 중입니다") from None
    except ResearchStateError:
        raise HTTPException(status_code=409, detail="현재 단계에서는 요청을 처리할 수 없습니다") from None


def _owned_research(
    request: Request,
    manager: ResearchManager,
    research_id: str,
    token: str,
):
    owner = _session_owner(request, token)
    try:
        return manager.get(research_id, owner)
    except ResearchNotFound:
        raise HTTPException(status_code=404, detail="리서치를 찾을 수 없습니다") from None


def _session_owner(request: Request, token: str) -> str:
    supplied = request.cookies.get(SESSION_COOKIE, "")
    if not supplied or not hmac.compare_digest(supplied, token):
        raise HTTPException(status_code=403, detail="허용되지 않은 요청입니다")
    return supplied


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
