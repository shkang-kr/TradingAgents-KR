# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import io
import unicodedata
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
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

ASSETS = Path(__file__).resolve().parent / "assets" / "fonts"
REGULAR_FONT = "TradingAgents-NanumGothic"
BOLD_FONT = "TradingAgents-NanumGothic-Bold"


@dataclass(frozen=True)
class ReportContent:
    question: str
    model: str
    analysis_type: str
    created_at: datetime
    approved_scope: list[str]
    revisions: list[str]
    answer: str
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
    return "리서치 보고서" if analysis_type == "report" else "종합 분석"


def _report_text(content: ReportContent, *, include_cover: bool, include_approved_scope: bool) -> str:
    title = _deliverable_title(content.analysis_type)
    parts = [content.question, content.model, title, content.answer]
    if include_cover:
        parts.extend(["질문", "사용 모델", "분석 유형", "작성일"])
    if include_approved_scope:
        parts.extend(["승인된 조사 범위", "반영한 범위 수정", *content.approved_scope, *content.revisions])
    parts.append("인용 자료")
    for source in content.sources:
        parts.extend(str(source.get(name, "")) for name in ("n", "label", "tool", "source", "asOf"))
    return "\n".join(parts)


def _verify_glyphs(text: str) -> None:
    _register_fonts()
    font = pdfmetrics.getFont(REGULAR_FONT)
    available = font.face.charWidths
    missing = sorted({character for character in text if not character.isspace() and ord(character) not in available})
    if missing:
        description = ", ".join(f"U+{ord(character):04X} {unicodedata.name(character, 'UNKNOWN')}" for character in missing)
        raise ValueError(f"번들 글꼴에 없는 문자가 있습니다: {description}")


def _paragraph(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(text).replace("\n", "<br/>"), style)


def build_report_pdf(
    content: ReportContent,
    *,
    include_cover: bool = True,
    include_approved_scope: bool = True,
) -> bytes:
    """Build an A4 report entirely in memory."""
    text = _report_text(
        content,
        include_cover=include_cover,
        include_approved_scope=include_approved_scope,
    )
    _verify_glyphs(text)

    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "KoreanBody",
        parent=styles["BodyText"],
        fontName=REGULAR_FONT,
        fontSize=10,
        leading=17,
        textColor=colors.HexColor("#252525"),
        spaceAfter=4 * mm,
        wordWrap="CJK",
    )
    heading = ParagraphStyle(
        "KoreanHeading",
        parent=body,
        fontName=BOLD_FONT,
        fontSize=17,
        leading=23,
        textColor=colors.HexColor("#11273D"),
        spaceBefore=6 * mm,
        spaceAfter=4 * mm,
    )
    title = ParagraphStyle(
        "KoreanTitle",
        parent=heading,
        fontSize=29,
        leading=38,
        alignment=TA_CENTER,
        spaceAfter=12 * mm,
    )
    meta = ParagraphStyle("KoreanMeta", parent=body, alignment=TA_CENTER, textColor=colors.HexColor("#5A6470"))

    deliverable_title = _deliverable_title(content.analysis_type)
    output = io.BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=f"TradingAgents {deliverable_title}",
        author="TradingAgents Web",
    )
    story: list[Any] = []
    if include_cover:
        story.extend(
            [
                Spacer(1, 32 * mm),
                _paragraph(deliverable_title, title),
                _paragraph(content.question, heading),
                Spacer(1, 8 * mm),
                _paragraph(f"사용 모델  {content.model}", meta),
                _paragraph(f"분석 유형  {deliverable_title}", meta),
                _paragraph(f"작성일  {content.created_at.astimezone().strftime('%Y-%m-%d')}", meta),
                PageBreak(),
            ]
        )

    story.extend([_paragraph("질문", heading), _paragraph(content.question, body)])
    if not include_cover:
        story.extend(
            [
                _paragraph(f"사용 모델  {content.model}", body),
                _paragraph(f"분석 유형  {deliverable_title}", body),
                _paragraph(f"작성일  {content.created_at.astimezone().strftime('%Y-%m-%d')}", body),
            ]
        )
    if include_approved_scope:
        story.append(_paragraph("승인된 조사 범위", heading))
        for index, step in enumerate(content.approved_scope, 1):
            story.append(_paragraph(f"{index}. {step}", body))
        if content.revisions:
            story.append(_paragraph("반영한 범위 수정", heading))
            for index, revision in enumerate(content.revisions, 1):
                story.append(_paragraph(f"{index}. {revision}", body))

    story.append(_paragraph(deliverable_title, heading))
    for paragraph in content.answer.split("\n\n"):
        if paragraph.strip():
            story.append(_paragraph(paragraph.strip(), body))

    story.append(_paragraph("인용 자료", heading))
    for source in content.sources:
        number = source.get("n", "")
        details = [source.get(name) for name in ("label", "tool", "source", "asOf")]
        citation = " · ".join(str(value) for value in details if value)
        story.append(_paragraph(f"[{number}] {citation}", body))

    document.build(story)
    return output.getvalue()
