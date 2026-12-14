# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import asyncio
import json
import subprocess
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from .report_contract import ReportContractError, validate_structured_report
from .runtime_environment import RuntimeEnvironmentError, child_environment


class BridgeError(RuntimeError):
    def __init__(self, message: str, *, diagnostic: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.diagnostic = diagnostic


MAX_JSONL_FRAME_BYTES = 4_000_000
COORDINATION_STATES = frozenset(
    {"queued", "waiting_quota", "waiting_cooldown", "in_flight", "retry_wait"}
)
SUCCESSFUL_TOOL_RESULTS = frozenset({"success"})
FAILED_TOOL_RESULTS = frozenset(
    {"cancelled", "deadline_exceeded", "provider_unavailable", "final_failure"}
)
SENSITIVE_COORDINATION_FIELDS = frozenset(
    {
        "account",
        "accountId",
        "apiKey",
        "args",
        "identity",
        "key",
        "origin",
        "provider",
        "question",
        "quotaIdentity",
        "request",
        "requestArgs",
        "sourceContent",
        "url",
    }
)


REPORT_DIAGNOSTIC_STAGES = frozenset({"parse", "structure", "final"})
REPORT_DIAGNOSTIC_CODES = frozenset(
    {
        "invalid_json",
        "invalid_type",
        "invalid_value",
        "too_big",
        "too_small",
        "invalid_format",
        "not_multiple_of",
        "unrecognized_keys",
        "invalid_union",
        "invalid_key",
        "invalid_element",
        "custom",
        "schema_issue",
        "format_mismatch",
        "final_validation",
    }
)
REPORT_DIAGNOSTIC_PATH_SEGMENTS = frozenset(
    {
        "schema_version",
        "format",
        "metadata",
        "company",
        "ticker",
        "one_line_summary",
        "text",
        "plan_step",
        "sections",
        "key_metrics",
        "investment_thesis",
        "upside_factors",
        "key_risks",
        "executive_summary",
        "company_business_model",
        "industry_competition",
        "results_financial_condition",
        "valuation",
        "price_technical_analysis",
        "catalysts_and_risks",
        "monitoring_indicators",
        "label",
        "value",
    }
)


class EngineBridge:
    def __init__(
        self,
        home: Path,
        executable: Path | None = None,
        *,
        test_harness: bool = False,
    ) -> None:
        root = Path(__file__).resolve().parents[2]
        self.home = home
        self.executable = executable or root / "engine" / "dist-bin" / "tradingagents-web-engine"
        self.test_harness = test_harness
        self._processes: set[asyncio.subprocess.Process] = set()

    def _environment(self) -> dict[str, str]:
        try:
            return child_environment(self.home)
        except RuntimeEnvironmentError as error:
            raise BridgeError(str(error)) from error

    def _argv(self) -> list[str]:
        return [str(self.executable), *(["--test-harness"] if self.test_harness else [])]

    def _request(self, payload: dict[str, Any], secret: str | None = None) -> dict[str, Any]:
        try:
            process = subprocess.run(
                self._argv(),
                input=json.dumps(payload, ensure_ascii=False) + "\n",
                text=True,
                capture_output=True,
                timeout=25,
                check=False,
                env=self._environment(),
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise BridgeError("엔진 확인 요청을 완료하지 못했습니다") from error
        if secret and (secret in process.stdout or secret in process.stderr):
            raise BridgeError("엔진이 비밀 값을 출력했습니다")
        lines = [line for line in process.stdout.splitlines() if line.strip()]
        if process.returncode != 0 or len(lines) != 1:
            raise BridgeError("엔진 확인 요청이 실패했습니다")
        try:
            response = json.loads(lines[0])
        except json.JSONDecodeError as error:
            raise BridgeError("엔진 응답을 읽지 못했습니다") from error
        if not isinstance(response, dict) or response.get("ok") is not True:
            raise BridgeError("자격 증명을 확인하지 못했습니다")
        return response

    def verify_tauric(self, candidate: str) -> None:
        self._request({"command": "verify-tauric", "candidate": candidate}, candidate)

    def verify_model(self, candidate: str, base_url: str, model: str) -> None:
        self._request(
            {
                "command": "verify-model",
                "candidate": candidate,
                "baseURL": base_url,
                "model": model,
            },
            candidate,
        )

    async def delete_session(self, session: str) -> None:
        await asyncio.to_thread(self._request, {"command": "delete-session", "session": session})

    async def purge_sessions(self) -> None:
        await asyncio.to_thread(self._request, {"command": "purge-sessions"})

    async def stream_turn(
        self,
        *,
        request_id: str,
        question: str,
        phase: str,
        analysis_type: str,
        model: dict[str, Any],
        session: str | None,
        on_event: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> str:
        command = {
            "command": "turn",
            "requestId": request_id,
            "question": question,
            "phase": phase,
            "analysisType": analysis_type,
            "model": model,
            **({"session": session} if session else {}),
        }
        try:
            process = await asyncio.create_subprocess_exec(
                *self._argv(),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=self._environment(),
                limit=MAX_JSONL_FRAME_BYTES + 1,
            )
        except OSError as error:
            raise BridgeError("분석 엔진을 시작하지 못했습니다") from error
        self._processes.add(process)
        stderr_task = asyncio.create_task(_drain(process.stderr))
        completed_session: str | None = None
        try:
            assert process.stdin is not None
            assert process.stdout is not None
            process.stdin.write((json.dumps(command, ensure_ascii=False) + "\n").encode())
            await process.stdin.drain()
            process.stdin.close()
            await process.stdin.wait_closed()
            while line := await process.stdout.readline():
                response = _parse_response(line, request_id)
                if "event" in response:
                    await on_event(validate_event_envelope(response["event"]))
                elif response.get("done") is True and isinstance(response.get("session"), str):
                    completed_session = response["session"]
                else:
                    raise BridgeError("분석 엔진 응답이 올바르지 않습니다")
            return_code = await process.wait()
            await stderr_task
            if return_code != 0 or completed_session is None:
                raise BridgeError("분석 엔진 요청이 실패했습니다")
            return completed_session
        except asyncio.CancelledError:
            await _stop(process)
            raise
        except BridgeError as error:
            await _stop(process)
            raise BridgeError("분석 엔진 요청이 실패했습니다", diagnostic=error.diagnostic) from None
        except (OSError, UnicodeError, ValueError):
            await _stop(process)
            raise BridgeError("분석 엔진 요청이 실패했습니다") from None
        finally:
            if not stderr_task.done():
                stderr_task.cancel()
                await asyncio.gather(stderr_task, return_exceptions=True)
            self._processes.discard(process)

    async def cancel_all(self) -> None:
        await asyncio.gather(*(_stop(process) for process in tuple(self._processes)), return_exceptions=True)


async def _drain(stream: asyncio.StreamReader | None) -> None:
    if stream is None:
        return
    while await stream.read(8192):
        pass


async def _stop(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    process.terminate()
    try:
        await asyncio.wait_for(process.wait(), timeout=3)
    except TimeoutError:
        process.kill()
        await process.wait()


def _parse_response(line: bytes, request_id: str) -> dict[str, Any]:
    if len(line) > MAX_JSONL_FRAME_BYTES:
        raise BridgeError("분석 엔진 응답이 너무 큽니다")
    try:
        value = json.loads(line.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise BridgeError("분석 엔진 응답을 읽지 못했습니다") from error
    if not isinstance(value, dict) or value.get("requestId") != request_id:
        raise BridgeError("분석 엔진 응답 식별자가 올바르지 않습니다")
    if value.get("ok") is not True:
        diagnostic = _report_composition_diagnostic(value)
        raise BridgeError("분석 엔진이 요청을 거부했습니다", diagnostic=diagnostic)
    return value


def _report_composition_diagnostic(value: dict[str, Any]) -> dict[str, Any] | None:
    if value.get("reason") != "report_schema_mismatch":
        return None
    diagnostic = value.get("diagnostic")
    if not isinstance(diagnostic, dict) or set(diagnostic) != {"stage", "issueCount", "issues"}:
        return None
    stage = diagnostic.get("stage")
    issue_count = diagnostic.get("issueCount")
    issues = diagnostic.get("issues")
    if (
        stage not in REPORT_DIAGNOSTIC_STAGES
        or not _bounded_integer(issue_count, 1, 10_000)
        or not isinstance(issues, list)
        or not 1 <= len(issues) <= 8
        or len(issues) > issue_count
    ):
        return None
    sanitized_issues: list[dict[str, str]] = []
    for issue in issues:
        if not isinstance(issue, dict) or set(issue) != {"path", "code"}:
            return None
        path = issue.get("path")
        code = issue.get("code")
        if not isinstance(path, str) or not _valid_report_diagnostic_path(path):
            return None
        if not isinstance(code, str) or code not in REPORT_DIAGNOSTIC_CODES:
            return None
        sanitized_issues.append({"path": path, "code": code})
    return {
        "reason": "report_schema_mismatch",
        "stage": stage,
        "issue_count": issue_count,
        "issues": sanitized_issues,
    }


def _valid_report_diagnostic_path(path: str) -> bool:
    if path == "$":
        return True
    parts = path.split(".")
    return bool(parts) and all(
        part.isdecimal() or part in REPORT_DIAGNOSTIC_PATH_SEGMENTS for part in parts
    )


def validate_event_envelope(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or value.get("v") != 1:
        raise BridgeError("지원하지 않는 이벤트 형식입니다")
    seq = value.get("seq")
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
        raise BridgeError("이벤트 순서가 올바르지 않습니다")
    timestamp = value.get("ts")
    if not isinstance(timestamp, str):
        raise BridgeError("이벤트 시간이 올바르지 않습니다")
    try:
        datetime.fromisoformat(timestamp)
    except ValueError as error:
        raise BridgeError("이벤트 시간이 올바르지 않습니다") from error
    for name in ("session",):
        if not isinstance(value.get(name), str) or not value[name]:
            raise BridgeError("이벤트 세션이 올바르지 않습니다")
    for name in ("turn", "run", "parent"):
        if name in value and (not isinstance(value[name], str) or not value[name]):
            raise BridgeError("이벤트 식별자가 올바르지 않습니다")
    event = value.get("event")
    if not isinstance(event, dict) or not isinstance(event.get("type"), str) or not event["type"]:
        raise BridgeError("이벤트 내용이 올바르지 않습니다")
    _validate_known_event(event)
    return value


def _validate_known_event(event: dict[str, Any]) -> None:
    event_type = event["type"]
    if (
        event_type in {"tool.coordination", "tool.completed", "tool.failed"}
        and SENSITIVE_COORDINATION_FIELDS.intersection(event)
    ):
        raise BridgeError("도구 조정 이벤트에 허용되지 않은 필드가 있습니다")
    if event_type == "plan.updated":
        steps = event.get("steps")
        if not isinstance(steps, list) or any(
            not isinstance(step, dict)
            or not isinstance(step.get("text"), str)
            or step.get("status") not in {"pending", "active", "done", "skipped"}
            for step in steps
        ):
            raise BridgeError("계획 이벤트가 올바르지 않습니다")
    elif event_type == "turn.completed":
        if not isinstance(event.get("answer"), str):
            raise BridgeError("완료 이벤트가 올바르지 않습니다")
        sources = event.get("sources", [])
        if not isinstance(sources, list) or any(not _valid_source(source) for source in sources):
            raise BridgeError("출처 이벤트가 올바르지 않습니다")
        if "report" in event:
            try:
                event["report"] = validate_structured_report(event["report"], sources=sources)
            except ReportContractError as error:
                raise BridgeError("구조화 보고서가 올바르지 않습니다") from error
    elif event_type in {"turn.started", "model.text.delta", "model.reasoning.delta"}:
        required = "question" if event_type == "turn.started" else "text"
        if not isinstance(event.get(required), str):
            raise BridgeError("텍스트 이벤트가 올바르지 않습니다")
    elif event_type == "tool.coordination":
        allowed = {"type", "call", "state", "attempt", "waitMs", "code"}
        if (
            set(event) - allowed
            or not isinstance(event.get("call"), str)
            or event.get("state") not in COORDINATION_STATES
            or not _bounded_integer(event.get("attempt"), 0, 4)
            or ("waitMs" in event and not _bounded_number(event["waitMs"], 0, 600_000))
            or (
                "code" in event
                and event["code"] not in {"quota", "cooldown", "rate_limited", "lock_busy"}
            )
        ):
            raise BridgeError("요청 조정 이벤트가 올바르지 않습니다")
    elif event_type in {"agent.started", "tool.called", "tool.completed"}:
        required = {
            "agent.started": ("agent",),
            "tool.called": ("call", "name", "label"),
            "tool.completed": ("call", "summary"),
        }[event_type]
        if any(not isinstance(event.get(name), str) for name in required):
            raise BridgeError("진행 이벤트가 올바르지 않습니다")
        if (
            event_type == "tool.completed"
            and (
                event.get("result", "success") not in SUCCESSFUL_TOOL_RESULTS
                or not _valid_terminal_metrics(event)
            )
        ):
            raise BridgeError("도구 완료 이벤트가 올바르지 않습니다")
    elif event_type == "tool.failed" and (
        not isinstance(event.get("call"), str)
        or event.get("result", "final_failure") not in FAILED_TOOL_RESULTS
        or not _valid_terminal_metrics(event)
    ):
        raise BridgeError("도구 실패 이벤트가 올바르지 않습니다")


def _valid_terminal_metrics(event: dict[str, Any]) -> bool:
    # These are per-tool aggregates across pagination and retries, not one dispatch.
    return (
        ("attempts" not in event or _bounded_integer(event["attempts"], 0, 10_000))
        and ("waitMs" not in event or _bounded_number(event["waitMs"], 0, 86_400_000))
    )


def _bounded_integer(value: Any, minimum: int, maximum: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and minimum <= value <= maximum


def _bounded_number(value: Any, minimum: float, maximum: float) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and minimum <= value <= maximum
    )


def _valid_source(source: Any) -> bool:
    return (
        isinstance(source, dict)
        and isinstance(source.get("n"), int)
        and not isinstance(source.get("n"), bool)
        and source["n"] > 0
        and all(isinstance(source.get(name), str) for name in ("id", "tool", "label", "source"))
    )
