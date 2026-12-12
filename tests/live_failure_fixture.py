# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

_FIXTURE_PATH = Path(__file__).parent / "fixtures" / "live-format-c-empty-report.json"
_CITATION = re.compile(r"\[([0-9]+(?:,\s*[0-9]+)*)\]")


def _schema_v2_report(fixture: dict[str, Any]) -> dict[str, Any]:
    legacy = fixture["normalized_report"]
    plan_steps = fixture["plan_transitions"][0]["steps"]
    final_steps = fixture["plan_transitions"][-1]["steps"]
    approved = [
        {"id": f"plan-step-{index}", "text": step["text"]}
        for index, step in enumerate(plan_steps, 1)
    ]
    approved_by_text = {item["text"]: item for item in approved}
    default = approved[-1]

    def outcome(step: dict[str, Any], reason: str | None = None) -> dict[str, Any]:
        reference = approved_by_text[step["text"]]
        return {
            "plan_step_id": reference["id"],
            "plan_step": reference["text"],
            "detail": reference["text"],
            "reason": reason,
            "actor": "조사 에이전트",
            "stage": "리서치 실행",
        }

    plan_execution = {
        "approved_plan": approved,
        "completed_steps": [outcome(step) for step in final_steps if step["status"] == "done"],
        "failed_steps": [
            {
                **outcome(plan_steps[0], "조사 도구가 결과를 반환하지 못했습니다."),
                "detail": "NVDA daily price history",
                "actor": "조사 도구",
            }
        ] if fixture["terminal_counts"].get("tool.failed", 0) else [],
        "capped_steps": [
            {
                **outcome(plan_steps[0], "실행 한도에 도달해 조사가 제한되었습니다."),
                "detail": "Risk Analysis",
            }
        ] if fixture["terminal_counts"].get("agent.capped", 0) else [],
        "skipped_steps": [
            outcome(step, "계획 실행 중 이 단계를 건너뛰었습니다.")
            for step in final_steps if step["status"] == "skipped"
        ],
    }
    source_by_number = {source["n"]: source["id"] for source in fixture["sources"]}

    def common(text: str, unavailable: bool) -> dict[str, Any]:
        numbers = {
            int(number.strip())
            for match in _CITATION.finditer(text)
            for number in match.group(1).split(",")
        }
        missing_evidence = not numbers
        disposition = "unverified" if unavailable or missing_evidence else "accepted"
        return {
            "original_text": None if unavailable else text,
            "disposition": disposition,
            "reason": (
                "내용이 제공되지 않아 확인할 수 없습니다."
                if unavailable
                else (
                    "주장을 확인할 근거가 제공되지 않았습니다."
                    if missing_evidence
                    else "근거와 인용 형식을 확인했습니다."
                )
            ),
            "actor": "계약 검증기",
            "stage": "근거 및 인용 평가",
            "source_ids": [source_by_number[number] for number in sorted(numbers) if number in source_by_number],
            "plan_step": default["text"],
            "plan_step_id": default["id"],
            "unavailable": disposition == "unverified",
        }

    sections: dict[str, list[dict[str, Any]]] = {}
    for section_name, items in legacy["sections"].items():
        converted = []
        for item in items:
            unavailable = item["unavailable"]
            if "text" in item:
                converted.append({"text": item["text"], **common(item["text"], unavailable)})
            else:
                original = f"{item['label']}: {item['value']}"
                converted.append(
                    {
                        "label": item["label"],
                        "value": item["value"],
                        "original_label": None if unavailable else item["label"],
                        "original_value": None if unavailable else item["value"],
                        **common(original, unavailable),
                    }
                )
        sections[section_name] = converted
    summary_text = "AWS의 성장성과 투자 부담을 함께 점검해야 합니다. [1]"
    return {
        "schema_version": 2,
        "format": legacy["format"],
        "metadata": copy.deepcopy(legacy["metadata"]),
        "one_line_summary": {"text": summary_text, **common(summary_text, False)},
        "plan_execution": plan_execution,
        "sections": sections,
    }


def live_failure_fixture() -> dict[str, Any]:
    fixture = json.loads(_FIXTURE_PATH.read_text(encoding="utf-8"))
    fixture["normalized_report"] = _schema_v2_report(fixture)
    return fixture


def captured_report(fixture: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(fixture["normalized_report"])
