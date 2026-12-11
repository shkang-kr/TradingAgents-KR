# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import io
import time
import warnings
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fake_engine import FixtureEngine
from fastapi.testclient import TestClient
from pypdf import PdfReader
from tradingagents_web.app import ORIGIN, REQUEST_HEADER, create_app
from tradingagents_web.pdf import ReportContent, build_report_pdf
from tradingagents_web.private_file import write_private_json

HEADERS = {"Origin": ORIGIN, REQUEST_HEADER: "1"}


class Verifier:
    def verify_tauric(self, candidate: str) -> None:
        return None

    def verify_model(self, candidate: str, base_url: str, model: str) -> None:
        return None


def _wait(client: TestClient, research_id: str, expected: str) -> None:
    for _ in range(100):
        payload = client.get(f"/api/research/{research_id}").json()
        if payload["state"] == expected and not payload["active"]:
            return
        time.sleep(0.01)
    raise AssertionError(f"research did not reach {expected}")


def _font_names(reader: PdfReader) -> set[str]:
    names: set[str] = set()
    for page in reader.pages:
        fonts = page["/Resources"].get("/Font", {})
        for font in fonts.values():
            names.add(str(font.get_object().get("/BaseFont", "")))
    return names


def test_pdf_download_is_a4_embeds_fonts_and_never_writes_report(monkeypatch, tmp_path: Path) -> None:
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setenv("TRADINGAGENTS_WEB_HOME", str(state))
    write_private_json(
        state / "credentials.json",
        {
            "model": "fixture-secret",
            "modelEndpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
            "modelName": "openai.gpt-5",
        },
    )
    write_private_json(
        state / "settings.json",
        {
            "model_endpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
            "model": "openai.gpt-5",
            "pdf_include_cover": True,
            "pdf_include_approved_scope": True,
        },
    )
    engine = FixtureEngine()
    with TestClient(create_app(verifier=Verifier(), research_engine=engine), base_url=ORIGIN) as client:
        client.get("/")
        response = client.post(
            "/api/research",
            json={
                "question": "NVDA를 한국어로 분석해 줘",
                "model": "openai.gpt-5",
                "analysis_type": "comprehensive",
            },
            headers=HEADERS,
        )
        research_id = response.json()["research_id"]
        _wait(client, research_id, "awaiting_approval")
        client.post(
            f"/api/research/{research_id}/revise",
            json={"revision": "하방 위험을 포함해 줘"},
            headers=HEADERS,
        )
        _wait(client, research_id, "awaiting_approval")
        client.post(f"/api/research/{research_id}/approve", headers=HEADERS)
        _wait(client, research_id, "ready_for_followup")

        before = {path.relative_to(tmp_path) for path in tmp_path.rglob("*")}
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            response = client.get(f"/api/research/{research_id}/pdf")
        after = {path.relative_to(tmp_path) for path in tmp_path.rglob("*")}

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith('attachment; filename="tradingagents-report-')
    assert before == after
    assert not captured

    reader = PdfReader(io.BytesIO(response.content))
    first_page = reader.pages[0]
    assert float(first_page.mediabox.width) == pytest.approx(595.28, abs=0.1)
    assert float(first_page.mediabox.height) == pytest.approx(841.89, abs=0.1)
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "NVDA를 한국어로 분석해 줘" in text
    assert "수정된 범위: 하방 위험을 포함해 줘" in text
    assert "한국어 종합 분석 요약입니다" in text
    assert "[1]" in text
    assert "[e1]" not in text
    font_names = _font_names(reader)
    assert any("NanumGothic" in name for name in font_names)
    assert any("Bold" in name for name in font_names)


def test_pdf_preferences_and_missing_glyph_replacement() -> None:
    content = ReportContent(
        question="미국 주식 분석",
        model="openai.gpt-5",
        analysis_type="comprehensive",
        created_at=datetime(2026, 1, 2, tzinfo=UTC),
        approved_scope=["승인된 범위"],
        revisions=["수정 사항"],
        answer="한국어 결과",
        sources=[{"n": 1, "label": "자료", "source": "example.com"}],
    )
    reader = PdfReader(io.BytesIO(build_report_pdf(content, include_cover=False, include_approved_scope=False)))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "리서치 보고서" not in text
    assert "승인된 범위" not in text
    assert "한국어 결과" in text

    replacement_reader = PdfReader(
        io.BytesIO(
            build_report_pdf(
                ReportContent(
                    question="이모지 😀도 포함",
                    model=content.model,
                    analysis_type=content.analysis_type,
                    created_at=content.created_at,
                    approved_scope=[],
                    revisions=[],
                    answer="한국어 결과 😀",
                    sources=[],
                )
            )
        )
    )
    replacement_text = "\n".join(page.extract_text() or "" for page in replacement_reader.pages)
    assert "이모지 □도 포함" in replacement_text
    assert "한국어 결과 □" in replacement_text
    assert "😀" not in replacement_text
