# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from tradingagents_web.bridge import BridgeError


class FixtureEngine:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.seq = 0
        self.cancelled = False
        self.deleted_sessions: list[str] = []
        self.purge_count = 0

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
            await on_event(
                self._event(
                    current_session,
                    turn,
                    {
                        "type": "plan.updated",
                        "steps": [
                            {"text": f"{prefix}: {question}", "status": "pending"},
                            {"text": "미국 시장 자료와 기업 공시 종합", "status": "pending"},
                        ],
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
            await on_event(
                self._event(
                    current_session,
                    turn,
                    {
                        "type": "agent.started",
                        "agent": "main",
                        "label": "Main Research Agent",
                        "tier": "deep",
                        "model": model["model"],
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
                        "args": {"symbol": "NVDA"},
                        "label": "NVDA daily price history",
                        "kind": "data",
                    },
                )
            )
            await on_event(
                self._event(
                    current_session,
                    turn,
                    {
                        "type": "tool.completed",
                        "call": "call-1",
                        "summary": "Market data ready",
                        "chars": 20,
                        "source": "fixture",
                        "evidence": "e1",
                    },
                )
            )
            await on_event(
                self._event(
                    current_session,
                    turn,
                    {
                        "type": "turn.completed",
                        "answer": (
                            "한국어 리서치 보고서 결과입니다. <img src=x onerror=alert(1)> [e1]"
                            if analysis_type == "report"
                            else "한국어 종합 분석 결과입니다. <img src=x onerror=alert(1)> [e1]"
                        ),
                        "sources": [
                            {
                                "n": 1,
                                "id": "e1",
                                "tool": "market_data",
                                "label": "NVDA <script>alert(1)</script>",
                                "subject": "NVDA",
                                "source": "javascript:alert(1)",
                                "asOf": "2026-01-02",
                            }
                        ],
                        "usage": {"inputTokens": 2, "outputTokens": 2},
                        "durationMs": 2,
                    },
                )
            )
        return current_session

    def _event(self, session: str, turn: str, event: dict[str, Any]) -> dict[str, Any]:
        envelope = {
            "v": 1,
            "seq": self.seq,
            "ts": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "session": session,
            "turn": turn,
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
