# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
"""Strict schema-v1 validation for structured report events."""

from __future__ import annotations

import copy
import re
from datetime import date
from typing import Any

REPORT_SCHEMA_VERSION = 1
UNAVAILABLE_TEXT = "확인할 수 없습니다."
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
_CITATION = re.compile(r"\[(\d+(?:,\s*\d+)*)\]")
_RAW_EVIDENCE = re.compile(r"\[\s*e[1-9]\d*", re.IGNORECASE)


class ReportContractError(ValueError):
    pass


def expected_format(analysis_type: str) -> str:
    if analysis_type == "report":
        return "A"
    if analysis_type == "comprehensive":
        return "C"
    raise ReportContractError("지원하지 않는 보고서 형식입니다")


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
    if report_format not in REPORT_SECTION_ORDER:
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
    report_date = metadata["report_date"]
    if not isinstance(report_date, str):
        raise ReportContractError("보고서 기준일이 올바르지 않습니다")
    try:
        date.fromisoformat(report_date)
    except ValueError as error:
        raise ReportContractError("보고서 기준일이 올바르지 않습니다") from error
    model = metadata["verified_model"]
    if not isinstance(model, str) or not model.strip():
        raise ReportContractError("검증 모델이 올바르지 않습니다")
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

    source_numbers = {
        source.get("n")
        for source in sources
        if isinstance(source, dict)
        and isinstance(source.get("n"), int)
        and not isinstance(source.get("n"), bool)
        and source["n"] > 0
    }
    for text in _report_text(value):
        if _RAW_EVIDENCE.search(text):
            raise ReportContractError("원시 근거 식별자가 남아 있습니다")
        for match in _CITATION.finditer(text):
            cited = {int(number.strip()) for number in match.group(1).split(",")}
            if not cited.issubset(source_numbers):
                raise ReportContractError("출처와 일치하지 않는 인용이 있습니다")
    return copy.deepcopy(value)


def _validate_block(value: Any) -> None:
    if not isinstance(value, dict) or set(value) != {"text", "unavailable"}:
        raise ReportContractError("보고서 항목이 올바르지 않습니다")
    _validate_display_text(value["text"])
    if not isinstance(value["unavailable"], bool):
        raise ReportContractError("보고서 항목 상태가 올바르지 않습니다")
    if value["unavailable"] and value["text"] != UNAVAILABLE_TEXT:
        raise ReportContractError("확인 불가 항목이 올바르지 않습니다")


def _validate_metric(value: Any) -> None:
    if not isinstance(value, dict) or set(value) != {"label", "value", "unavailable"}:
        raise ReportContractError("핵심 지표가 올바르지 않습니다")
    _validate_display_text(value["label"])
    _validate_display_text(value["value"])
    if not isinstance(value["unavailable"], bool):
        raise ReportContractError("핵심 지표 상태가 올바르지 않습니다")
    if value["unavailable"] and UNAVAILABLE_TEXT not in {value["label"], value["value"]}:
        raise ReportContractError("확인 불가 핵심 지표가 올바르지 않습니다")


def _validate_display_text(value: Any) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ReportContractError("보고서 텍스트가 올바르지 않습니다")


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
