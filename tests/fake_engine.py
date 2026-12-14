# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import asyncio
import copy
import threading
from datetime import UTC, datetime
from typing import Any

from tradingagents_web.bridge import BridgeError


def plan_execution_fixture(plan_texts: list[str], *, mixed: bool = False) -> dict[str, Any]:
    approved = [
        {"id": f"plan-step-{index}", "text": text}
        for index, text in enumerate(plan_texts, 1)
    ]

    def outcome(
        index: int,
        *,
        detail: str | None = None,
        reason: str | None = None,
        actor: str = "조사 에이전트",
    ) -> dict[str, Any]:
        step = approved[index]
        return {
            "plan_step_id": step["id"],
            "plan_step": step["text"],
            "detail": detail or step["text"],
            "reason": reason,
            "actor": actor,
            "stage": "리서치 실행",
        }

    if not mixed:
        return {
            "approved_plan": approved,
            "completed_steps": [outcome(index) for index in range(len(approved))],
            "failed_steps": [],
            "capped_steps": [],
            "skipped_steps": [],
        }
    return {
        "approved_plan": approved,
        "completed_steps": [outcome(index) for index in (0, 1, 3)],
        "failed_steps": [
            outcome(
                0,
                detail="NVDA daily price history",
                reason="조사 도구가 결과를 반환하지 못했습니다.",
                actor="조사 도구",
            )
        ],
        "capped_steps": [
            outcome(
                1,
                detail="Equity Research",
                reason="실행 한도에 도달해 조사가 제한되었습니다.",
            )
        ],
        "skipped_steps": [
            outcome(2, reason="계획 실행 중 이 단계를 건너뛰었습니다.")
        ],
    }


def structured_report_fixture(
    analysis_type: str,
    model: str,
    report_date: str = "2026-01-02",
    plan_texts: list[str] | None = None,
) -> dict[str, Any]:
    metadata = {
        "company": "NVIDIA <img src=x onerror=alert(1)>",
        "ticker": "NVDA",
        "report_date": report_date,
        "verified_model": model,
    }
    plan_texts = plan_texts or ["질문 범위 분석", "미국 시장 자료와 기업 공시 종합"]
    plan_execution = plan_execution_fixture(plan_texts)
    approved_plan = plan_execution["approved_plan"]
    def common(original: str | None, disposition: str = "accepted") -> dict[str, Any]:
        unavailable = disposition == "unverified"
        return {
            "original_text": original,
            "disposition": disposition,
            "reason": (
                "근거와 인용 형식을 확인했습니다."
                if disposition == "accepted"
                else (
                    "수치 주장을 뒷받침하는 출처를 확인할 수 없어 평가에서 제외했습니다."
                    if disposition == "rejected"
                    else "내용이 제공되지 않아 확인할 수 없습니다."
                )
            ),
            "actor": "계약 검증기",
            "stage": "근거 및 인용 평가",
            "source_ids": ["e1"] if disposition == "accepted" else [],
            "plan_step": approved_plan[min(1, len(approved_plan) - 1)]["text"],
            "plan_step_id": approved_plan[min(1, len(approved_plan) - 1)]["id"],
            "unavailable": unavailable,
        }
    def block(text: str, disposition: str = "accepted") -> dict[str, Any]:
        display = text if disposition != "unverified" else "확인되지 않음: 근거를 확보하지 못했습니다."
        return {"text": display, **common(text, disposition)}
    def unavailable_block(original: str) -> dict[str, Any]:
        return {
            "text": "확인되지 않음: 근거를 확보하지 못했습니다.",
            **common(original, "unverified"),
        }
    summary_text = "검증된 시장 자료와 공시에 따르면 성장성과 위험을 함께 살펴야 합니다. [1]"
    one_line_summary = {"text": summary_text, **common(summary_text)}

    if analysis_type == "report":
        metric_text = "검증 지표: 100 [1]"
        return {
            "schema_version": 2,
            "format": "A",
            "metadata": metadata,
            "one_line_summary": one_line_summary,
            "plan_execution": plan_execution,
            "sections": {
                "key_metrics": [
                    {
                        "label": "검증 지표",
                        "value": "100 [1]",
                        "original_text": metric_text,
                        "original_label": "검증 지표",
                        "original_value": "100 [1]",
                        **common(metric_text),
                    }
                ],
                "investment_thesis": [block("한국어 투자 의견입니다. <script>alert(1)</script> [1]")],
                "upside_factors": [block("매출은 900% 증가했습니다.", "rejected")],
                "key_risks": [unavailable_block("공식 전망 자료를 확보하지 못했습니다.")],
            },
        }
    return {
        "schema_version": 2,
        "format": "C",
        "metadata": metadata,
        "one_line_summary": one_line_summary,
        "plan_execution": plan_execution,
        "sections": {
            "executive_summary": [
                block("한국어 종합 분석 요약입니다. <script>alert(1)</script> [1]"),
                block("영업이익은 900% 증가했습니다.", "rejected"),
                unavailable_block("경쟁사 전망은 추가 자료가 필요합니다."),
            ],
            "company_business_model": [block("기업 및 비즈니스 모델입니다. [1]")],
            "industry_competition": [block("산업 및 경쟁 분석입니다. [1]")],
            "results_financial_condition": [block("실적 및 재무 상태입니다. [1]")],
            "valuation": [unavailable_block("가치 평가 근거를 확보하지 못했습니다.")],
            "price_technical_analysis": [block("주가 및 기술적 분석입니다. [1]")],
            "catalysts_and_risks": [block("촉매 및 위험입니다. [1]")],
            "monitoring_indicators": [block("모니터링 지표입니다. [1]")],
        },
    }


class FixtureEngine:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.seq = 0
        self.cancelled = False
        self.deleted_sessions: list[str] = []
        self.purge_count = 0
        self.approval_count = 0
        self.report_dates = ["2026-01-02"]
        self.invalid_report_format = False
        self.tool_summary = "Market data ready"
        self.tool_args = {"symbol": "NVDA"}
        self.omit_approval_completion = False
        self.omit_agent_completion = False
        self.omit_tool_completion = False
        self.mixed_plan_outcomes = False
        self.delay_terminal_events = False
        self.change_plan_after_approval = False
        self.mismatched_plan_execution = False
        self.duplicate_approval_completion = False
        self.fail_after_approval_completion = False
        self.report_override: dict[str, Any] | None = None
        self.live_failure_fixture: dict[str, Any] | None = None
        self.coordination_events: list[dict[str, Any]] = [
            {
                "type": "tool.coordination",
                "call": "call-1",
                "state": "waiting_quota",
                "attempt": 1,
                "waitMs": 1250,
                "code": "quota",
            }
        ]
        self.tool_failure_result: str | None = None
        self.settle_gate: threading.Event | None = None
        self.completion_sent = threading.Event()
        self.last_plan_steps: list[dict[str, str]] = []

    async def stream_turn(self, *, request_id, question, phase, analysis_type, model, session, on_event):
        self.calls.append(
            {
                "request_id": request_id,
                "question": question,
                "phase": phase,
                "analysis_type": analysis_type,
                "model": model,
                "session": session,
            }
        )
        current_session = session or "fixture-session"
        if question == "오류 유발":
            raise BridgeError("sentinel-private-provider-error")
        if question == "중지 대기":
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                self.cancelled = True
                raise
        turn = f"t{len(self.calls)}"
        mode = "auto" if phase == "approve" else "plan"
        await on_event(self._event(current_session, turn, {"type": "turn.started", "question": question, "mode": mode}))
        if phase in {"plan", "revise"}:
            prefix = "수정된 범위" if phase == "revise" else "질문 범위"
            if self.live_failure_fixture is not None and phase == "plan":
                plan_steps = copy.deepcopy(self.live_failure_fixture["plan_transitions"][0]["steps"])
            elif self.mixed_plan_outcomes:
                plan_steps = [
                    {"text": text, "status": "pending"}
                    for text in (
                        "시장 자료 수집",
                        "공시와 재무 검토",
                        "가치 평가",
                        "보고서 구성",
                    )
                ]
            else:
                plan_steps = [
                    {"text": f"{prefix}: {question}", "status": "pending"},
                    {"text": "미국 시장 자료와 기업 공시 종합", "status": "pending"},
                ]
            self.last_plan_steps = copy.deepcopy(plan_steps)
            await on_event(
                self._event(
                    current_session,
                    turn,
                    {
                        "type": "plan.updated",
                        "steps": plan_steps,
                    },
                )
            )
            await on_event(
                self._event(
                    current_session,
                    turn,
                    {
                        "type": "turn.completed",
                        "answer": "조사 계획입니다.",
                        "usage": {"inputTokens": 1, "outputTokens": 1},
                        "durationMs": 1,
                    },
                )
            )
        else:
            if self.omit_approval_completion:
                return current_session
            live_fixture = self.live_failure_fixture
            report_date = self.report_dates[min(self.approval_count, len(self.report_dates) - 1)]
            self.approval_count += 1
            if live_fixture is None:
                report = (
                    copy.deepcopy(self.report_override)
                    if self.report_override is not None
                    else structured_report_fixture(
                        analysis_type,
                        model["model"],
                        report_date,
                        [step["text"] for step in self.last_plan_steps],
                    )
                )
                sources = [
                    {
                        "n": 1,
                        "id": "e1",
                        "tool": "market_data",
                        "label": "NVDA <script>alert(1)</script>",
                        "subject": "NVDA-SUBJECT",
                        "source": "javascript:alert(1)",
                        "asOf": "2026-01-02",
                    }
                ]
            else:
                report = copy.deepcopy(live_fixture["normalized_report"])
                sources = copy.deepcopy(live_fixture["sources"])
            if self.mismatched_plan_execution:
                report["plan_execution"]["completed_steps"][0]["detail"] = "보고서가 만든 다른 실행 결과"
            if self.invalid_report_format:
                report["format"] = []
            await on_event(
                self._event(
                    current_session,
                    turn,
                    {
                        "type": "agent.started",
                        "agent": "main",
                        "label": "Report Synthesis",
                        "tier": "deep",
                        "model": model["model"],
                    },
                    run=f"{turn}.main",
                )
            )
            if self.change_plan_after_approval:
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        {
                            "type": "plan.updated",
                            "steps": [
                                {"text": "새 범위 재검토", "status": "pending"},
                                {"text": "보고서 구성", "status": "pending"},
                            ],
                        },
                    )
                )
            if live_fixture is not None:
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        {
                            "type": "plan.updated",
                            "steps": copy.deepcopy(live_fixture["plan_transitions"][1]["steps"]),
                        },
                    )
                )
            elif self.mixed_plan_outcomes:
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        {
                            "type": "plan.updated",
                            "steps": [
                                {**step, "status": "active" if index == 0 else "pending"}
                                for index, step in enumerate(self.last_plan_steps)
                            ],
                        },
                    )
                )
            await on_event(
                self._event(
                    current_session,
                    turn,
                    {
                        "type": "tool.called",
                        "call": "call-1",
                        "name": "price_history",
                        "args": self.tool_args,
                        "label": "NVDA daily price history",
                        "kind": "data",
                    },
                )
            )
            for coordination_event in self.coordination_events:
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        copy.deepcopy(coordination_event),
                    )
                )
            if not self.omit_tool_completion:
                tool_event = (
                    {
                        "type": "tool.failed",
                        "call": "call-1",
                        "result": self.tool_failure_result or "final_failure",
                        "attempts": 1,
                        "waitMs": 1250,
                        "error": {"kind": "fixture", "message": "captured tool failure"},
                    }
                    if live_fixture is not None or self.mixed_plan_outcomes
                    else {
                        "type": "tool.completed",
                        "call": "call-1",
                        "result": "success",
                        "attempts": 2,
                        "waitMs": 1500,
                        "summary": self.tool_summary,
                        "chars": 20,
                        "source": "fixture",
                        "evidence": "e1",
                    }
                )
                if not (self.mixed_plan_outcomes and self.delay_terminal_events):
                    await on_event(self._event(current_session, turn, tool_event))
            if self.mixed_plan_outcomes:
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        {
                            "type": "plan.updated",
                            "steps": [
                                {
                                    **step,
                                    "status": "done" if index == 0 else ("active" if index == 1 else "pending"),
                                }
                                for index, step in enumerate(self.last_plan_steps)
                            ],
                        },
                    )
                )
                if self.delay_terminal_events:
                    await on_event(
                        self._event(
                            current_session,
                            turn,
                            {
                                "type": "tool.failed",
                                "call": "call-1",
                                "error": {"kind": "fixture", "message": "captured tool failure"},
                            },
                        )
                    )
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        {
                            "type": "agent.started",
                            "agent": "equity",
                            "label": "Equity Research",
                            "tier": "deep",
                            "model": model["model"],
                        },
                        run=f"{turn}.equity",
                    )
                )
                if not self.delay_terminal_events:
                    await on_event(
                        self._event(
                            current_session,
                            turn,
                            {"type": "agent.capped", "cap": "steps"},
                            run=f"{turn}.equity",
                        )
                    )
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        {
                            "type": "plan.updated",
                            "steps": [
                                {
                                    **step,
                                    "status": "skipped" if index == 2 else "done",
                                    **({"reason": "자료를 확보하지 못해 건너뛰었습니다."} if index == 2 else {}),
                                }
                                for index, step in enumerate(self.last_plan_steps)
                            ],
                        },
                    )
                )
                if self.delay_terminal_events:
                    await on_event(
                        self._event(
                            current_session,
                            turn,
                            {"type": "agent.capped", "cap": "steps"},
                            run=f"{turn}.equity",
                        )
                    )
            elif live_fixture is None:
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        {
                            "type": "plan.updated",
                            "steps": [
                                {
                                    "text": text,
                                    "status": "done",
                                }
                                for text in (step["text"] for step in self.last_plan_steps)
                            ],
                        },
                    )
                )
            else:
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        {"type": "notice", "code": "cap_steps", "level": "warn"},
                    )
                )
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        {
                            "type": "agent.started",
                            "agent": "risk",
                            "label": "Risk Analysis",
                            "tier": "deep",
                            "model": model["model"],
                        },
                        run=f"{turn}.risk",
                    )
                )
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        {"type": "agent.capped", "cap": "steps"},
                        run=f"{turn}.risk",
                    )
                )
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        {
                            "type": "plan.updated",
                            "steps": copy.deepcopy(live_fixture["plan_transitions"][2]["steps"]),
                        },
                    )
                )
            if self.mixed_plan_outcomes:
                report["plan_execution"] = plan_execution_fixture(
                    [step["text"] for step in self.last_plan_steps],
                    mixed=True,
                )
            if not self.omit_agent_completion:
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        {"type": "agent.completed", "report": "fixture analysis complete"},
                        run=f"{turn}.main",
                    )
                )
            completion = {
                "type": "turn.completed",
                "answer": (
                    "캡처된 종합 분석 보고서입니다."
                    if live_fixture is not None
                    else (
                        "기업: NVIDIA <img src=x onerror=alert(1)>\n"
                        "티커: NVDA\n핵심 지표\n- 검증 지표: 100 [1]\n"
                        "투자 의견\n- 한국어 투자 의견입니다. <script>alert(1)</script> [1]"
                        if analysis_type == "report"
                        else "기업: NVIDIA <img src=x onerror=alert(1)>\n"
                        "티커: NVDA\n요약\n- 한국어 종합 분석 요약입니다. "
                        "<script>alert(1)</script> [1]"
                    )
                ),
                "report": report,
                "sources": sources,
                "usage": {"inputTokens": 2, "outputTokens": 2},
                "durationMs": 2,
            }
            await on_event(self._event(current_session, turn, completion))
            if self.duplicate_approval_completion:
                await on_event(self._event(current_session, turn, copy.deepcopy(completion)))
            if self.fail_after_approval_completion:
                await on_event(
                    self._event(
                        current_session,
                        turn,
                        {
                            "type": "turn.failed",
                            "error": {"kind": "fixture", "message": "late terminal failure"},
                        },
                    )
                )
            self.completion_sent.set()
            if self.settle_gate is not None:
                await asyncio.to_thread(self.settle_gate.wait)
        return current_session

    def _event(
        self,
        session: str,
        turn: str,
        event: dict[str, Any],
        *,
        run: str | None = None,
    ) -> dict[str, Any]:
        envelope = {
            "v": 1,
            "seq": self.seq,
            "ts": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "session": session,
            "turn": turn,
            **({"run": run} if run else {}),
            "event": event,
        }
        self.seq += 1
        return envelope

    async def delete_session(self, session: str) -> None:
        self.deleted_sessions.append(session)

    async def purge_sessions(self) -> None:
        self.purge_count += 1

    async def cancel_all(self) -> None:
        return None
