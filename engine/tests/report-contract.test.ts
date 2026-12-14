// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { citedIds, numberCitations } from "../vendor/tradingagents/src/contracts/citations.js";
import { decodedCitationFields } from "../vendor/tradingagents/src/engine/engine.js";
import { citationsOf, type EvidenceRecord } from "../vendor/tradingagents/src/tools/evidence-store.js";
import {
  ADJUDICATION_ACTOR,
  ADJUDICATION_STAGE,
  DETERMINISTIC_SOURCE,
  REPORT_SECTION_ORDER,
  UNCONFIRMED_PLAN_STEP_REASON,
  derivePlanExecution,
  deterministicExecutionEvents,
  deterministicReportFixture,
  modelReportSchema,
  normalizeModelReport,
  reportPlainText,
} from "../src/report-contract.js";

const injected = { reportDate: "2026-01-02", verifiedModel: "verified-model" };
const fixture = JSON.parse(readFileSync(
  new URL("../../tests/fixtures/research-adjudication-mixed.json", import.meta.url),
  "utf8",
));
const parallelPlanFixture = JSON.parse(readFileSync(
  new URL("../../tests/fixtures/parallel-plan-activity.json", import.meta.url),
  "utf8",
));
const normalizationFixture = JSON.parse(readFileSync(
  new URL("../../tests/fixtures/report-normalization-v1.0.2.json", import.meta.url),
  "utf8",
));
const terminalOrderFixture = JSON.parse(readFileSync(
  new URL("../../tests/fixtures/terminal-order-activity.json", import.meta.url),
  "utf8",
));

function findings(report: ReturnType<typeof normalizeModelReport>) {
  return [report.one_line_summary, ...Object.values(report.sections).flat()];
}

function counts(report: ReturnType<typeof normalizeModelReport>) {
  return findings(report).reduce<Record<string, number>>((result, item) => {
    result[item.disposition] = (result[item.disposition] ?? 0) + 1;
    return result;
  }, {});
}

describe("schema-v2 adjudication contract", () => {
  test("normalizes canonical mixed A and C reports without losing raw claims", () => {
    for (const [format, analysisType] of [["A", "report"], ["C", "comprehensive"]] as const) {
      const raw = fixture.raw_reports[format];
      const report = normalizeModelReport(
        JSON.stringify(raw),
        analysisType,
        fixture.sources,
        injected,
        fixture.execution_events,
      );
      expect(report.schema_version).toBe(2);
      expect(report.format).toBe(format);
      expect(report.one_line_summary).toMatchObject({
        disposition: "accepted",
        actor: ADJUDICATION_ACTOR,
        stage: ADJUDICATION_STAGE,
      });
      expect(report.one_line_summary.text).toMatch(/[가-힣].*\[[0-9, ]+\]/u);
      expect(report.one_line_summary.text).not.toMatch(/[\r\n]/u);
      expect(Object.keys(report.sections)).toEqual([...REPORT_SECTION_ORDER[format]]);
      expect(counts(report)).toEqual(fixture.expected[`disposition_counts_${format}`]);
      const rawClaims = [
        raw.one_line_summary.text,
        ...Object.values(raw.sections).flat().map((item: any) =>
          "text" in item ? item.text : `${item.label}: ${item.value}`
        ),
      ];
      expect(findings(report).map((item) => item.original_text)).toEqual(rawClaims);
      for (const item of findings(report)) {
        expect(item.actor).toBe(ADJUDICATION_ACTOR);
        expect(item.stage).toBe(ADJUDICATION_STAGE);
        expect(item.reason).toMatch(/[가-힣]/);
        expect(item.plan_step).toBeTruthy();
      }
      const accepted = findings(report).filter((item) => item.disposition === "accepted");
      expect(accepted.every((item) => item.source_ids.length > 0)).toBe(true);
      expect(accepted.every((item) => item.plan_step_id !== null)).toBe(true);
    }
  });

  test("adjudicates one-line summary grammar without rejecting the report", () => {
    const raw = structuredClone(fixture.raw_reports.A);
    raw.one_line_summary.text = "근거 없는 한 줄 요약입니다.";
    const report = normalizeModelReport(
      JSON.stringify(raw), "report", fixture.sources, injected, fixture.execution_events,
    );
    expect(report.one_line_summary).toMatchObject({
      disposition: "unverified",
      original_text: "근거 없는 한 줄 요약입니다.",
      reason: "주장을 확인할 근거가 제공되지 않았습니다.",
    });
    for (const invalid of [
      "첫 문장입니다. 둘째 문장입니다. [e1]",
      "첫 문장입니다.\n둘째 줄입니다. [e1]",
      `${"가".repeat(241)} [e1]`,
      "English summary [e1]",
    ]) {
      raw.one_line_summary.text = invalid;
      expect(modelReportSchema.safeParse(raw).success).toBe(true);
      const normalized = normalizeModelReport(
        JSON.stringify(raw), "report", fixture.sources, injected, fixture.execution_events,
      );
      expect(normalized.one_line_summary).toMatchObject({
        disposition: "rejected",
        original_text: invalid,
        reason: "한 줄 요약이 한 문장 한국어 형식을 충족하지 않아 평가에서 제외했습니다.",
      });
      expect(normalized.one_line_summary.text).toBe(invalid.trim());
    }
  });

  test("normalizes the 145-character live-shaped format-C summary and retains all sections", () => {
    expect(normalizationFixture.summary_text).toHaveLength(145);
    const report = normalizeModelReport(
      JSON.stringify(normalizationFixture.raw_report),
      normalizationFixture.analysis_type,
      normalizationFixture.sources,
      injected,
      normalizationFixture.execution_events,
    );
    expect(report.format).toBe("C");
    expect(report.one_line_summary).toMatchObject({
      disposition: "rejected",
      text: normalizationFixture.summary_text,
      original_text: normalizationFixture.summary_text,
      reason: "한 줄 요약이 한 문장 한국어 형식을 충족하지 않아 평가에서 제외했습니다.",
    });
    expect(Object.keys(report.sections)).toEqual([...REPORT_SECTION_ORDER.C]);
    expect(Object.values(report.sections).flat()).toHaveLength(8);
    expect(Object.values(report.sections).flat().every((item) => item.disposition === "accepted")).toBe(true);
  });

  test("derives mixed plan outcomes only from execution events", () => {
    const execution = derivePlanExecution(fixture.execution_events);
    for (const [name, expected] of Object.entries(fixture.expected.plan_counts)) {
      expect(execution[name as keyof typeof execution]).toHaveLength(expected as number);
    }
    expect(execution.failed_steps[0]).toMatchObject({
      actor: "조사 도구",
      stage: "리서치 실행",
      reason: "조사 도구가 결과를 반환하지 못했습니다.",
    });
    expect(execution.capped_steps[0]?.reason).toContain("실행 한도");
    expect(execution.skipped_steps[0]).toMatchObject({
      plan_step: "가치 평가",
      reason: "계획 실행 중 이 단계를 건너뛰었습니다.",
    });
  });

  test("keeps delayed terminal outcomes on their originating plan step", () => {
    const events = [
      { type: "plan.updated", steps: [
        { text: "첫 단계", status: "active" },
        { text: "둘째 단계", status: "pending" },
        { text: "셋째 단계", status: "pending" },
      ] },
      { type: "tool.called", call: "delayed-tool", name: "news", label: "지연 도구" },
      { type: "plan.updated", steps: [
        { text: "첫 단계", status: "done" },
        { text: "둘째 단계", status: "active" },
        { text: "셋째 단계", status: "pending" },
      ] },
      { type: "tool.failed", call: "delayed-tool" },
      {
        type: "agent.started", agent: "risk", label: "Risk Analysis",
        tier: "deep", model: "fixture", event_run: "run-risk",
      },
      { type: "plan.updated", steps: [
        { text: "첫 단계", status: "done" },
        { text: "둘째 단계", status: "done" },
        { text: "셋째 단계", status: "active" },
      ] },
      { type: "agent.capped", cap: "steps", event_run: "run-risk" },
      { type: "tool.failed", call: "missing-start" },
      { type: "agent.capped", cap: "steps", event_run: "missing-start" },
    ];
    const execution = derivePlanExecution(events);
    expect(execution.failed_steps).toHaveLength(1);
    expect(execution.failed_steps[0]).toMatchObject({
      plan_step_id: "plan-step-1", plan_step: "첫 단계", detail: "지연 도구",
    });
    expect(execution.capped_steps).toHaveLength(1);
    expect(execution.capped_steps[0]).toMatchObject({
      plan_step_id: "plan-step-2", plan_step: "둘째 단계", detail: "Risk Analysis",
    });
    expect(execution.skipped_steps).toEqual([
      expect.objectContaining({
        plan_step_id: "plan-step-3", plan_step: "셋째 단계", reason: UNCONFIRMED_PLAN_STEP_REASON,
      }),
    ]);
  });

  test("matches Python semantics for parallel activity origins with repeated step text", () => {
    const execution = derivePlanExecution(parallelPlanFixture.events);
    expect(execution).toEqual(parallelPlanFixture.expected_plan_execution);
    expect(execution.failed_steps.map((item) => item.plan_step_id)).toEqual([
      "plan-step-1", "plan-step-2", "plan-step-3",
    ]);
    expect(execution.capped_steps.map((item) => item.plan_step_id)).toEqual([
      "plan-step-1", "plan-step-2", "plan-step-3",
    ]);
  });

  test("uses activity start order when terminal events arrive in reverse", () => {
    const execution = derivePlanExecution(terminalOrderFixture.events);
    expect(execution).toEqual(terminalOrderFixture.expected_plan_execution);
    expect(execution.failed_steps[0]?.detail).toBe("먼저 시작한 도구");
    expect(execution.capped_steps[0]?.detail).toBe("먼저 시작한 에이전트");
  });

  test("does not allow the model to author a disposition or execution verdict", () => {
    const raw = structuredClone(fixture.raw_reports.A);
    raw.sections.investment_thesis[0].disposition = "accepted";
    expect(modelReportSchema.safeParse(raw).success).toBe(false);
    delete raw.sections.investment_thesis[0].disposition;
    raw.plan_execution = derivePlanExecution(fixture.execution_events);
    expect(modelReportSchema.safeParse(raw).success).toBe(false);
  });

  test("accepts only resolved evidence and deterministically separates rejected and unverified", () => {
    const report = normalizeModelReport(
      JSON.stringify(fixture.raw_reports.A),
      "report",
      fixture.sources,
      injected,
      fixture.execution_events,
    );
    if (report.format !== "A") throw new Error("expected format A");
    const rejected = report.sections.upside_factors[0];
    expect(rejected).toMatchObject({
      disposition: "rejected",
      original_text: fixture.expected.rejected_original,
      source_ids: [],
      plan_step: "공시와 재무 검토",
    });
    expect(rejected?.reason).toContain("수치 주장");
    const unverified = report.sections.key_risks[0];
    expect(unverified).toMatchObject({
      disposition: "unverified",
      original_text: fixture.expected.unverified_original,
      source_ids: [],
      plan_step: "가치 평가",
      unavailable: true,
    });
    expect(unverified?.reason).toContain("근거가 제공되지 않았습니다");
  });

  test("rejects unresolved citations while preserving their exact original text and ids", () => {
    const raw = structuredClone(fixture.raw_reports.A);
    const original = "  확인되지 않은 주장 [e99]  ";
    raw.sections.investment_thesis = [{ text: original, plan_step: "보고서 구성" }];
    const report = normalizeModelReport(
      JSON.stringify(raw), "report", fixture.sources, injected, fixture.execution_events,
    );
    if (report.format !== "A") throw new Error("expected format A");
    expect(report.sections.investment_thesis[0]).toMatchObject({
      disposition: "rejected",
      original_text: original,
      source_ids: ["e99"],
      plan_step_id: "plan-step-4",
    });
  });

  test("marks an unknown originating plan step unverified", () => {
    const raw = structuredClone(fixture.raw_reports.A);
    raw.sections.investment_thesis[0].plan_step = "모델이 만든 숨은 단계";
    const report = normalizeModelReport(
      JSON.stringify(raw), "report", fixture.sources, injected, fixture.execution_events,
    );
    if (report.format !== "A") throw new Error("expected format A");
    expect(report.sections.investment_thesis[0]).toMatchObject({
      disposition: "unverified",
      plan_step_id: null,
      reason: "연결된 계획 단계를 확인할 수 없습니다.",
    });
  });

  test("builds deterministic initial and follow-up fixtures with isolated evidence", () => {
    const initial = deterministicReportFixture("report");
    const followup = deterministicReportFixture("comprehensive", "verified", "followup");
    expect(initial.schema_version).toBe(2);
    expect(counts(initial)).toEqual({ accepted: 3, rejected: 1, unverified: 1 });
    expect(counts(followup)).toEqual({ accepted: 8, rejected: 1, unverified: 2 });
    expect(JSON.stringify(initial)).toContain('"e1"');
    expect(JSON.stringify(followup)).toContain('"e3"');
    expect(JSON.stringify(followup)).not.toContain("self-test-market");
    expect(reportPlainText(initial)).toContain("[1]");
  });

  test("rejects format B, schema-v1, unknown fields, and mismatched analysis types", () => {
    const formatB = {
      schema_version: 2,
      format: "B",
      metadata: { company: null, ticker: null },
      sections: {},
    };
    expect(modelReportSchema.safeParse(formatB).success).toBe(false);
    const schemaV1 = structuredClone(fixture.raw_reports.A);
    schemaV1.schema_version = 1;
    expect(modelReportSchema.safeParse(schemaV1).success).toBe(false);
    expect(() => normalizeModelReport(
      JSON.stringify(fixture.raw_reports.C),
      "report",
      fixture.sources,
      injected,
      fixture.execution_events,
    )).toThrow();
  });

  test("keeps citation range normalization bounded and ordered", () => {
    const sources = [{ id: "e1", n: 1 }, { id: "e2", n: 2 }, { id: "e3", n: 3 }];
    expect(numberCitations("같음 [e2-e2]", sources)).toBe("같음 [2]");
    expect(numberCitations("오름 [e1-e3]", sources)).toBe("오름 [1, 2, 3]");
    expect(citedIds("큰 범위 [e1-e999999]", ["e500000"])).toEqual([
      "e1", "e500000", "e999999",
    ]);
  });

  test("collects source ids from decoded raw schema-v2 fields", () => {
    const records = new Map<string, EvidenceRecord>([
      ["e1", {
        id: "e1", turn: "t1", run: "main", step: 1, call: "c1", tool: "price_history",
        args: {}, label: "시장", preview: "", inputs: [], provenance: { source: "fixture-1" }, bytes: 1,
      } as EvidenceRecord],
      ["e2", {
        id: "e2", turn: "t1", run: "main", step: 2, call: "c2", tool: "filings",
        args: {}, label: "공시", preview: "", inputs: [], provenance: { source: "fixture-2" }, bytes: 1,
      } as EvidenceRecord],
    ]);
    const answer = JSON.stringify(fixture.raw_reports.A);
    const collected = citationsOf(
      decodedCitationFields(answer),
      (id) => records.get(id),
      [...records.keys()],
    );
    expect(collected.sources.map((source) => source.id)).toEqual(["e2", "e1"]);
    expect(() => normalizeModelReport(
      answer,
      "report",
      [DETERMINISTIC_SOURCE],
      injected,
      deterministicExecutionEvents(),
    )).not.toThrow();
  });
});
