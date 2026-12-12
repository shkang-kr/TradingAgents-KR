// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { citedIds, numberCitations } from "../vendor/tradingagents/src/contracts/citations.js";
import { decodedCitationFields } from "../vendor/tradingagents/src/engine/engine.js";
import { citationsOf, type EvidenceRecord } from "../vendor/tradingagents/src/tools/evidence-store.js";
import {
  DETERMINISTIC_SOURCE,
  DETERMINISTIC_SOURCES,
  REPORT_SECTION_ORDER,
  UNAVAILABLE_TEXT,
  citedSourceNumbers,
  deterministicReportFixture,
  modelReportSchema,
  normalizeModelReport,
  reportPlainText,
} from "../src/report-contract.js";

const injected = { reportDate: "2026-01-02", verifiedModel: "verified-model" };
const ANY_UNAVAILABLE = expect.stringMatching(/^확인되지 않음: /);
const capturedFixture = JSON.parse(readFileSync(
  new URL("../../tests/fixtures/live-format-c-empty-report.json", import.meta.url),
  "utf8",
));

describe("schema-v1 report contract", () => {
  test("preserves supported captured Format C blocks and explains unavailable content", () => {
    const report = normalizeModelReport(
      JSON.stringify(capturedFixture.raw_report),
      capturedFixture.analysis_type,
      capturedFixture.sources,
      injected,
    );
    expect(report.format).toBe("C");
    expect(report.sections).toEqual(capturedFixture.normalized_report.sections);
    expect(Object.keys(report.sections)).toEqual(capturedFixture.expected.section_order);
    if (report.format !== "C") throw new Error("expected Format C fixture");
    expect(report.sections.executive_summary[0]?.text).toBe(
      `확인되지 않음: ${capturedFixture.expected.first_summary_reason}`,
    );
    expect(report.sections.executive_summary[0]?.unavailable).toBe(true);
    expect(report.sections.executive_summary[1]?.text).toContain("AWS 매출은 전년 동기 대비 39% 증가");
    expect(report.sections.executive_summary[1]?.text).toContain("[1, 2, 3]");
    expect(report.sections.executive_summary[1]?.unavailable).toBe(false);
    for (const items of Object.values(report.sections)) {
      for (const item of items) {
        const fields = "label" in item && "value" in item
          ? [String(item.label), String(item.value)]
          : [item.text];
        for (const value of fields) {
          expect(value.trim()).not.toBe("");
          if (item.unavailable) expect(value).toStartWith(capturedFixture.expected.unavailable_prefix);
        }
      }
    }
    expect(capturedFixture.plan_transitions.map((transition: { steps: { status: string }[] }) =>
      transition.steps.map((step) => step.status)
    )).toEqual([
      ["pending", "pending", "pending", "pending", "pending", "pending"],
      ["active", "pending", "pending", "pending", "pending", "pending"],
      ["done", "done", "done", "done", "done", "done"],
    ]);
    expect(capturedFixture.terminal_counts["tool.failed"]).toBe(66);
    expect(capturedFixture.terminal_counts["agent.capped"]).toBe(1);
    expect(capturedFixture.completion_ordering.final_plan_update_seq).toBeLessThan(
      capturedFixture.completion_ordering.turn_completed_seq,
    );
  });

  test("builds deterministic A and C fixtures in fixed section order", () => {
    const report = deterministicReportFixture("report");
    const comprehensive = deterministicReportFixture("comprehensive");
    expect(report.format).toBe("A");
    expect(Object.keys(report.sections)).toEqual([...REPORT_SECTION_ORDER.A]);
    expect(report.metadata).toEqual({
      company: "NVIDIA [2]",
      ticker: "NVDA",
      report_date: "2026-01-02",
      verified_model: "deterministic-self-test",
    });
    expect(comprehensive.format).toBe("C");
    expect(Object.keys(comprehensive.sections)).toEqual([...REPORT_SECTION_ORDER.C]);
    expect(reportPlainText(report)).toContain("[1]");
    expect(reportPlainText(comprehensive)).not.toContain("[e1]");
  });

  test("rejects format B and unknown fields", () => {
    const formatB = {
      schema_version: 1,
      format: "B",
      metadata: { company: null, ticker: null },
      sections: {},
    };
    expect(modelReportSchema.safeParse(formatB).success).toBe(false);
    const withExtra = {
      schema_version: 1,
      format: "A",
      metadata: { company: null, ticker: null, recommendation: "매수" },
      sections: {
        key_metrics: [],
        investment_thesis: [],
        upside_factors: [],
        key_risks: [],
      },
    };
    expect(modelReportSchema.safeParse(withExtra).success).toBe(false);
  });

  test("fails closed for malformed or incomplete top-level output", () => {
    for (const answer of ["not json", JSON.stringify({ schema_version: 1, format: "A" })]) {
      expect(() => normalizeModelReport(answer, "report", [], injected)).toThrow();
    }
  });

  test("normalizes empty fields and citations without trusting HTML", () => {
    const raw = {
      schema_version: 1,
      format: "A",
      metadata: { company: "<img src=x onerror=alert(1)> [e1]", ticker: "NVDA" },
      sections: {
        key_metrics: [{ label: null, value: "100 [e1] [e99]" }],
        investment_thesis: [{ text: "<script>alert(1)</script> [e1]" }],
        upside_factors: [],
        key_risks: [{ text: "\u0085" }],
      },
    };
    const report = normalizeModelReport(
      JSON.stringify(raw),
      "report",
      [DETERMINISTIC_SOURCE],
      injected,
    );
    expect(report.metadata.company).toBe("<img src=x onerror=alert(1)> [1]");
    if (report.format !== "A") throw new Error("expected format A fixture");
    expect(report.sections.investment_thesis[0]?.text).toBe("<script>alert(1)</script> [1]");
    expect(report.sections.key_metrics[0]?.value).toStartWith("확인되지 않음:");
    expect(report.sections.key_metrics[0]?.unavailable).toBe(true);
    expect(report.sections.upside_factors).toEqual([{ text: ANY_UNAVAILABLE, unavailable: true }]);
    expect(report.sections.key_risks).toEqual([{ text: ANY_UNAVAILABLE, unavailable: true }]);
    expect(JSON.stringify(report)).not.toContain("e99");
  });

  test("normalizes metadata citations and unavailable text before final validation", () => {
    const raw = {
      schema_version: 1,
      format: "A",
      metadata: { company: "NVIDIA [e99] [1]", ticker: "[e1]" },
      sections: {
        key_metrics: [
          { label: "검증", value: "12% [e99] [1]" },
          { label: "인용만", value: "[e1]" },
        ],
        investment_thesis: [
          { text: "[e99]" }, { text: "서술 [2]" }, { text: "[e1]" }, { text: "[e1]." },
        ],
        upside_factors: [{ text: "상승 [e1] [2]" }],
        key_risks: [{ text: "위험 [e1]" }],
      },
    };
    const report = normalizeModelReport(JSON.stringify(raw), "report", [DETERMINISTIC_SOURCE], injected);
    expect(report.metadata.company).toBeNull();
    expect(report.metadata.ticker).toBeNull();
    if (report.format !== "A") throw new Error("expected format A fixture");
    expect(report.sections.key_metrics[0]).toEqual({
      label: "검증",
      value: ANY_UNAVAILABLE,
      unavailable: true,
    });
    expect(report.sections.key_metrics[1]).toEqual({
      label: "인용만", value: ANY_UNAVAILABLE, unavailable: true,
    });
    expect(report.sections.investment_thesis).toEqual([
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
    ]);
    expect(report.sections.upside_factors[0]).toEqual({
      text: ANY_UNAVAILABLE,
      unavailable: true,
    });

    raw.sections.upside_factors = [{ text: "검증되지 않은 번호 [99]" }];
    const fallback = normalizeModelReport(JSON.stringify(raw), "report", [DETERMINISTIC_SOURCE], injected);
    expect(fallback.metadata.company).toBeNull();
    expect(reportPlainText(fallback)).toContain(UNAVAILABLE_TEXT);
  });

  test("requires evidence for quantitative claims and rejects nested display numbers", () => {
    const raw = {
      schema_version: 1,
      format: "A",
      metadata: { company: "NVIDIA", ticker: "NVDA" },
      sections: {
        key_metrics: [
          { label: "영업이익률", value: "900%" },
          { label: "마진", value: "12.5% [e1]" },
          { label: "매출", value: "1,234억 원 [e1]" },
          { label: "목표", value: "매출 [800%]" },
          { label: "영업이익 800% 증가", value: "증가세" },
          { label: "FY2025 매출 [e1]", value: "안정적" },
          { label: "1개월 수익률", value: "−17.0% [e1]" },
          { label: "현금/부채", value: "6.9×" },
          { label: "P/E", value: "24.5" },
          { label: "주당순이익", value: "500원/주 [e1]" },
          { label: "분기 실적", value: "2025년 4분기 12.5% [e1]" },
        ],
        investment_thesis: [
          { text: "매출 10% 증가 [e1] 및 영업이익 900% 증가 [e99]" },
          { text: "매출 10% [e1]/영업이익 900%" },
          { text: "매출 10% [e1] 반면 영업이익 900%" },
          { text: "매출은 10% [e1] 증가했고 영업이익은 900% 늘었다." },
          { text: "영업이익은 900퍼센트 늘었다. 회사는 신임 이사를 임명했다 [e1]." },
          { text: "시스템은 256큐비트를 제공한다. 계약은 갱신됐다 [e1]." },
          { text: "현금 배수는 6.9x다. 계약은 갱신됐다 [e1]." },
          { text: "연결 매출은 3조 2,000억 원 [e1]이다." },
          { text: "매출은 12.5% 늘었다. [e1]" },
          { text: "매출은 12.5% [e1]이고 이익은 7.2%다." },
        ],
        upside_factors: [{ text: "주장 [2[1]] 검증 [e1]" }],
        key_risks: [{ text: "매출은 12.5% 늘었다. [e1] 영업이익은 7.2% 줄었다. [e2]" }],
      },
    };
    const report = normalizeModelReport(JSON.stringify(raw), "report", DETERMINISTIC_SOURCES, injected);
    if (report.format !== "A") throw new Error("expected format A fixture");
    expect(report.sections.key_metrics[0]).toEqual({
      label: "영업이익률", value: ANY_UNAVAILABLE, unavailable: true,
    });
    expect(report.sections.key_metrics[1]).toEqual({
      label: "마진", value: "12.5% [1]", unavailable: false,
    });
    expect(report.sections.key_metrics[2]).toEqual({
      label: "매출", value: "1,234억 원 [1]", unavailable: false,
    });
    expect(report.sections.key_metrics[3]).toEqual({
      label: "목표", value: ANY_UNAVAILABLE, unavailable: true,
    });
    expect(report.sections.key_metrics[4]).toEqual({
      label: ANY_UNAVAILABLE, value: "증가세", unavailable: true,
    });
    expect(report.sections.key_metrics[5]).toEqual({
      label: "FY2025 매출 [1]", value: "안정적", unavailable: false,
    });
    expect(report.sections.key_metrics[6]).toEqual({
      label: "1개월 수익률", value: "−17.0% [1]", unavailable: false,
    });
    expect(report.sections.key_metrics[7]).toEqual({
      label: "현금/부채", value: ANY_UNAVAILABLE, unavailable: true,
    });
    expect(report.sections.key_metrics[8]).toEqual({
      label: "P/E", value: ANY_UNAVAILABLE, unavailable: true,
    });
    expect(report.sections.key_metrics[9]).toEqual({
      label: "주당순이익", value: "500원/주 [1]", unavailable: false,
    });
    expect(report.sections.key_metrics[10]).toEqual({
      label: "분기 실적", value: "2025년 4분기 12.5% [1]", unavailable: false,
    });
    expect(report.sections.investment_thesis).toEqual([
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: "연결 매출은 3조 2,000억 원 [1]이다.", unavailable: false },
      { text: "매출은 12.5% 늘었다. [1]", unavailable: false },
      { text: ANY_UNAVAILABLE, unavailable: true },
    ]);
    expect(report.sections.upside_factors[0]).toEqual({ text: ANY_UNAVAILABLE, unavailable: true });
    expect(report.sections.key_risks[0]?.text).toBe(
      "매출은 12.5% 늘었다. [1] 영업이익은 7.2% 줄었다. [2]",
    );

    const comprehensive = {
      schema_version: 1,
      format: "C",
      metadata: { company: "NVIDIA", ticker: "NVDA" },
      sections: {
        executive_summary: [
          { text: "매출 10% 증가 [e1] 및 이익 900% 증가 [e99]" },
          { text: "매출 10% [e1]/이익 900%" },
          { text: "매출 10% [e1] 반면 이익 900%" },
          { text: "매출은 10% [e1] 증가했고 이익은 900% 늘었다." },
          { text: "이익은 900퍼센트 늘었다. 이사회는 개편됐다 [e1]." },
          { text: "컴퓨터는 256큐비트다. 이사회는 개편됐다 [e1]." },
          { text: "배수는 6.9X다. 이사회는 개편됐다 [e1]." },
          { text: "연결 매출은 3조 2,000억 원 [e1]이다." },
          { text: "매출은 12.5% 늘었다. [e1]" },
          { text: "회복 [e1]. 상장 폐지가 확정됐다 [99]." },
        ],
        company_business_model: [{ text: "사업 모델 [e1]" }],
        industry_competition: [{ text: "경쟁 [e1]" }],
        results_financial_condition: [{
          text: "매출은 12.5% 늘었다. [e1] 영업이익은 7.2% 줄었다. [e2]",
        }],
        valuation: [{ text: "가치 [e1]" }],
        price_technical_analysis: [{ text: "가격 [e1]" }],
        catalysts_and_risks: [{ text: "위험 [e1]" }],
        monitoring_indicators: [{ text: "지표 [e1]" }],
      },
    };
    const deepDive = normalizeModelReport(
      JSON.stringify(comprehensive), "comprehensive", DETERMINISTIC_SOURCES, injected,
    );
    if (deepDive.format !== "C") throw new Error("expected format C fixture");
    expect(deepDive.sections.executive_summary).toEqual([
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: ANY_UNAVAILABLE, unavailable: true },
      { text: "연결 매출은 3조 2,000억 원 [1]이다.", unavailable: false },
      { text: "매출은 12.5% 늘었다. [1]", unavailable: false },
      { text: ANY_UNAVAILABLE, unavailable: true },
    ]);
    expect(deepDive.sections.results_financial_condition[0]?.text).toBe(
      "매출은 12.5% 늘었다. [1] 영업이익은 7.2% 줄었다. [2]",
    );
  });

  test("bounds and orders singleton ascending and descending citation ranges", () => {
    const sources = [
      { id: "e1", n: 1 },
      { id: "e2", n: 2 },
      { id: "e3", n: 3 },
    ];
    expect(numberCitations("같음 [e2-e2]", sources)).toBe("같음 [2]");
    expect(numberCitations("오름 [e1-e3]", sources)).toBe("오름 [1, 2, 3]");
    expect(numberCitations("내림 [e3-e1]", sources)).toBe("내림 [3, 2, 1]");
    expect(citedIds("같음 [e2-e2]", ["e2"])).toEqual(["e2"]);
    expect(citedIds("큰 범위 [e1-e999999]", ["e500000"])).toEqual([
      "e1",
      "e500000",
      "e999999",
    ]);
    expect(citedIds("안전 범위 [e1-e900719925474099312345]", ["e2"])).toEqual([
      "e1",
      "e2",
      "e900719925474099312345",
    ]);
  });

  test("collects sources from decoded report fields before normalization", () => {
    const records = new Map<string, EvidenceRecord>([
      [
        "e1",
        {
          id: "e1", turn: "t1", run: "main", step: 1, call: "c1", tool: "price_history",
          args: {}, label: "시장", preview: "", inputs: [], provenance: { source: "fixture-1" }, bytes: 1,
        } as EvidenceRecord,
      ],
      [
        "e2",
        {
          id: "e2", turn: "t1", run: "main", step: 2, call: "c2", tool: "filings",
          args: {}, label: "공시", preview: "", inputs: [], provenance: { source: "fixture-2" }, bytes: 1,
        } as EvidenceRecord,
      ],
    ]);
    const raw = {
      schema_version: 1,
      format: "A",
      metadata: { company: "NVIDIA", ticker: "NVDA" },
      sections: {
        key_metrics: [{ label: "검증", value: "100 [e1]" }],
        investment_thesis: [{ text: "검증 [e1,\ne2]" }],
        upside_factors: [{ text: "상승 [e2]" }],
        key_risks: [{ text: "위험 [e1]" }],
      },
    };
    for (const answer of [JSON.stringify(raw), JSON.stringify(raw, null, 2)]) {
      const collected = citationsOf(
        decodedCitationFields(answer),
        (id) => records.get(id),
        [...records.keys()],
      );
      expect(collected.sources.map((source) => source.id)).toEqual(["e1", "e2"]);
      const report = normalizeModelReport(answer, "report", collected.sources, injected);
      if (report.format !== "A") throw new Error("expected format A fixture");
      expect(report.sections.investment_thesis[0]?.text).toBe("검증 [1, 2]");
    }
    const fragments = JSON.stringify({
      ...raw,
      sections: {
        key_metrics: [{ label: "분할 [e1,", value: "e2]" }],
        investment_thesis: [{ text: "인용 없음" }],
        upside_factors: [{ text: "인용 없음" }],
        key_risks: [{ text: "인용 없음" }],
      },
    });
    const split = citationsOf(
      decodedCitationFields(fragments),
      (id) => records.get(id),
      [...records.keys()],
    );
    expect(split.sources).toEqual([]);
  });

  test("falls back for citation grammar Python also rejects", () => {
    const raw = {
      schema_version: 1,
      format: "A",
      metadata: { company: "NVIDIA", ticker: "NVDA" },
      sections: {
        key_metrics: [{ label: "검증", value: "100 [e1]" }],
        investment_thesis: [{ text: "정상 [e1]" }],
        upside_factors: [{ text: "상승 [e1]" }],
        key_risks: [{ text: "위험 [e1]" }],
      },
    };
    for (const text of [
      "전각 [２]", "혼합 [1, e2]", "제로폭 [1,\uFEFF2]", "NBSP [1,\u00A099]",
      "NBSP 근거 [1,\u00A0e99]", "제어 공백 [1,\u001C2]",
      "슬래시 근거 [e1/e99]", "가운데점 근거 [e1·e99]", "미완성 근거 [e1] 회복 [e99",
      "미완성 번호 [99", "슬래시 번호 [1/99]", "범위 번호 [1–99]", "하이픈 번호 [1-99]",
      "물결 번호 [1~99]", "마침표 미완성 [99.",
    ]) {
      raw.sections.investment_thesis = [{ text }];
      const fallback = normalizeModelReport(JSON.stringify(raw), "report", [DETERMINISTIC_SOURCE], injected);
      expect(fallback.metadata.company).toBe("NVIDIA");
      if (fallback.format !== "A") throw new Error("expected format A fixture");
      expect(fallback.sections.investment_thesis[0]).toEqual({ text: ANY_UNAVAILABLE, unavailable: true });
    }
    raw.sections.investment_thesis = [{ text: "[Scope3] [FY2024, FY2025] 매출 [e1]" }];
    const prose = normalizeModelReport(JSON.stringify(raw), "report", [DETERMINISTIC_SOURCE], injected);
    if (prose.format !== "A") throw new Error("expected format A fixture");
    expect(prose.sections.investment_thesis[0]?.text).toBe("[Scope3] [FY2024, FY2025] 매출 [1]");
  });

  test("omits sources cited only by rejected schema fields", () => {
    const raw = {
      schema_version: 1,
      format: "A",
      metadata: { company: "NVIDIA", ticker: "NVDA" },
      sections: {
        key_metrics: [], investment_thesis: [], upside_factors: [], key_risks: [],
        rejected: [{ text: "거부된 근거 [e1]" }],
      },
    };
    expect(() => normalizeModelReport(
      JSON.stringify(raw), "report", [DETERMINISTIC_SOURCE], injected,
    )).toThrow();
  });

  test("fails closed when the payload format does not match the selected analysis type", () => {
    const comprehensive = deterministicReportFixture("comprehensive");
    expect(() => normalizeModelReport(
      JSON.stringify(comprehensive),
      "report",
      [DETERMINISTIC_SOURCE],
      injected,
    )).toThrow();
  });
});
