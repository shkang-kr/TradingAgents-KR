# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import copy
import io
import json
import re
import time
import warnings
from datetime import UTC, datetime
from pathlib import Path

import pytest
import tradingagents_web.pdf as pdf_module
from fake_engine import FixtureEngine, structured_report_fixture
from fastapi.testclient import TestClient
from live_failure_fixture import live_failure_fixture
from pypdf import PdfReader
from reportlab.lib.styles import ParagraphStyle
from tradingagents_web.app import ORIGIN, REQUEST_HEADER, create_app
from tradingagents_web.pdf import ReportContent, _rejected_paragraph, build_report_pdf
from tradingagents_web.private_file import write_private_json
from tradingagents_web.report_contract import UNAVAILABLE_TEXT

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


def _pdf_text(payload: bytes) -> tuple[PdfReader, str]:
    reader = PdfReader(io.BytesIO(payload))
    return reader, "\n".join(page.extract_text() or "" for page in reader.pages)


def _content(analysis_type: str) -> ReportContent:
    model = "openai.gpt-5"
    return ReportContent(
        question="미국 주식 분석",
        model=model,
        analysis_type=analysis_type,
        created_at=datetime(2026, 1, 2, tzinfo=UTC),
        approved_scope=["승인된 범위"],
        revisions=["수정 사항"],
        report=structured_report_fixture(analysis_type, model),
        sources=[
            {
                "n": 1,
                "id": "e1",
                "label": "NVDA <script>alert(1)</script>",
                "subject": "NVDA-SUBJECT",
                "tool": "market_data",
                "source": "javascript:alert(1)",
                "asOf": "2026-01-02",
            }
        ],
    )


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
        _wait(client, research_id, "adjudication_ready")
        assert client.get(f"/api/research/{research_id}/pdf").status_code == 409
        assert client.post(
            f"/api/research/{research_id}/generate-report", headers=HEADERS
        ).status_code == 200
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

    reader, text = _pdf_text(response.content)
    assert reader.metadata is not None
    assert reader.metadata.title == "TradingAgents-KR Web 기업 종합 분석"
    assert reader.metadata.author == "TradingAgents-KR Web"
    first_page = reader.pages[0]
    assert float(first_page.mediabox.width) == pytest.approx(595.28, abs=0.1)
    assert float(first_page.mediabox.height) == pytest.approx(841.89, abs=0.1)
    assert "NVDA를 한국어로 분석해 줘" in text
    assert "수정된 범위: 하방 위험을 포함해 줘" in text
    expected = [
        "핵심 요약",
        "기업과 사업 모델",
        "산업 및 경쟁 구도",
        "실적 및 재무 상태",
        "밸류에이션",
        "가격 및 기술적 분석",
        "촉매와 위험",
        "모니터링 지표",
        "확인되지 않은 항목",
        "Sources",
    ]
    assert [text.index(label) for label in expected] == sorted(text.index(label) for label in expected)
    assert "한국어 종합 분석 요약입니다" in text
    assert "[1]" in text
    assert "[e1]" not in text
    assert "자료: NVDA <script>alert(1)</script>" in text
    assert "대상: NVDA-SUBJECT" in text
    assert "원문: javascript:alert(1)" in text
    font_names = _font_names(reader)
    assert any("NanumGothic" in name for name in font_names)
    assert any("Bold" in name for name in font_names)


def test_format_a_body_is_one_page_and_uses_fixed_order_with_matching_citations(monkeypatch) -> None:
    captured_styles: list[tuple[str, str]] = []
    original_paragraph = pdf_module._paragraph

    def capture_paragraph(text, style):
        captured_styles.append((text, style.fontName))
        return original_paragraph(text, style)

    monkeypatch.setattr(pdf_module, "_paragraph", capture_paragraph)
    reader, text = _pdf_text(build_report_pdf(_content("report"), include_cover=False, include_approved_scope=False))
    assert len(reader.pages) == 1
    expected = ["핵심 요약", "핵심 지표", "투자 논지", "상승 요인", "핵심 위험", "확인되지 않은 항목", "Sources"]
    assert [text.index(label) for label in expected] == sorted(text.index(label) for label in expected)
    summary_text = "검증된 시장 자료와 공시에 따르면 성장성과 위험을 함께 살펴야 합니다. [1]"
    assert text.index(summary_text) < text.index("핵심 지표")
    assert (summary_text, pdf_module.BOLD_FONT) in captured_styles
    assert "한국어 투자 의견입니다. <script>alert(1)</script> [1]" in text
    assert "매출은 900% 증가했습니다." in text
    assert "거부 사유:" in text
    assert "계약 검증기 / 근거 및 인용 평가" in text
    assert "공식 전망 자료를 확보하지 못했습니다." in text
    strike = _rejected_paragraph("거부된 원문", ParagraphStyle("StrikeEvidence"))
    assert any(fragment.strike == 1 and fragment.text == "거부된 원문" for fragment in strike.frags)
    assert "[1] 자료: NVDA <script>alert(1)</script>" in text
    assert "javascript:alert(1)" in text


def test_pdf_rejected_one_line_summary_is_struck_with_evaluation_details(monkeypatch) -> None:
    content = _content("report")
    report = copy.deepcopy(content.report)
    normalization_fixture = json.loads(
        (Path(__file__).parent / "fixtures" / "report-normalization-v1.0.2.json").read_text()
    )
    summary_text = normalization_fixture["summary_text"]
    report["one_line_summary"].update(
        text=summary_text,
        original_text=summary_text,
        disposition="rejected",
        reason="한 줄 요약이 한 문장 한국어 형식을 충족하지 않아 평가에서 제외했습니다.",
        source_ids=["e1"],
        unavailable=False,
    )
    rejected_texts: list[str] = []
    original_rejected_paragraph = pdf_module._rejected_paragraph

    def capture_rejected(text, style):
        rejected_texts.append(text)
        return original_rejected_paragraph(text, style)

    monkeypatch.setattr(pdf_module, "_rejected_paragraph", capture_rejected)
    rejected = ReportContent(
        question=content.question,
        model=content.model,
        analysis_type=content.analysis_type,
        created_at=content.created_at,
        approved_scope=content.approved_scope,
        revisions=content.revisions,
        report=report,
        sources=content.sources,
    )
    _, text = _pdf_text(build_report_pdf(rejected, include_cover=False, include_approved_scope=False))
    assert rejected_texts[0] == summary_text
    normalized_text = text.replace("\n", "")
    assert "검증된 시장 자료와 기업 공시를 종합하면" in normalized_text
    assert "충분한 위험 검토가 필요합니다." in normalized_text
    assert "한 줄 요약이 한 문장 한국어 형식을 충족하지 않아 평가에서 제외했습니다." in normalized_text
    assert "계약 검증기 / 근거 및 인용 평가" in normalized_text
    assert "확인되지 않음: 한 줄 요약이 한 문장 한국어 형식을 충족하지 않아 평가에서 제외했습니다." not in normalized_text
    assert normalized_text.index("검증된 시장 자료와 기업 공시를 종합하면") < normalized_text.index("핵심 지표")


def test_pdf_renders_cited_metadata_once() -> None:
    content = _content("report")
    report = copy.deepcopy(content.report)
    report["metadata"]["company"] = "NVIDIA [1]"
    cited = ReportContent(
        question=content.question,
        model=content.model,
        analysis_type=content.analysis_type,
        created_at=content.created_at,
        approved_scope=content.approved_scope,
        revisions=content.revisions,
        report=report,
        sources=content.sources,
    )
    _, text = _pdf_text(build_report_pdf(cited, include_cover=False, include_approved_scope=False))
    assert text.count("NVIDIA [1]") == 1

    for blank_value in ("\u0085", "\uFEFF"):
        blank_date_source = copy.deepcopy(content.sources)
        blank_date_source[0]["asOf"] = blank_value
        blank_date_source[0].pop("subject")
        blank_date = ReportContent(
            question=content.question,
            model=content.model,
            analysis_type=content.analysis_type,
            created_at=content.created_at,
            approved_scope=content.approved_scope,
            revisions=content.revisions,
            report=content.report,
            sources=blank_date_source,
        )
        _, blank_date_text = _pdf_text(
            build_report_pdf(blank_date, include_cover=False, include_approved_scope=False)
        )
        normalized_blank_date_text = blank_date_text.replace("\n", "")
        assert f"기준일: {UNAVAILABLE_TEXT}" in normalized_blank_date_text
        assert f"대상: {UNAVAILABLE_TEXT}" in normalized_blank_date_text

    nested_report = copy.deepcopy(content.report)
    nested_report["sections"]["investment_thesis"][0]["text"] = "근거 [예[e99]]"
    nested = ReportContent(
        question=content.question,
        model=content.model,
        analysis_type=content.analysis_type,
        created_at=content.created_at,
        approved_scope=content.approved_scope,
        revisions=content.revisions,
        report=nested_report,
        sources=content.sources,
    )
    with pytest.raises(ValueError, match="인용 형식"):
        build_report_pdf(nested, include_cover=False, include_approved_scope=False)

    unsupported_report = copy.deepcopy(content.report)
    unsupported_item = unsupported_report["sections"]["investment_thesis"][0]
    unsupported_item["text"] = "영업이익이 900% 늘었다"
    unsupported_item["original_text"] = "영업이익이 900% 늘었다"
    unsupported = ReportContent(
        question=content.question,
        model=content.model,
        analysis_type=content.analysis_type,
        created_at=content.created_at,
        approved_scope=content.approved_scope,
        revisions=content.revisions,
        report=unsupported_report,
        sources=content.sources,
    )
    with pytest.raises(ValueError, match="수치 항목"):
        build_report_pdf(unsupported, include_cover=False, include_approved_scope=False)


def test_pdf_keeps_captured_format_c_payload_citations_and_sources() -> None:
    fixture = live_failure_fixture()
    content = ReportContent(
        question="최근 이자율 상승에도 AMZN 보유가 적절한지 분석",
        model="openai.gpt-5",
        analysis_type=fixture["analysis_type"],
        created_at=datetime(2026, 12, 12, tzinfo=UTC),
        approved_scope=[step["text"] for step in fixture["plan_transitions"][0]["steps"]],
        revisions=[],
        report=fixture["normalized_report"],
        sources=fixture["sources"],
    )
    _, text = _pdf_text(build_report_pdf(content, include_cover=False, include_approved_scope=False))
    section_titles = [
        "핵심 요약",
        "기업과 사업 모델",
        "산업 및 경쟁 구도",
        "실적 및 재무 상태",
        "밸류에이션",
        "가격 및 기술적 분석",
        "촉매와 위험",
        "모니터링 지표",
        "확인되지 않은 항목",
        "Sources",
    ]
    section_lines = [line.strip() for line in text.splitlines()]
    assert [section_lines.index(title) for title in section_titles] == sorted(
        section_lines.index(title) for title in section_titles
    )
    summary = fixture["normalized_report"]["sections"]["executive_summary"]
    assert "확인되지 않음: 수치 근거가 확인되지 않음" in text
    assert "AWS 매출은 전년 동기 대비 39% 증가" in text
    assert len(summary) == 5
    report_text = text.split("Sources", 1)[0]
    pdf_citations = {
        int(number)
        for group in re.findall(r"\[([0-9, ]+)\]", report_text)
        for number in group.split(",")
    }
    fixture_citations = {
        int(number)
        for items in fixture["normalized_report"]["sections"].values()
        for item in items
        for group in re.findall(r"\[([0-9, ]+)\]", item.get("text", ""))
        for number in group.split(",")
    }
    assert pdf_citations == fixture_citations == set(range(1, 16))
    source_text = text.split("Sources", 1)[1]
    assert {int(number) for number in re.findall(r"\[(\d+)\]", source_text)} == set(range(1, 16))
    assert all(source["label"] in source_text.replace("\n", "") for source in fixture["sources"])


def test_pdf_preferences_unavailable_fields_and_missing_glyph_replacement() -> None:
    content = _content("report")
    report = copy.deepcopy(content.report)
    report["metadata"]["company"] = None
    report["metadata"]["ticker"] = None
    report["one_line_summary"].update(
        text=UNAVAILABLE_TEXT,
        original_text="근거를 확보하지 못한 요약",
        disposition="unverified",
        reason="주장을 확인할 근거가 제공되지 않았습니다.",
        source_ids=[],
        unavailable=True,
    )
    for section_name, items in report["sections"].items():
        for item in items:
            item["disposition"] = "unverified"
            item["reason"] = "내용이 제공되지 않아 확인할 수 없습니다."
            item["source_ids"] = []
            item["unavailable"] = True
            item["original_text"] = "확인할 원문"
            if section_name == "key_metrics":
                item["label"] = UNAVAILABLE_TEXT
                item["value"] = UNAVAILABLE_TEXT
                item["original_label"] = "확인할 지표"
                item["original_value"] = "확인할 값"
            else:
                item["text"] = UNAVAILABLE_TEXT
    unavailable_content = ReportContent(
        question=content.question,
        model=content.model,
        analysis_type=content.analysis_type,
        created_at=content.created_at,
        approved_scope=content.approved_scope,
        revisions=content.revisions,
        report=report,
        sources=[],
    )
    reader, text = _pdf_text(
        build_report_pdf(unavailable_content, include_cover=False, include_approved_scope=False)
    )
    assert len(reader.pages) == 1
    assert "승인된 범위" not in text
    normalized_text = text.replace("\n", "")
    assert normalized_text.count(UNAVAILABLE_TEXT) >= 1
    assert text.count("확인할 원문") == 4
    assert "확인되지 않은 항목" in text
    assert "확인되지 않음: 주장을 확인할 근거가 제공되지 않았습니다." not in normalized_text
    assert text.count("근거를 확보하지 못한 요약") == 1
    assert text.index("확인되지 않은 항목") < text.index("근거를 확보하지 못한 요약")
    assert text.index("근거를 확보하지 못한 요약") < text.index("Sources")
    assert "사유: 주장을 확인할 근거가 제공되지 않았습니다." in text
    assert "사유: 내용이 제공되지 않아 확인할 수 없" in text
    assert "출처 없음" in text

    emoji_report = copy.deepcopy(content.report)
    emoji_report["metadata"]["company"] = "이모지 😀 기업"
    emoji_report["sections"]["investment_thesis"][0]["text"] = "한국어 결과 😀 [1]"
    replacement_content = ReportContent(
        question="이모지 😀도 포함",
        model=content.model,
        analysis_type=content.analysis_type,
        created_at=content.created_at,
        approved_scope=[],
        revisions=[],
        report=emoji_report,
        sources=content.sources,
    )
    _, replacement_text = _pdf_text(build_report_pdf(replacement_content))
    assert "이모지 □ 기업" in replacement_text
    assert "한국어 결과 □ [1]" in replacement_text
    assert "😀" not in replacement_text
