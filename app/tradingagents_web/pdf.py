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
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

ASSETS = Path(__file__).resolve().parent / "assets" / "fonts"
REGULAR_FONT = "TradingAgents-NanumGothic"
BOLD_FONT = "TradingAgents-NanumGothic-Bold"
MISSING_GLYPH_REPLACEMENT = "□"
_CITATION = re.compile(r"\[\s*(e[1-9]\d*(?:\s*[,;]\s*e[1-9]\d*)*)\s*\]")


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


def normalize_citations(answer: str, sources: list[dict[str, Any]]) -> str:
    numbers = {
        source["id"]: source["n"]
        for source in sources
        if isinstance(source.get("id"), str)
        and isinstance(source.get("n"), int)
        and not isinstance(source.get("n"), bool)
        and source["n"] > 0
    }

    def replace(match: re.Match[str]) -> str:
        cited: list[int] = []
        for evidence_id in re.split(r"[,;]", match.group(1)):
            number = numbers.get(evidence_id.strip())
            if number is not None and number not in cited:
                cited.append(number)
        return f"[{', '.join(str(number) for number in cited)}]" if cited else match.group(0)

    return _CITATION.sub(replace, answer)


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


def build_report_pdf(
    content: ReportContent,
    *,
    include_cover: bool = True,
    include_approved_scope: bool = True,
) -> bytes:
    """Build an A4 report entirely in memory."""
    _register_fonts()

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
    answer = normalize_citations(content.answer, content.sources)
    for paragraph in answer.split("\n\n"):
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
