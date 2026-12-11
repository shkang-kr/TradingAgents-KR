// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from "bun:test";
import {
  DETERMINISTIC_SOURCE,
  REPORT_SECTION_ORDER,
  UNAVAILABLE_TEXT,
  deterministicReportFixture,
  modelReportSchema,
  normalizeModelReport,
  reportPlainText,
} from "../src/report-contract.js";

const injected = { reportDate: "2026-01-02", verifiedModel: "verified-model" };

describe("schema-v1 report contract", () => {
  test("builds deterministic A and C fixtures in fixed section order", () => {
    const report = deterministicReportFixture("report");
    const comprehensive = deterministicReportFixture("comprehensive");
    expect(report.format).toBe("A");
    expect(Object.keys(report.sections)).toEqual([...REPORT_SECTION_ORDER.A]);
    expect(report.metadata).toEqual({
      company: "NVIDIA",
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

  test("uses a complete unavailable payload for malformed or incomplete output", () => {
    for (const answer of ["not json", JSON.stringify({ schema_version: 1, format: "A" })]) {
      const report = normalizeModelReport(answer, "report", [], injected);
      expect(report.format).toBe("A");
      expect(report.metadata.company).toBeNull();
      expect(Object.keys(report.sections)).toEqual([...REPORT_SECTION_ORDER.A]);
      expect(reportPlainText(report)).toContain(UNAVAILABLE_TEXT);
    }
  });

  test("normalizes empty fields and citations without trusting HTML", () => {
    const raw = {
      schema_version: 1,
      format: "A",
      metadata: { company: "<img src=x onerror=alert(1)>", ticker: "NVDA" },
      sections: {
        key_metrics: [{ label: null, value: "100 [e1] [e99]" }],
        investment_thesis: [{ text: "<script>alert(1)</script> [e1]" }],
        upside_factors: [],
        key_risks: [{ text: "" }],
      },
    };
    const report = normalizeModelReport(
      JSON.stringify(raw),
      "report",
      [DETERMINISTIC_SOURCE],
      injected,
    );
    expect(report.metadata.company).toBe("<img src=x onerror=alert(1)>");
    if (report.format !== "A") throw new Error("expected format A fixture");
    expect(report.sections.investment_thesis[0]?.text).toBe("<script>alert(1)</script> [1]");
    expect(report.sections.key_metrics[0]?.value).toBe("100 [1]");
    expect(report.sections.key_metrics[0]?.unavailable).toBe(true);
    expect(report.sections.upside_factors).toEqual([{ text: UNAVAILABLE_TEXT, unavailable: true }]);
    expect(JSON.stringify(report)).not.toContain("e99");
  });

  test("falls back when the payload format does not match the selected analysis type", () => {
    const comprehensive = deterministicReportFixture("comprehensive");
    const result = normalizeModelReport(
      JSON.stringify(comprehensive),
      "report",
      [DETERMINISTIC_SOURCE],
      injected,
    );
    expect(result.format).toBe("A");
    expect(result.metadata.company).toBeNull();
  });
});
