// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import type { Event, EventEnvelope } from "../vendor/tradingagents/src/contracts/events.js";
import { EVENT_SCHEMA_VERSION } from "../vendor/tradingagents/src/contracts/events.js";
import { message } from "../vendor/tradingagents/src/contracts/messages.js";
import {
  DETERMINISTIC_SOURCES,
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
  return events.map((event, seq) => ({
    v: EVENT_SCHEMA_VERSION,
    seq,
    ts: TS,
    session: SESSION,
    turn,
    event,
  }));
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
    return envelopes("t3", [
      { type: "turn.started", question: message("app.runPlan"), mode: "auto" },
      {
        type: "plan.updated",
        steps: [
          { text: "시장과 기업 자료 수집", status: "active" },
          { text: "투자 논점 종합", status: "pending" },
        ],
      },
      {
        type: "agent.started",
        agent: "main",
        label: outputIntent === "report" ? "리서치 보고서" : "종합 분석",
        tier: "deep",
        model: verifiedModel,
      },
      {
        type: "tool.called",
        call: "call-1",
        name: "price_history",
        args: { symbol: "NVDA" },
        label: market.label,
        kind: "data",
      },
      {
        type: "tool.completed",
        call: "call-1",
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
      {
        type: "plan.updated",
        steps: [
          { text: "시장과 기업 자료 수집", status: "done" },
          { text: "투자 논점 종합", status: "done" },
        ],
      },
      { type: "agent.completed", report: "검증용 종합 분석 완료" },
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
      steps: revised
        ? [
            { text: "핵심 위험 요인 검토", status: "pending" },
            { text: "시장과 기업 자료 수집", status: "pending" },
            { text: "투자 논점 종합", status: "pending" },
            {
              text: outputIntent === "report" ? "리서치 보고서 구성" : "종합 분석 구성",
              status: "pending",
            },
          ]
        : [
            { text: `질문 범위: ${question}`, status: "pending" },
            { text: "미국 시장 자료와 기업 공시 종합", status: "pending" },
            {
              text: outputIntent === "report" ? "리서치 보고서 구성" : "종합 분석 구성",
              status: "pending",
            },
          ],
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
  const report = deterministicReportFixture("comprehensive");
  const envelope = (turn: string, event: WebEvent, run?: string): WebEventEnvelope => ({
    v: EVENT_SCHEMA_VERSION,
    seq: seq++,
    ts: TS,
    session: SESSION,
    turn,
    ...(run ? { run } : {}),
    event,
  });
  return [
    envelope("t1", { type: "session.started", model: "deterministic-self-test", version: "1.0.2-web" }),
    envelope("t1", { type: "turn.started", question: "NVDA를 종합 분석해 줘", mode: "plan" }),
    envelope("t1", {
      type: "plan.updated",
      steps: [
        { text: "시장과 기업 자료 수집", status: "pending" },
        { text: "투자 논점 종합", status: "pending" },
      ],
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
      steps: [
        { text: "핵심 위험 요인 검토", status: "pending" },
        { text: "시장과 기업 자료 수집", status: "pending" },
        { text: "투자 논점 종합", status: "pending" },
      ],
    }),
    envelope("t2", {
      type: "turn.completed",
      answer: "위험 요인을 우선하도록 계획을 수정했습니다.",
      usage: ZERO_USAGE,
      durationMs: 1,
    }),
    envelope("t3", { type: "turn.started", question: message("app.runPlan"), mode: "auto" }),
    envelope("t3", {
      type: "agent.started",
      agent: "main",
      label: "종합 분석",
      tier: "deep",
      model: "deterministic-self-test",
    }, "t3.main"),
    envelope("t3", {
      type: "tool.called",
      call: "call-1",
      name: "price_history",
      args: { symbol: "NVDA" },
      label: "NVDA 가격 이력",
      kind: "data",
    }, "t3.main"),
    envelope("t3", {
      type: "tool.completed",
      call: "call-1",
      summary: "검증용 시장 자료",
      chars: 10,
      source: "self-test-market",
      evidence: "e1",
      asOf: "2026-01-02",
    }, "t3.main"),
    envelope("t3", {
      type: "tool.called",
      call: "call-2",
      name: "filings",
      args: { symbol: "NVDA" },
      label: "NVIDIA 공시",
      kind: "data",
    }, "t3.main"),
    envelope("t3", {
      type: "tool.completed",
      call: "call-2",
      summary: "검증용 공시 자료",
      chars: 10,
      source: "self-test-filing",
      evidence: "e2",
      asOf: "2026-01-02",
    }, "t3.main"),
    envelope("t3", {
      type: "turn.completed",
      answer: reportPlainText(report),
      report,
      sources: [...DETERMINISTIC_SOURCES],
      usage: ZERO_USAGE,
      durationMs: 2,
    }),
    envelope("t4", { type: "turn.started", question: "핵심 위험만 다시 설명해 줘", mode: "auto" }),
    envelope("t4", {
      type: "turn.completed",
      answer: "후속 질문에 대한 검증용 답변입니다.",
      usage: ZERO_USAGE,
      durationMs: 1,
    }),
  ];
}
