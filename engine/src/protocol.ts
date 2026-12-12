// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import type { Event, EventEnvelope } from "../vendor/tradingagents/src/contracts/events.js";
import { EVENT_SCHEMA_VERSION } from "../vendor/tradingagents/src/contracts/events.js";
import { message } from "../vendor/tradingagents/src/contracts/messages.js";
import {
  DETERMINISTIC_PLAN_STEPS,
  deterministicExecutionEvents,
  deterministicReportFixture,
  deterministicSources,
  reportPlainText,
  type StructuredReport,
} from "./report-contract.js";

const TS = "2026-01-02T15:04:05.000Z";
const SESSION = "019b7e8a-1234-7abc-8def-123456789abc";
const ZERO_USAGE = { inputTokens: 0, outputTokens: 0 };

type WebEvent = Event | (Extract<Event, { type: "turn.completed" }> & { report?: StructuredReport });
type WebEventEnvelope = Omit<EventEnvelope, "event"> & { event: WebEvent };

function envelopes(turn: string, events: WebEvent[]): WebEventEnvelope[] {
  const openAgentRuns: string[] = [];
  return events.map((event, seq) => {
    let run: string | undefined;
    if (event.type === "agent.started") {
      run = `${turn}.${event.agent}.${seq}`;
      openAgentRuns.push(run);
    } else if (["agent.completed", "agent.failed", "agent.capped"].includes(event.type)) {
      run = openAgentRuns.pop();
    }
    return {
      v: EVENT_SCHEMA_VERSION,
      seq,
      ts: TS,
      session: SESSION,
      turn,
      ...(run ? { run } : {}),
      event,
    };
  });
}

export function selfTestTurnEvents(
  question: string,
  phase: string,
  outputIntent: "report" | "comprehensive" = "comprehensive",
  verifiedModel = "deterministic-self-test",
): WebEventEnvelope[] {
  if (phase === "approve") {
    const fixtureTurn = question.includes("후속") ? "followup" : "initial";
    const sources = deterministicSources(fixtureTurn);
    const market = sources[0];
    const filing = sources[1];
    if (!market || !filing) throw new Error("deterministic sources are incomplete");
    const report = deterministicReportFixture(outputIntent, verifiedModel, fixtureTurn);
    const execution = deterministicExecutionEvents() as WebEvent[];
    return envelopes("t3", [
      { type: "turn.started", question: message("app.runPlan"), mode: "auto" },
      {
        type: "agent.started",
        agent: "main",
        label: outputIntent === "report" ? "리서치 보고서" : "종합 분석",
        tier: "deep",
        model: verifiedModel,
      },
      execution[0] as WebEvent,
      execution[1] as WebEvent,
      execution[2] as WebEvent,
      {
        type: "tool.called",
        call: "call-1",
        name: "price_history",
        args: { symbol: "NVDA" },
        label: market.label,
        kind: "data",
      },
      {
        type: "tool.coordination",
        call: "call-1",
        state: "queued",
        attempt: 0,
      },
      {
        type: "tool.coordination",
        call: "call-1",
        state: "retry_wait",
        attempt: 1,
        waitMs: 250,
        code: "rate_limited",
      },
      {
        type: "tool.completed",
        call: "call-1",
        result: "success",
        attempts: 2,
        waitMs: 250,
        summary: "검증용 시장 자료",
        chars: 10,
        source: market.source,
        evidence: market.id,
        asOf: market.asOf,
      },
      {
        type: "tool.called",
        call: "call-2",
        name: "filings",
        args: { symbol: "NVDA" },
        label: filing.label,
        kind: "data",
      },
      {
        type: "tool.completed",
        call: "call-2",
        summary: "검증용 공시 자료",
        chars: 10,
        source: filing.source,
        evidence: filing.id,
        asOf: filing.asOf,
      },
      ...(execution.slice(3) as WebEvent[]),
      { type: "agent.completed", report: "검증용 보고서 구성을 완료했습니다." },
      {
        type: "turn.completed",
        answer: reportPlainText(report),
        report,
        sources: [...sources],
        usage: ZERO_USAGE,
        durationMs: 2,
      },
    ]);
  }
  const revised = phase === "revise";
  return envelopes(revised ? "t2" : "t1", [
    { type: "turn.started", question, mode: "plan" },
    {
      type: "plan.updated",
      steps: DETERMINISTIC_PLAN_STEPS.map((text) => ({ text, status: "pending" })),
    },
    {
      type: "turn.completed",
      answer: revised ? "위험 요인을 우선하도록 계획을 수정했습니다." : "초기 분석 계획입니다.",
      usage: ZERO_USAGE,
      durationMs: 1,
    },
  ]);
}

export function selfTestEvents(): WebEventEnvelope[] {
  let seq = 0;
  const envelope = (turn: string, event: WebEvent, run?: string): WebEventEnvelope => ({
    v: EVENT_SCHEMA_VERSION,
    seq: seq++,
    ts: TS,
    session: SESSION,
    turn,
    ...(run ? { run } : {}),
    event,
  });
  const approval = selfTestTurnEvents(
    "NVDA를 종합 분석해 줘",
    "approve",
    "comprehensive",
  ).map((item) => item.event);
  return [
    envelope("t1", { type: "session.started", model: "deterministic-self-test", version: "1.0.2-web" }),
    envelope("t1", { type: "turn.started", question: "NVDA를 종합 분석해 줘", mode: "plan" }),
    envelope("t1", {
      type: "plan.updated",
      steps: DETERMINISTIC_PLAN_STEPS.map((text) => ({ text, status: "pending" })),
    }),
    envelope("t1", {
      type: "turn.completed",
      answer: "초기 분석 계획입니다.",
      usage: ZERO_USAGE,
      durationMs: 1,
    }),
    envelope("t2", { type: "turn.started", question: "위험 요인을 먼저 검토해 줘", mode: "plan" }),
    envelope("t2", {
      type: "plan.updated",
      steps: DETERMINISTIC_PLAN_STEPS.map((text) => ({ text, status: "pending" })),
    }),
    envelope("t2", {
      type: "turn.completed",
      answer: "위험 요인을 우선하도록 계획을 수정했습니다.",
      usage: ZERO_USAGE,
      durationMs: 1,
    }),
    ...approval.map((event) => envelope("t3", event, "t3.main")),
    envelope("t4", { type: "turn.started", question: "핵심 위험만 다시 설명해 줘", mode: "auto" }),
    envelope("t4", {
      type: "turn.completed",
      answer: "후속 질문에 대한 검증용 답변입니다.",
      usage: ZERO_USAGE,
      durationMs: 1,
    }),
  ];
}
