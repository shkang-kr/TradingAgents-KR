# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import asyncio
import copy
import json
import logging
import secrets
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from .bridge import BridgeError
from .report_contract import ReportContractError, validate_structured_report

EventCallback = Callable[[dict[str, Any]], Awaitable[None]]
UNCONFIRMED_PLAN_STEP_REASON = "완료 여부를 확인할 수 없어 건너뛰었습니다."
LOGGER = logging.getLogger(__name__)
PLAN_EXECUTION_CATEGORIES = (
    "approved_plan",
    "completed_steps",
    "failed_steps",
    "capped_steps",
    "skipped_steps",
)


def _plan_execution_counts(value: object) -> dict[str, int]:
    data = value if isinstance(value, dict) else {}
    return {
        category: len(items) if isinstance((items := data.get(category)), list) else 0
        for category in PLAN_EXECUTION_CATEGORIES
    }


def _utf8_safe(value: Any) -> Any:
    if isinstance(value, str):
        return "".join("\uFFFD" if 0xD800 <= ord(character) <= 0xDFFF else character for character in value)
    if isinstance(value, list):
        return [_utf8_safe(item) for item in value]
    if isinstance(value, dict):
        return {
            _utf8_safe(name) if isinstance(name, str) else name: _utf8_safe(item)
            for name, item in value.items()
        }
    return value


class ResearchEngine(Protocol):
    async def stream_turn(
        self,
        *,
        request_id: str,
        question: str,
        phase: str,
        analysis_type: str,
        model: dict[str, Any],
        session: str | None,
        on_event: EventCallback,
    ) -> str: ...

    async def delete_session(self, session: str) -> None: ...

    async def purge_sessions(self) -> None: ...

    async def cancel_all(self) -> None: ...


@dataclass(frozen=True)
class StreamItem:
    id: int
    data: dict[str, Any]


@dataclass
class Research:
    id: str
    owner: str
    question: str
    model: dict[str, Any]
    analysis_type: str
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    last_accessed_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    plan: list[str] = field(default_factory=list)
    plan_steps: list[dict[str, str]] = field(default_factory=list)
    approved_plan: list[str] = field(default_factory=list)
    approved_plan_steps: list[dict[str, str]] = field(default_factory=list)
    activity: dict[str, dict[str, Any]] = field(default_factory=dict)
    revisions: list[str] = field(default_factory=list)
    answer: str | None = None
    report: dict[str, Any] | None = None
    sources: list[dict[str, Any]] = field(default_factory=list)
    adjudication: dict[str, Any] | None = None
    adjudication_ready: bool = False
    report_ready: bool = False
    state: str = "planning"
    phase: str = "plan"
    engine_session: str | None = None
    active: bool = False
    task: asyncio.Task[None] | None = None
    events: deque[StreamItem] = field(default_factory=lambda: deque(maxlen=500))
    next_event_id: int = 1
    condition: asyncio.Condition = field(default_factory=asyncio.Condition)

    async def publish(self, data: dict[str, Any]) -> None:
        safe_data = _utf8_safe(data)
        async with self.condition:
            self.events.append(StreamItem(self.next_event_id, safe_data))
            self.next_event_id += 1
            self.condition.notify_all()


class ResearchNotFound(LookupError):
    pass


class ResearchBusy(RuntimeError):
    pass


class ResearchStateError(RuntimeError):
    pass


class ApprovedPlanChanged(RuntimeError):
    def __init__(self, steps: list[dict[str, Any]]) -> None:
        super().__init__("approved plan changed during execution")
        self.steps = steps


class ResearchManager:
    def __init__(self, engine: ResearchEngine, *, max_inactive: int = 20) -> None:
        if max_inactive < 1:
            raise ValueError("max_inactive must be positive")
        self.engine = engine
        self.max_inactive = max_inactive
        self.researches: dict[str, Research] = {}

    async def start(self) -> None:
        await self.engine.purge_sessions()

    async def create(
        self,
        *,
        owner: str,
        question: str,
        model: dict[str, Any],
        analysis_type: str,
    ) -> Research:
        research = Research(
            id=secrets.token_urlsafe(18),
            owner=owner,
            question=question,
            model=model,
            analysis_type=analysis_type,
        )
        self.researches[research.id] = research
        await self._start(research, question=question, phase="plan", next_state="awaiting_approval")
        return research

    def get(self, research_id: str, owner: str) -> Research:
        research = self.researches.get(research_id)
        if research is None or not secrets.compare_digest(research.owner, owner):
            raise ResearchNotFound(research_id)
        research.last_accessed_at = datetime.now(UTC)
        return research

    async def revise(self, research: Research, revision: str) -> None:
        if research.state != "awaiting_approval":
            raise ResearchStateError("plan is not awaiting revision")
        research.revisions.append(revision)
        await self._start(research, question=revision, phase="revise", next_state="awaiting_approval")

    async def approve(self, research: Research) -> None:
        if research.state != "awaiting_approval":
            raise ResearchStateError("plan is not awaiting approval")
        research.approved_plan_steps = [
            {"id": f"plan-step-{index}", "text": step["text"]}
            for index, step in enumerate(research.plan_steps, 1)
        ]
        research.approved_plan = [step["text"] for step in research.approved_plan_steps]
        research.plan_steps = [
            {**step, "id": approved["id"]}
            for step, approved in zip(research.plan_steps, research.approved_plan_steps, strict=True)
        ]
        research.activity = {}
        research.adjudication = None
        research.adjudication_ready = False
        research.report_ready = False
        await self._start(research, question=research.question, phase="approve", next_state="adjudication_ready")

    async def generate_report(self, research: Research) -> None:
        if (
            research.state != "adjudication_ready"
            or not research.adjudication_ready
            or research.report is None
            or research.adjudication is None
        ):
            raise ResearchStateError("adjudication is not ready")
        research.report_ready = True
        research.state = "ready_for_followup"
        await research.publish(self._state_event(research))

    async def follow_up(self, research: Research, question: str) -> None:
        if research.state != "ready_for_followup":
            raise ResearchStateError("report is not ready for a follow-up")
        research.question = question
        research.plan = []
        research.plan_steps = []
        research.approved_plan = []
        research.approved_plan_steps = []
        research.activity = {}
        research.revisions = []
        research.answer = None
        research.report = None
        research.sources = []
        research.adjudication = None
        research.adjudication_ready = False
        research.report_ready = False
        await self._start(research, question=question, phase="plan", next_state="awaiting_approval")

    async def cancel(self, research: Research) -> None:
        if not research.active or research.task is None:
            raise ResearchStateError("no turn is running")
        research.task.cancel()
        await asyncio.gather(research.task, return_exceptions=True)

    async def _start(self, research: Research, *, question: str, phase: str, next_state: str) -> None:
        if research.active:
            raise ResearchBusy("a turn is already running")
        research.active = True
        research.phase = phase
        research.last_accessed_at = datetime.now(UTC)
        research.state = "running"
        await research.publish({"type": "web.state", "state": "running", "phase": phase})
        research.task = asyncio.create_task(
            self._run(research, question=question, phase=phase, next_state=next_state),
            name=f"research-{research.id}",
        )

    async def _run(self, research: Research, *, question: str, phase: str, next_state: str) -> None:
        failed = False
        approved_plan_changed = False
        held_completion: dict[str, Any] | None = None
        held_report: dict[str, Any] | None = None
        held_sources: list[dict[str, Any]] = []
        held_answer: str | None = None
        open_tools: set[str] = set()
        open_agents: set[str] = set()

        async def on_event(envelope: dict[str, Any]) -> None:
            nonlocal failed, approved_plan_changed, held_completion, held_report, held_sources, held_answer
            envelope = _utf8_safe(envelope)
            event = envelope["event"]
            event_type = event["type"]
            if event_type in {"turn.failed", "agent.failed", "tool.failed", "compaction.failed"}:
                error = event.get("error", {})
                event = {
                    **event,
                    "error": {
                        "kind": error.get("kind", "failed"),
                        "message": "분석 단계에서 오류가 발생했습니다.",
                        **({"code": error["code"]} if isinstance(error.get("code"), str) else {}),
                    },
                }
                envelope = {**envelope, "event": event}
            if event_type == "plan.updated":
                try:
                    research.plan_steps = self._aligned_plan_steps(research, event["steps"])
                except ApprovedPlanChanged as change:
                    approved_plan_changed = True
                    research.plan_steps = [
                        {"text": step["text"], "status": "pending"}
                        for step in change.steps
                    ]
                    research.plan = [step["text"] for step in research.plan_steps]
                    research.approved_plan = []
                    research.approved_plan_steps = []
                    research.activity = {}
                    raise BridgeError("승인 후 조사 계획이 변경되었습니다") from change
                event["steps"] = copy.deepcopy(research.plan_steps)
                research.plan = [step["text"] for step in research.plan_steps]
            elif event_type == "agent.started":
                activity_id = str(envelope.get("run") or f"agent:{event.get('agent', 'unknown')}")
                open_agents.add(activity_id)
                research.activity[f"agent:{activity_id}"] = {
                    "kind": "agent",
                    "id": activity_id,
                    "status": "active",
                    "plan_step_ids": self._active_plan_step_ids(research),
                    "event": dict(event),
                }
            elif event_type in {"agent.completed", "agent.failed", "agent.capped"}:
                activity_id = str(
                    envelope.get("run")
                    or (next(iter(open_agents)) if len(open_agents) == 1 else f"agent:{event.get('agent', 'unknown')}")
                )
                open_agents.discard(activity_id)
                status = {"agent.completed": "done", "agent.failed": "failed", "agent.capped": "capped"}[event_type]
                previous = research.activity.get(f"agent:{activity_id}", {})
                previous_event = previous.get("event", {})
                research.activity[f"agent:{activity_id}"] = {
                    "kind": "agent",
                    "id": activity_id,
                    "status": status,
                    "plan_step_ids": previous.get("plan_step_ids", []),
                    "event": {**previous_event, **event},
                }
            elif event_type == "tool.called" and isinstance(event.get("call"), str):
                call = event["call"]
                open_tools.add(call)
                research.activity[f"tool:{call}"] = {
                    "kind": "tool",
                    "id": call,
                    "status": "active",
                    "plan_step_ids": self._active_plan_step_ids(research),
                    "event": dict(event),
                }
            elif event_type == "tool.coordination" and isinstance(event.get("call"), str):
                call = event["call"]
                previous = research.activity.get(f"tool:{call}", {})
                previous_event = previous.get("event", {})
                research.activity[f"tool:{call}"] = {
                    "kind": "tool",
                    "id": call,
                    "status": "active",
                    "coordination_state": event["state"],
                    "attempts": max(previous.get("attempts", 0), event.get("attempt", 0)),
                    "wait_ms": max(previous.get("wait_ms", 0), event.get("waitMs", 0)),
                    "plan_step_ids": previous.get("plan_step_ids", []),
                    "event": {**previous_event, **event},
                }
            elif event_type in {"tool.completed", "tool.failed"} and isinstance(event.get("call"), str):
                call = event["call"]
                open_tools.discard(call)
                previous = research.activity.get(f"tool:{call}", {})
                previous_event = previous.get("event", {})
                research.activity[f"tool:{call}"] = {
                    "kind": "tool",
                    "id": call,
                    "status": "done" if event_type == "tool.completed" else "failed",
                    "coordination_state": previous.get("coordination_state"),
                    "terminal_result": event.get(
                        "result", "success" if event_type == "tool.completed" else "final_failure"
                    ),
                    "attempts": event.get("attempts", previous.get("attempts", 0)),
                    "wait_ms": event.get("waitMs", previous.get("wait_ms", 0)),
                    "plan_step_ids": previous.get("plan_step_ids", []),
                    "event": {**previous_event, **event},
                }
            elif event_type == "turn.completed" and phase == "approve":
                if held_completion is not None:
                    raise BridgeError("승인된 분석 완료 이벤트가 중복되었습니다")
                sources = list(event.get("sources", []))
                selected_model = research.model.get("model")
                try:
                    report = validate_structured_report(
                        event.get("report"),
                        sources=sources,
                        analysis_type=research.analysis_type,
                        verified_model=selected_model if isinstance(selected_model, str) else None,
                    )
                except ReportContractError as error:
                    raise BridgeError("구조화 보고서가 올바르지 않습니다") from error
                held_completion = envelope
                held_answer = event["answer"]
                held_report = report
                held_sources = sources
                return
            failed = failed or event_type in {"turn.failed", "turn.cancelled"}
            await research.publish(envelope)

        try:
            session = await self.engine.stream_turn(
                request_id=secrets.token_urlsafe(12),
                question=question,
                phase=phase,
                analysis_type=research.analysis_type,
                model=research.model,
                session=research.engine_session,
                on_event=on_event,
            )
            research.engine_session = session
            if phase == "approve":
                if failed:
                    raise BridgeError("승인된 분석이 실패하거나 취소되었습니다")
                if held_completion is None or held_report is None or held_answer is None:
                    raise BridgeError("승인된 분석에 구조화 보고서가 없습니다")
                if open_tools or open_agents:
                    raise BridgeError("분석 활동이 완료되지 않았습니다")
                research.plan_steps = [
                    {
                        **step,
                        **(
                            {"status": "skipped", "reason": UNCONFIRMED_PLAN_STEP_REASON}
                            if step.get("status") in {"pending", "active"}
                            else {}
                        ),
                    }
                    for step in research.plan_steps
                ]
                if any(step.get("status") not in {"done", "skipped"} for step in research.plan_steps):
                    raise BridgeError("조사 계획 상태가 완료되지 않았습니다")
                plan_execution = self._derive_plan_execution(research)
                report_plan = held_report.get("plan_execution")
                if report_plan != plan_execution:
                    LOGGER.warning(
                        "research_engine_failure reason=plan_execution_mismatch "
                        "report_counts=%s manager_counts=%s",
                        _plan_execution_counts(report_plan),
                        _plan_execution_counts(plan_execution),
                    )
                    raise BridgeError("조사 계획 실행 결과와 보고서 연결이 일치하지 않습니다")
                research.answer = held_answer
                research.report = held_report
                research.sources = held_sources
                research.adjudication = self._build_adjudication(
                    report=held_report,
                    sources=held_sources,
                    plan_execution=plan_execution,
                )
                research.adjudication_ready = True
                research.report_ready = False
            research.state = "error" if failed else next_state
            await research.publish(self._state_event(research))
        except asyncio.CancelledError:
            research.state = "cancelled"
            research.report = None
            research.sources = []
            research.answer = None
            research.adjudication = None
            research.adjudication_ready = False
            research.report_ready = False
            await research.publish({"type": "web.state", "state": "cancelled", "phase": phase})
        except BridgeError as error:
            research.report = None
            research.sources = []
            research.answer = None
            research.adjudication = None
            research.adjudication_ready = False
            research.report_ready = False
            if error.diagnostic is not None:
                LOGGER.warning(
                    "research_engine_failure reason=%s stage=%s issue_count=%s issues=%s",
                    error.diagnostic["reason"],
                    error.diagnostic["stage"],
                    error.diagnostic["issue_count"],
                    error.diagnostic["issues"],
                )
            if approved_plan_changed:
                research.state = "awaiting_approval"
                await research.publish(
                    {
                        "type": "web.notice",
                        "message": "조사 범위가 달라져 수정된 계획을 다시 확인해 주세요.",
                    }
                )
                await research.publish(self._state_event(research))
            else:
                research.state = "error"
                await research.publish(
                    {
                        "type": "web.error",
                        "message": "분석 엔진 요청을 완료하지 못했습니다.",
                    }
                )
                await research.publish({"type": "web.state", "state": "error", "phase": phase})
        finally:
            research.active = False
            research.last_accessed_at = datetime.now(UTC)
            await self._evict_inactive()

    async def _evict_inactive(self) -> None:
        inactive = sorted(
            (research for research in self.researches.values() if not research.active),
            key=lambda research: (research.last_accessed_at, research.created_at, research.id),
        )
        evicted = inactive[: max(0, len(inactive) - self.max_inactive)]
        for research in evicted:
            self.researches.pop(research.id, None)
        for session in {research.engine_session for research in evicted if research.engine_session}:
            await self.engine.delete_session(session)

    def _aligned_plan_steps(self, research: Research, steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if research.approved_plan_steps:
            approved_texts = [step["text"] for step in research.approved_plan_steps]
            incoming_texts = [step.get("text") for step in steps]
            if incoming_texts != approved_texts:
                raise ApprovedPlanChanged([dict(step) for step in steps])
            return [
                {**dict(step), "id": approved["id"]}
                for step, approved in zip(steps, research.approved_plan_steps, strict=True)
            ]
        return [dict(step) for step in steps]

    def _active_plan_step_ids(self, research: Research) -> list[str]:
        return [
            step["id"]
            for step in research.plan_steps
            if step.get("status") == "active" and isinstance(step.get("id"), str)
        ]

    def _derive_plan_execution(self, research: Research) -> dict[str, Any]:
        approved = copy.deepcopy(research.approved_plan_steps)
        by_id = {step["id"]: step["text"] for step in approved}

        def outcome(
            identifier: str,
            *,
            detail: str,
            reason: str | None,
            actor: str,
        ) -> dict[str, Any]:
            return {
                "plan_step_id": identifier,
                "plan_step": by_id[identifier],
                "detail": detail,
                "reason": reason,
                "actor": actor,
                "stage": "리서치 실행",
            }

        completed: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for step in research.plan_steps:
            identifier = step.get("id")
            if not isinstance(identifier, str) or identifier not in by_id:
                continue
            if step.get("status") == "done":
                completed.append(
                    outcome(identifier, detail=by_id[identifier], reason=None, actor="조사 에이전트")
                )
            elif step.get("status") == "skipped":
                skipped.append(
                    outcome(
                        identifier,
                        detail=by_id[identifier],
                        reason=(
                            UNCONFIRMED_PLAN_STEP_REASON
                            if step.get("reason") == UNCONFIRMED_PLAN_STEP_REASON
                            else "계획 실행 중 이 단계를 건너뛰었습니다."
                        ),
                        actor="조사 에이전트",
                    )
                )

        def activity_outcomes(status: str) -> list[dict[str, Any]]:
            seen: set[str] = set()
            results: list[dict[str, Any]] = []
            for activity in research.activity.values():
                if activity.get("status") != status:
                    continue
                event = activity.get("event", {})
                for identifier in activity.get("plan_step_ids", []):
                    if identifier not in by_id or identifier in seen:
                        continue
                    seen.add(identifier)
                    if status == "failed":
                        is_tool = activity.get("kind") == "tool"
                        detail = event.get("label")
                        results.append(
                            outcome(
                                identifier,
                                detail=(
                                    detail
                                    if isinstance(detail, str) and detail
                                    else "조사 에이전트 실행"
                                ),
                                reason=(
                                    "조사 도구가 결과를 반환하지 못했습니다."
                                    if is_tool
                                    else "조사 에이전트가 결과를 반환하지 못했습니다."
                                ),
                                actor="조사 도구" if is_tool else "조사 에이전트",
                            )
                        )
                    else:
                        detail = event.get("label")
                        results.append(
                            outcome(
                                identifier,
                                detail=(
                                    detail
                                    if isinstance(detail, str) and detail
                                    else "조사 에이전트 실행"
                                ),
                                reason="실행 한도에 도달해 조사가 제한되었습니다.",
                                actor="조사 에이전트",
                            )
                        )
            return results

        return {
            "approved_plan": approved,
            "completed_steps": completed,
            "failed_steps": activity_outcomes("failed"),
            "capped_steps": activity_outcomes("capped"),
            "skipped_steps": skipped,
        }

    def _build_adjudication(
        self,
        *,
        report: dict[str, Any],
        sources: list[dict[str, Any]],
        plan_execution: dict[str, Any],
    ) -> dict[str, Any]:
        findings: list[dict[str, Any]] = [
            {"section": "one_line_summary", "index": 0, **copy.deepcopy(report["one_line_summary"])}
        ]
        for section, items in report["sections"].items():
            for index, item in enumerate(items):
                findings.append({"section": section, "index": index, **copy.deepcopy(item)})
        return {
            "schema_version": 1,
            "plan_execution": copy.deepcopy(plan_execution),
            "findings": findings,
            "sources": copy.deepcopy(sources),
        }

    def _state_event(self, research: Research) -> dict[str, Any]:
        event: dict[str, Any] = {
            "type": "web.state",
            "state": research.state,
            "phase": research.phase,
            "adjudication_ready": research.adjudication_ready,
            "report_ready": research.report_ready,
        }
        if research.plan_steps:
            event["plan_steps"] = [dict(step) for step in research.plan_steps]
        if research.activity:
            event["activity"] = [dict(item) for item in research.activity.values()]
        if research.state == "awaiting_approval":
            event["plan"] = list(research.plan)
        elif research.state == "adjudication_ready" and research.adjudication is not None:
            event["adjudication"] = copy.deepcopy(research.adjudication)
        elif research.state == "ready_for_followup" and research.report is not None:
            event["report"] = copy.deepcopy(research.report)
            event["sources"] = copy.deepcopy(research.sources)
            if research.adjudication is not None:
                event["adjudication"] = copy.deepcopy(research.adjudication)
        return event

    async def stream(self, research: Research, after: int = 0, *, once: bool = False) -> AsyncIterator[str]:
        cursor = max(after, 0)
        yield "retry: 1500\n\n"
        while True:
            async with research.condition:
                first_id = research.events[0].id if research.events else None
                last_id = research.events[-1].id if research.events else None
                replay_gap = first_id is not None and cursor < first_id - 1
                pending = [] if replay_gap else [item for item in research.events if item.id > cursor]
                if not replay_gap and not pending:
                    if once:
                        return
                    await research.condition.wait()
                    continue
            if replay_gap and last_id is not None:
                cursor = last_id
                snapshot = json.dumps(self._state_event(research), ensure_ascii=False, separators=(",", ":"))
                yield f"id: {last_id}\ndata: {snapshot}\n\n"
                if once:
                    return
                continue
            for item in pending:
                cursor = item.id
                payload = json.dumps(item.data, ensure_ascii=False, separators=(",", ":"))
                yield f"id: {item.id}\ndata: {payload}\n\n"
            if once:
                return

    async def close(self) -> None:
        tasks = [research.task for research in self.researches.values() if research.task and not research.task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self.engine.cancel_all()
        sessions = {research.engine_session for research in self.researches.values() if research.engine_session}
        self.researches.clear()
        for session in sessions:
            await self.engine.delete_session(session)
