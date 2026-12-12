// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from "bun:test";
import { mainPrompt } from "../vendor/tradingagents/src/agents/prompts.js";
import { parseEnvelope } from "../vendor/tradingagents/src/contracts/events.js";
import { selfTestEvents, selfTestTurnEvents } from "../src/protocol.js";

describe("deterministic bridge self-test", () => {
  test("emits valid planning and mixed schema-v2 result events", () => {
    const events = selfTestEvents();
    expect(events.length).toBeGreaterThan(12);
    for (const event of events) expect(parseEnvelope(event).ok).toBe(true);
    expect(events.some((item) => item.event.type === "tool.failed")).toBe(true);
    expect(events.some((item) => item.event.type === "tool.coordination")).toBe(true);
    const retried = events.find(
      (item) => item.event.type === "tool.completed" && item.event.call === "call-1",
    );
    expect(retried?.event).toHaveProperty("result", "success");
    expect(retried?.event).toHaveProperty("attempts", 2);
    expect(retried?.event).toHaveProperty("waitMs", 250);
    expect(events.some((item) => item.event.type === "agent.capped")).toBe(true);
    const approved = events.find((item) => item.event.type === "turn.completed" && "report" in item.event);
    expect(approved?.event).toHaveProperty("report.schema_version", 2);
    expect(approved?.event).toHaveProperty("report.plan_execution.failed_steps.length", 1);
    expect(approved?.event).toHaveProperty("report.plan_execution.capped_steps.length", 1);
    expect(approved?.event).toHaveProperty("report.plan_execution.skipped_steps.length", 1);
    expect(approved?.event).toHaveProperty(
      "report.plan_execution.skipped_steps.0.reason",
      "완료 여부를 확인할 수 없어 건너뛰었습니다.",
    );
    const finalPlan = events.filter((item) => item.event.type === "plan.updated").at(-1);
    expect(finalPlan?.event).toHaveProperty("steps.2.status", "pending");
  });

  test("carries raw schema-v2 output intent and Korean guidance into the engine", () => {
    const planned = selfTestTurnEvents("NVDA", "plan", "report");
    const revised = selfTestTurnEvents("위험 요인을 먼저 검토", "revise", "report");
    const approved = selfTestTurnEvents("계획 실행", "approve", "report", "openai.gpt-5");
    expect(JSON.stringify(planned)).toContain("보고서 구성");
    const plannedSteps = planned.find((item) => item.event.type === "plan.updated");
    const revisedSteps = revised.find((item) => item.event.type === "plan.updated");
    expect(plannedSteps?.event).toHaveProperty("steps.0.text", "시장 자료 수집");
    expect(plannedSteps?.event).toHaveProperty("steps.3.text", "보고서 구성");
    expect(revisedSteps?.event).toEqual(plannedSteps?.event);
    const completed = approved.find((item) => item.event.type === "turn.completed");
    expect(completed?.event).toHaveProperty("report.format", "A");
    expect(completed?.event).toHaveProperty("report.metadata.verified_model", "openai.gpt-5");
    expect(completed?.event).toHaveProperty("sources.length", 2);
    expect(JSON.stringify(completed)).toContain("accepted");
    expect(JSON.stringify(completed)).toContain("rejected");
    expect(JSON.stringify(completed)).toContain("unverified");

    const reportPrompt = mainPrompt({app: "tradingagents", missing: [], keyAdds: false, outputIntent: "report"});
    const comprehensivePrompt = mainPrompt({
      app: "tradingagents",
      missing: [],
      keyAdds: false,
      outputIntent: "comprehensive",
    });
    expect(reportPrompt).toContain("in Korean");
    expect(reportPrompt).toContain('"schema_version":2');
    expect(reportPrompt).toContain('"format":"A"');
    expect(reportPrompt).toContain('"one_line_summary"');
    expect(reportPrompt).toContain('"plan_step":string');
    expect(reportPrompt).toContain("Do not add a disposition");
    expect(reportPrompt).toContain("In plan mode");
    expect(comprehensivePrompt).toContain('"format":"C"');
    expect(comprehensivePrompt).toContain('"monitoring_indicators"');
  });

  test("emits isolated mixed fixtures for initial and follow-up turns", () => {
    const initial = selfTestTurnEvents("계획 실행", "approve");
    const followup = selfTestTurnEvents("형식 C 후속 질문", "approve");
    expect(initial.some((item) => item.event.type === "tool.failed")).toBe(true);
    expect(initial.some((item) => item.event.type === "agent.capped")).toBe(true);
    expect(JSON.stringify(initial)).toContain("초기 검증용 요약");
    expect(JSON.stringify(initial)).toContain('"id":"e1"');
    expect(JSON.stringify(followup)).toContain("후속 검증용 요약");
    expect(JSON.stringify(followup)).toContain('"id":"e3"');
    expect(JSON.stringify(followup)).not.toContain("self-test-market");
  });
});
