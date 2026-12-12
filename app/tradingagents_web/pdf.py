# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    KeepInFrame,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

from .report_contract import UNAVAILABLE_TEXT, validate_structured_report

ASSETS = Path(__file__).resolve().parent / "assets" / "fonts"
REGULAR_FONT = "TradingAgents-NanumGothic"
BOLD_FONT = "TradingAgents-NanumGothic-Bold"
MISSING_GLYPH_REPLACEMENT = "□"
DISPLAY_EDGE_SPACE = re.compile(r"^[\s\uFEFF]+|[\s\uFEFF]+$")

SECTION_TITLES = {
    "key_metrics": "핵심 지표",
    "investment_thesis": "투자 논지",
    "upside_factors": "상승 요인",
    "key_risks": "핵심 위험",
    "executive_summary": "핵심 요약",
    "company_business_model": "기업과 사업 모델",
    "industry_competition": "산업 및 경쟁 구도",
    "results_financial_condition": "실적 및 재무 상태",
    "valuation": "밸류에이션",
    "price_technical_analysis": "가격 및 기술적 분석",
    "catalysts_and_risks": "촉매와 위험",
    "monitoring_indicators": "모니터링 지표",
}


@dataclass(frozen=True)
class ReportContent:
    question: str
    model: str
    analysis_type: str
    created_at: datetime
    approved_scope: list[str]
    revisions: list[str]
    report: dict[str, Any]
    sources: list[dict[str, Any]]


def _register_fonts() -> None:
    if REGULAR_FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(REGULAR_FONT, ASSETS / "NanumGothic-Regular.ttf"))
    if BOLD_FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(BOLD_FONT, ASSETS / "NanumGothic-Bold.ttf"))
    pdfmetrics.registerFontFamily(
        "TradingAgents-NanumGothic",
        normal=REGULAR_FONT,
        bold=BOLD_FONT,
    )


def _deliverable_title(analysis_type: str) -> str:
    return "증권사 리서치 보고서" if analysis_type == "report" else "기업 종합 분석"


def _replace_missing_glyphs(text: str) -> str:
    _register_fonts()
    available = pdfmetrics.getFont(REGULAR_FONT).face.charWidths
    return "".join(
        character
        if character.isspace() or ord(character) in available
        else MISSING_GLYPH_REPLACEMENT
        for character in text
    )


def _paragraph(text: str, style: ParagraphStyle) -> Paragraph:
    safe_text = _replace_missing_glyphs(text)
    return Paragraph(escape(safe_text).replace("\n", "<br/>"), style)


def _finding_text(item: dict[str, Any]) -> str:
    original = item.get("original_text")
    if isinstance(original, str) and original:
        return original
    original_label = item.get("original_label")
    original_value = item.get("original_value")
    if isinstance(original_label, str) or isinstance(original_value, str):
        return f"{_display(original_label)}: {_display(original_value)}"
    text = item.get("text")
    if isinstance(text, str):
        return text
    return f"{_display(item.get('label'))}: {_display(item.get('value'))}"


def _source_context(item: dict[str, Any], sources: list[dict[str, Any]]) -> str:
    identifiers = item.get("source_ids")
    if not isinstance(identifiers, list) or not identifiers:
        return "연결된 출처 없음"
    by_id = {source.get("id"): source for source in sources}
    labels = []
    for identifier in identifiers:
        source = by_id.get(identifier)
        labels.append(
            f"{identifier} · [{source.get('n')}] {_display(source.get('label'))}"
            if isinstance(source, dict)
            else str(identifier)
        )
    return " / ".join(labels)


def _rejected_paragraph(text: str, style: ParagraphStyle) -> Paragraph:
    safe_text = escape(_replace_missing_glyphs(text)).replace("\n", "<br/>")
    return Paragraph(f"<strike>{safe_text}</strike>", style)


def _display(value: Any) -> str:
    if not isinstance(value, str):
        return UNAVAILABLE_TEXT
    trimmed = DISPLAY_EDGE_SPACE.sub("", value)
    return trimmed or UNAVAILABLE_TEXT


def _source_text(source: dict[str, Any]) -> str:
    number = source.get("n")
    citation = f"[{number}]" if isinstance(number, int) and not isinstance(number, bool) and number > 0 else "[출처 번호 확인할 수 없습니다.]"
    fields = (
        ("자료", source.get("label")),
        ("대상", source.get("subject")),
        ("도구", source.get("tool")),
        ("원문", source.get("source")),
        ("기준일", source.get("asOf")),
    )
    details = " · ".join(f"{label}: {_display(value)}" for label, value in fields)
    return f"{citation} {details}"


def build_report_pdf(
    content: ReportContent,
    *,
    include_cover: bool = True,
    include_approved_scope: bool = True,
) -> bytes:
    """Build an A4 structured report entirely in memory."""
    _register_fonts()
    report = validate_structured_report(
        content.report,
        sources=content.sources,
        analysis_type=content.analysis_type,
        verified_model=content.model,
    )
    report_date = report["metadata"]["report_date"]

    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "KoreanBody",
        parent=styles["BodyText"],
        fontName=REGULAR_FONT,
        fontSize=9,
        leading=14,
        textColor=colors.HexColor("#342C25"),
        spaceAfter=2.2 * mm,
        wordWrap="CJK",
    )
    compact = ParagraphStyle(
        "KoreanCompact",
        parent=body,
        fontSize=8,
        leading=11,
        spaceAfter=1.2 * mm,
    )
    heading = ParagraphStyle(
        "KoreanHeading",
        parent=body,
        fontName=BOLD_FONT,
        fontSize=14,
        leading=19,
        textColor=colors.HexColor("#2C251F"),
        spaceBefore=3.5 * mm,
        spaceAfter=2.3 * mm,
        borderColor=colors.HexColor("#D8CAB7"),
        borderWidth=0,
        borderPadding=0,
    )
    title = ParagraphStyle(
        "KoreanTitle",
        parent=heading,
        fontSize=27,
        leading=34,
        alignment=TA_CENTER,
        spaceAfter=9 * mm,
    )
    report_title = ParagraphStyle(
        "KoreanReportTitle",
        parent=heading,
        fontSize=23,
        leading=29,
        spaceBefore=0,
        spaceAfter=3 * mm,
    )
    meta = ParagraphStyle(
        "KoreanMeta",
        parent=compact,
        textColor=colors.HexColor("#786653"),
    )
    cover_meta = ParagraphStyle("KoreanCoverMeta", parent=meta, alignment=TA_CENTER)
    source_style = ParagraphStyle(
        "KoreanSource",
        parent=compact,
        fontSize=7.2,
        leading=10,
        textColor=colors.HexColor("#66594C"),
    )
    summary_style = ParagraphStyle(
        "KoreanOneLineSummary",
        parent=body,
        fontName=BOLD_FONT,
        fontSize=11,
        leading=17,
        spaceAfter=2.5 * mm,
    )

    deliverable_title = _deliverable_title(content.analysis_type)
    output = io.BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"TradingAgents {deliverable_title}",
        author="TradingAgents Web",
    )
    story: list[Any] = []
    if include_cover:
        story.extend(
            [
                Spacer(1, 34 * mm),
                _paragraph(deliverable_title, title),
                _paragraph(content.question, heading),
                Spacer(1, 8 * mm),
                _paragraph(f"사용 모델  {_display(content.model)}", cover_meta),
                _paragraph(f"분석 유형  {deliverable_title}", cover_meta),
                _paragraph(f"작성일  {report_date}", cover_meta),
                PageBreak(),
            ]
        )

    if include_approved_scope:
        story.extend([_paragraph("승인된 조사 범위", report_title), _paragraph(content.question, body)])
        if content.approved_scope:
            for index, step in enumerate(content.approved_scope, 1):
                story.append(_paragraph(f"{index}. {_display(step)}", body))
        else:
            story.append(_paragraph("승인된 조사 범위 없음", body))
        if content.revisions:
            story.append(_paragraph("반영한 범위 수정", heading))
            for index, revision in enumerate(content.revisions, 1):
                story.append(_paragraph(f"{index}. {_display(revision)}", body))
        story.append(PageBreak())

    metadata = report["metadata"]
    company = _display(metadata.get("company"))
    ticker = _display(metadata.get("ticker"))
    report_story: list[Any] = [
        _paragraph(deliverable_title, meta),
        _paragraph(f"{company} · {ticker}", report_title),
        _paragraph(f"기준일  {_display(metadata.get('report_date'))}", meta),
        _paragraph(f"검증 모델  {_display(metadata.get('verified_model'))}", meta),
    ]
    section_body = compact if report["format"] == "A" else body
    summary = report["one_line_summary"]
    report_story.append(_paragraph("핵심 요약", heading))
    if summary["disposition"] == "accepted":
        report_story.append(_paragraph(_display(summary.get("text")), summary_style))
    else:
        report_story.append(
            _paragraph(f"확인되지 않음: {_display(summary.get('reason'))}", summary_style)
        )
        if summary["disposition"] == "rejected":
            report_story.append(_rejected_paragraph(_finding_text(summary), body))
            report_story.append(
                _paragraph(
                    "거부 사유: "
                    f"{_display(summary.get('reason'))} · 평가: {_display(summary.get('actor'))} / "
                    f"{_display(summary.get('stage'))} · 계획 단계: {_display(summary.get('plan_step'))} · "
                    f"출처: {_source_context(summary, content.sources)}",
                    compact,
                )
            )

    unverified: list[dict[str, Any]] = []
    if summary["disposition"] == "unverified":
        unverified.append(summary)
    for section_name, items in report["sections"].items():
        if not (report["format"] == "C" and section_name == "executive_summary"):
            report_story.append(_paragraph(SECTION_TITLES[section_name], heading))
        visible = [item for item in items if item.get("disposition") != "unverified"]
        unverified.extend(item for item in items if item.get("disposition") == "unverified")
        if not visible:
            report_story.append(_paragraph("이 섹션에 표시할 채택 또는 거부 항목이 없습니다.", section_body))
        for item in visible:
            if item.get("disposition") == "rejected":
                report_story.append(_rejected_paragraph(_finding_text(item), section_body))
                report_story.append(
                    _paragraph(
                        "거부 사유: "
                        f"{_display(item.get('reason'))} · 평가: {_display(item.get('actor'))} / "
                        f"{_display(item.get('stage'))} · 계획 단계: {_display(item.get('plan_step'))} · "
                        f"출처: {_source_context(item, content.sources)}",
                        compact,
                    )
                )
            elif section_name == "key_metrics":
                report_story.append(
                    _paragraph(f"{_display(item.get('label'))}: {_display(item.get('value'))}", section_body)
                )
            else:
                report_story.append(_paragraph(_display(item.get("text")), section_body))

    if unverified:
        report_story.append(_paragraph("확인되지 않은 항목", heading))
        for item in unverified:
            report_story.append(_paragraph(_finding_text(item), section_body))
            report_story.append(
                _paragraph(
                    "사유: "
                    f"{_display(item.get('reason'))} · 평가: {_display(item.get('actor'))} / "
                    f"{_display(item.get('stage'))} · 계획 단계: {_display(item.get('plan_step'))} · "
                    f"출처: {_source_context(item, content.sources)}",
                    compact,
                )
            )

    report_story.append(_paragraph("Sources", heading))
    if content.sources:
        for source in content.sources:
            report_story.append(_paragraph(_source_text(source), source_style))
    else:
        report_story.append(_paragraph("출처 없음", source_style))

    if report["format"] == "A":
        story.append(KeepInFrame(180 * mm, 265 * mm, report_story, mode="shrink"))
    else:
        story.extend(report_story)

    document.build(story)
    return output.getvalue()
