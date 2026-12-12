# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
"""Strict schema-v1 validation for structured report events."""

from __future__ import annotations

import copy
import re
import unicodedata
from datetime import date
from typing import Any

REPORT_SCHEMA_VERSION = 1
UNAVAILABLE_PREFIX = "확인되지 않음:"
UNAVAILABLE_REASONS = frozenset(
    {
        "내용이 제공되지 않음",
        "인용 형식을 확인할 수 없음",
        "수치 근거가 확인되지 않음",
        "유효한 내용이 제공되지 않음",
    }
)
UNAVAILABLE_TEXT = f"{UNAVAILABLE_PREFIX} 내용이 제공되지 않음"
REPORT_SECTION_ORDER = {
    "A": (
        "key_metrics",
        "investment_thesis",
        "upside_factors",
        "key_risks",
    ),
    "C": (
        "executive_summary",
        "company_business_model",
        "industry_competition",
        "results_financial_condition",
        "valuation",
        "price_technical_analysis",
        "catalysts_and_risks",
        "monitoring_indicators",
    ),
}
_CITATION = re.compile(r"\[([0-9]+(?:,[ \t\r\n]*[0-9]+)*)\]")
_BRACKET = re.compile(r"\[([^\]]*)\]")
_NESTED_BRACKET = re.compile(r"\[[^\]]*\[")
_VALID_CITATION_CONTENT = re.compile(r"[0-9]+(?:,[ \t\r\n]*[0-9]+)*")
_NUMERIC_CITATION_SHAPE = re.compile(r"[\d,.;/·~〜～\-\u2013\u2014\s\uFEFF]+")
_DECIMAL = re.compile(r"\d")
_EVIDENCE_HINT = re.compile(r"(?:^|[^\w])[eE]\d+(?=$|[^\w])")
_LEADING_FINAL_CITATION = re.compile(r"^\s*(\[[0-9]+(?:,[ \t\r\n]*[0-9]+)*\])")
_TERMINAL_CITATION = re.compile(r"\[([0-9]+(?:,[ \t\r\n]*[0-9]+)*)\]\s*$")
_QUANTITATIVE = re.compile(
    r"(?:\d[\d,.]*\s*(?:조|억)(?:\s*\d[\d,.]*\s*(?:조|억))*\s*원?|"
    r"\d[\d,.]*\s*(?:%|퍼센트|×|[xX]|달러|원|배|bps|큐비트)|[$€₩]\s*\d)",
    re.IGNORECASE,
)


class ReportContractError(ValueError):
    pass


def expected_format(analysis_type: str) -> str:
    if analysis_type == "report":
        return "A"
    if analysis_type == "comprehensive":
        return "C"
    raise ReportContractError("지원하지 않는 보고서 형식입니다")


def _citation_content_looks_like(content: str) -> bool:
    return _EVIDENCE_HINT.search(content) is not None or (
        _NUMERIC_CITATION_SHAPE.fullmatch(content) is not None
        and _DECIMAL.search(content) is not None
    )


def validate_structured_report(
    value: Any,
    *,
    sources: list[dict[str, Any]],
    analysis_type: str | None = None,
    verified_model: str | None = None,
) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"schema_version", "format", "metadata", "sections"}:
        raise ReportContractError("보고서 형식이 올바르지 않습니다")
    if value["schema_version"] != REPORT_SCHEMA_VERSION or isinstance(value["schema_version"], bool):
        raise ReportContractError("지원하지 않는 보고서 버전입니다")
    report_format = value["format"]
    if not isinstance(report_format, str) or report_format not in REPORT_SECTION_ORDER:
        raise ReportContractError("지원하지 않는 보고서 형식입니다")
    if analysis_type is not None and report_format != expected_format(analysis_type):
        raise ReportContractError("선택한 분석 유형과 보고서 형식이 다릅니다")

    metadata = value["metadata"]
    required_metadata = {"company", "ticker", "report_date", "verified_model"}
    if not isinstance(metadata, dict) or set(metadata) != required_metadata:
        raise ReportContractError("보고서 메타데이터가 올바르지 않습니다")
    for name in ("company", "ticker"):
        item = metadata[name]
        if item is not None and (not isinstance(item, str) or not item.strip()):
            raise ReportContractError("보고서 메타데이터가 올바르지 않습니다")
        if isinstance(item, str):
            _validate_display_text(item)
    report_date = metadata["report_date"]
    if not isinstance(report_date, str):
        raise ReportContractError("보고서 기준일이 올바르지 않습니다")
    try:
        parsed_report_date = date.fromisoformat(report_date)
    except ValueError as error:
        raise ReportContractError("보고서 기준일이 올바르지 않습니다") from error
    if parsed_report_date.isoformat() != report_date:
        raise ReportContractError("보고서 기준일이 올바르지 않습니다")
    model = metadata["verified_model"]
    if not isinstance(model, str) or not model.strip():
        raise ReportContractError("검증 모델이 올바르지 않습니다")
    _validate_unicode(model)
    if verified_model is not None and model != verified_model:
        raise ReportContractError("검증 모델이 일치하지 않습니다")

    sections = value["sections"]
    order = REPORT_SECTION_ORDER[report_format]
    if not isinstance(sections, dict) or tuple(sections) != order:
        raise ReportContractError("보고서 섹션이 올바르지 않습니다")
    for name in order:
        items = sections[name]
        if not isinstance(items, list) or not items:
            raise ReportContractError("보고서 섹션이 비어 있습니다")
        if report_format == "A" and name == "key_metrics":
            for item in items:
                _validate_metric(item)
        else:
            for item in items:
                _validate_block(item)

    source_mappings: list[tuple[int, str]] = []
    for source in sources:
        if not isinstance(source, dict):
            raise ReportContractError("출처가 올바르지 않습니다")
        number = source.get("n")
        evidence_id = source.get("id")
        if (
            not isinstance(number, int)
            or isinstance(number, bool)
            or number <= 0
            or not isinstance(evidence_id, str)
            or not evidence_id
        ):
            raise ReportContractError("출처가 올바르지 않습니다")
        for name in ("id", "tool", "label", "subject", "source", "asOf"):
            source_text = source.get(name)
            if source_text is not None:
                if not isinstance(source_text, str):
                    raise ReportContractError("출처가 올바르지 않습니다")
                _validate_unicode(source_text)
        source_mappings.append((number, evidence_id))
    source_numbers = {number for number, _evidence_id in source_mappings}
    source_ids = {evidence_id for _number, evidence_id in source_mappings}
    if len(source_numbers) != len(source_mappings) or len(source_ids) != len(source_mappings):
        raise ReportContractError("출처 식별자가 중복되었습니다")

    _validate_quantitative_evidence(value, source_numbers)

    for text in _report_text(value):
        open_bracket = text.rfind("[")
        if open_bracket > text.rfind("]") and _citation_content_looks_like(text[open_bracket + 1 :]):
            raise ReportContractError("보고서 인용 형식이 올바르지 않습니다")
        if _NESTED_BRACKET.search(text):
            raise ReportContractError("보고서 인용 형식이 올바르지 않습니다")
        for match in _BRACKET.finditer(text):
            content = match.group(1)
            citation_like = _citation_content_looks_like(content)
            if citation_like and _VALID_CITATION_CONTENT.fullmatch(content) is None:
                raise ReportContractError("보고서 인용 형식이 올바르지 않습니다")
        for match in _CITATION.finditer(text):
            cited = {int(number.strip()) for number in match.group(1).split(",")}
            if not cited.issubset(source_numbers):
                raise ReportContractError("출처와 일치하지 않는 인용이 있습니다")
    return copy.deepcopy(value)


def _is_unavailable_text(value: Any) -> bool:
    if not isinstance(value, str) or not value.startswith(f"{UNAVAILABLE_PREFIX} "):
        return False
    return value[len(UNAVAILABLE_PREFIX) + 1 :] in UNAVAILABLE_REASONS


def _validate_block(value: Any) -> None:
    if not isinstance(value, dict) or set(value) != {"text", "unavailable"}:
        raise ReportContractError("보고서 항목이 올바르지 않습니다")
    _validate_display_text(value["text"])
    if not isinstance(value["unavailable"], bool):
        raise ReportContractError("보고서 항목 상태가 올바르지 않습니다")
    if value["unavailable"] and not _is_unavailable_text(value["text"]):
        raise ReportContractError("확인 불가 항목이 올바르지 않습니다")


def _validate_metric(value: Any) -> None:
    if not isinstance(value, dict) or set(value) != {"label", "value", "unavailable"}:
        raise ReportContractError("핵심 지표가 올바르지 않습니다")
    _validate_display_text(value["label"])
    _validate_display_text(value["value"])
    if not isinstance(value["unavailable"], bool):
        raise ReportContractError("핵심 지표 상태가 올바르지 않습니다")
    if value["unavailable"] and not any(
        _is_unavailable_text(text) for text in (value["label"], value["value"])
    ):
        raise ReportContractError("확인 불가 핵심 지표가 올바르지 않습니다")


def _validate_display_text(value: Any) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ReportContractError("보고서 텍스트가 올바르지 않습니다")
    substantive = _CITATION.sub("", value)
    if not any(character.isalnum() or unicodedata.category(character).startswith("S") for character in substantive):
        raise ReportContractError("보고서 텍스트가 비어 있습니다")
    _validate_unicode(value)


def _validate_unicode(value: str) -> None:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ReportContractError("보고서 텍스트의 유니코드가 올바르지 않습니다") from error


def _evidence_window_end(text: str, start: int, upper_bound: int) -> int:
    depth = 0
    for index in range(start, upper_bound):
        character = text[index]
        if character == "[":
            depth += 1
        elif character == "]" and depth > 0:
            depth -= 1
        elif depth == 0 and character in ";.!?。！？\n":
            trailing = _LEADING_FINAL_CITATION.match(text[index + 1 : upper_bound])
            return index + 1 + (trailing.end() if trailing else 0)
    return upper_bound


def _validate_text_quantitative_evidence(
    text: str,
    source_numbers: set[int],
    *,
    strict_numeric: bool,
) -> None:
    masked = _CITATION.sub(lambda match: " " * len(match.group(0)), text)
    if strict_numeric:
        if not any(character.isdecimal() for character in masked):
            return
        cited = {
            int(number.strip())
            for citation in _CITATION.finditer(text)
            for number in citation.group(1).split(",")
        }
        if not cited or not cited.issubset(source_numbers):
            raise ReportContractError("수치 항목의 출처를 확인할 수 없습니다")
        return
    matches = list(_QUANTITATIVE.finditer(masked))
    terminal = _TERMINAL_CITATION.search(text)
    if matches and terminal:
        cited = {int(number.strip()) for number in terminal.group(1).split(",")}
        if cited and cited.issubset(source_numbers):
            return
    for index, match in enumerate(matches):
        upper_bound = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        end = _evidence_window_end(text, match.end(), upper_bound)
        window = text[match.end() : end]
        cited = {
            int(number.strip())
            for citation in _CITATION.finditer(window)
            for number in citation.group(1).split(",")
        }
        if not cited or not cited.issubset(source_numbers):
            raise ReportContractError("수치 항목의 출처를 확인할 수 없습니다")


def _validate_quantitative_evidence(value: dict[str, Any], source_numbers: set[int]) -> None:
    report_format = value["format"]
    for section_name, items in value["sections"].items():
        for item in items:
            if item.get("unavailable") is True:
                continue
            if report_format == "A" and section_name == "key_metrics":
                _validate_text_quantitative_evidence(item["label"], source_numbers, strict_numeric=False)
                _validate_text_quantitative_evidence(item["value"], source_numbers, strict_numeric=True)
            else:
                _validate_text_quantitative_evidence(item["text"], source_numbers, strict_numeric=False)


def _report_text(value: dict[str, Any]):  # type: ignore[no-untyped-def]
    metadata = value["metadata"]
    for name in ("company", "ticker", "verified_model"):
        if metadata[name] is not None:
            yield metadata[name]
    for items in value["sections"].values():
        for item in items:
            for name in ("label", "value", "text"):
                if name in item:
                    yield item[name]
