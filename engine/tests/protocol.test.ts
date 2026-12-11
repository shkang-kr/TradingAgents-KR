// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from "bun:test";
import { mainPrompt } from "../vendor/tradingagents/src/agents/prompts.js";
import { parseEnvelope } from "../vendor/tradingagents/src/contracts/events.js";
import { selfTestEvents, selfTestTurnEvents } from "../src/protocol.js";

describe("deterministic bridge self-test", () => {
  test("emits valid schema-v1 planning and result events", () => {
    const events = selfTestEvents();
    expect(events.length).toBeGreaterThan(8);
    for (const event of events) expect(parseEnvelope(event).ok).toBe(true);
    expect(events.filter((item) => item.event.type === "plan.updated")).toHaveLength(2);
    expect(events.some((item) => item.event.type === "tool.called")).toBe(true);
    const completed = events.filter((item) => item.event.type === "turn.completed");
    expect(completed).toHaveLength(4);
    expect(completed.some((item) => "sources" in item.event)).toBe(true);
  });

  test("carries output intent and Korean language guidance into the engine", () => {
    const report = selfTestTurnEvents("NVDA", "plan", "report");
    const approvedReport = selfTestTurnEvents("계획 실행", "approve", "report");
    expect(JSON.stringify(report)).toContain("리서치 보고서 구성");
    expect(JSON.stringify(approvedReport)).toContain("검증용 리서치 보고서 결과");
    const reportPrompt = mainPrompt({app: "tradingagents", missing: [], keyAdds: false, outputIntent: "report"});
    const comprehensivePrompt = mainPrompt({
      app: "tradingagents",
      missing: [],
      keyAdds: false,
      outputIntent: "comprehensive",
    });
    expect(reportPrompt).toContain("in Korean");
    expect(reportPrompt).toContain("structured research report");
    expect(comprehensivePrompt).toContain("comprehensive analysis");
  });

  test("emits one deterministic turn for each web phase", () => {
    const plan = selfTestTurnEvents("핵심 위험만 다시 설명해 줘", "plan");
    expect(plan.some((item) => item.event.type === "plan.updated")).toBe(true);
    expect(JSON.stringify(plan)).toContain("핵심 위험만 다시 설명해 줘");
    const approved = selfTestTurnEvents("계획 실행", "approve");
    expect(approved.some((item) => item.event.type === "tool.called")).toBe(true);
    expect(approved.some((item) => item.event.type === "turn.completed" && "sources" in item.event)).toBe(true);
  });
});
