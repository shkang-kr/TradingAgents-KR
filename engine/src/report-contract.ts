// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0
/** Versioned structured reports shared by the JSONL bridge and deterministic renderers. */

import { z } from "zod";
import { numberCitations, type Source } from "../vendor/tradingagents/src/contracts/citations.js";

export const REPORT_SCHEMA_VERSION = 1 as const;
export const UNAVAILABLE_TEXT = "확인할 수 없습니다.";

export type AnalysisType = "report" | "comprehensive";
export type ReportFormat = "A" | "C";

export const REPORT_SECTION_ORDER = {
  A: ["key_metrics", "investment_thesis", "upside_factors", "key_risks"],
  C: [
    "executive_summary",
    "company_business_model",
    "industry_competition",
    "results_financial_condition",
    "valuation",
    "price_technical_analysis",
    "catalysts_and_risks",
    "monitoring_indicators",
  ],
} as const;

const nullableText = z.string().nullable();
const metadataInputSchema = z.strictObject({ company: nullableText, ticker: nullableText });
const blockInputSchema = z.strictObject({ text: nullableText });
const metricInputSchema = z.strictObject({ label: nullableText, value: nullableText });

const formatAInputSchema = z.strictObject({
  schema_version: z.literal(REPORT_SCHEMA_VERSION),
  format: z.literal("A"),
  metadata: metadataInputSchema,
  sections: z.strictObject({
    key_metrics: z.array(metricInputSchema),
    investment_thesis: z.array(blockInputSchema),
    upside_factors: z.array(blockInputSchema),
    key_risks: z.array(blockInputSchema),
  }),
});

const formatCInputSchema = z.strictObject({
  schema_version: z.literal(REPORT_SCHEMA_VERSION),
  format: z.literal("C"),
  metadata: metadataInputSchema,
  sections: z.strictObject({
    executive_summary: z.array(blockInputSchema),
    company_business_model: z.array(blockInputSchema),
    industry_competition: z.array(blockInputSchema),
    results_financial_condition: z.array(blockInputSchema),
    valuation: z.array(blockInputSchema),
    price_technical_analysis: z.array(blockInputSchema),
    catalysts_and_risks: z.array(blockInputSchema),
    monitoring_indicators: z.array(blockInputSchema),
  }),
});

export const modelReportSchema = z.discriminatedUnion("format", [
  formatAInputSchema,
  formatCInputSchema,
]);

export type ReportBlock = { text: string; unavailable: boolean };
export type ReportMetric = { label: string; value: string; unavailable: boolean };
export type ReportMetadata = {
  company: string | null;
  ticker: string | null;
  report_date: string;
  verified_model: string;
};
export type FormatAReport = {
  schema_version: 1;
  format: "A";
  metadata: ReportMetadata;
  sections: {
    key_metrics: ReportMetric[];
    investment_thesis: ReportBlock[];
    upside_factors: ReportBlock[];
    key_risks: ReportBlock[];
  };
};
export type FormatCReport = {
  schema_version: 1;
  format: "C";
  metadata: ReportMetadata;
  sections: {
    executive_summary: ReportBlock[];
    company_business_model: ReportBlock[];
    industry_competition: ReportBlock[];
    results_financial_condition: ReportBlock[];
    valuation: ReportBlock[];
    price_technical_analysis: ReportBlock[];
    catalysts_and_risks: ReportBlock[];
    monitoring_indicators: ReportBlock[];
  };
};
export type StructuredReport = FormatAReport | FormatCReport;

export type InjectedReportMetadata = { reportDate: string; verifiedModel: string };

function expectedFormat(analysisType: AnalysisType): ReportFormat {
  return analysisType === "report" ? "A" : "C";
}

function optionalMetadata(value: string | null): string | null {
  const trimmed = value?.trim();
  return trimmed ? trimmed : null;
}

function normalizedText(value: string | null, sources: readonly Source[]): ReportBlock {
  const trimmed = value?.trim();
  if (!trimmed) return { text: UNAVAILABLE_TEXT, unavailable: true };
  return { text: numberCitations(trimmed, sources), unavailable: false };
}

function normalizedBlocks(
  values: readonly { text: string | null }[],
  sources: readonly Source[],
): ReportBlock[] {
  if (!values.length) return [{ text: UNAVAILABLE_TEXT, unavailable: true }];
  return values.map((value) => normalizedText(value.text, sources));
}

function normalizedMetrics(
  values: readonly { label: string | null; value: string | null }[],
  sources: readonly Source[],
): ReportMetric[] {
  if (!values.length) {
    return [{ label: UNAVAILABLE_TEXT, value: UNAVAILABLE_TEXT, unavailable: true }];
  }
  return values.map((metric) => {
    const label = normalizedText(metric.label, sources);
    const value = normalizedText(metric.value, sources);
    return {
      label: label.text,
      value: value.text,
      unavailable: label.unavailable || value.unavailable,
    };
  });
}

function metadata(
  input: { company: string | null; ticker: string | null },
  injected: InjectedReportMetadata,
): ReportMetadata {
  return {
    company: optionalMetadata(input.company),
    ticker: optionalMetadata(input.ticker),
    report_date: injected.reportDate,
    verified_model: injected.verifiedModel,
  };
}

export function fallbackReport(
  analysisType: AnalysisType,
  injected: InjectedReportMetadata,
): StructuredReport {
  const unavailable = (): ReportBlock[] => [{ text: UNAVAILABLE_TEXT, unavailable: true }];
  const base = {
    schema_version: REPORT_SCHEMA_VERSION,
    metadata: {
      company: null,
      ticker: null,
      report_date: injected.reportDate,
      verified_model: injected.verifiedModel,
    },
  } as const;
  if (analysisType === "report") {
    return {
      ...base,
      format: "A",
      sections: {
        key_metrics: [{ label: UNAVAILABLE_TEXT, value: UNAVAILABLE_TEXT, unavailable: true }],
        investment_thesis: unavailable(),
        upside_factors: unavailable(),
        key_risks: unavailable(),
      },
    };
  }
  return {
    ...base,
    format: "C",
    sections: {
      executive_summary: unavailable(),
      company_business_model: unavailable(),
      industry_competition: unavailable(),
      results_financial_condition: unavailable(),
      valuation: unavailable(),
      price_technical_analysis: unavailable(),
      catalysts_and_risks: unavailable(),
      monitoring_indicators: unavailable(),
    },
  };
}

export function normalizeModelReport(
  answer: string,
  analysisType: AnalysisType,
  sources: readonly Source[],
  injected: InjectedReportMetadata,
): StructuredReport {
  let decoded: unknown;
  try {
    decoded = JSON.parse(answer);
  } catch {
    return fallbackReport(analysisType, injected);
  }
  const parsed = modelReportSchema.safeParse(decoded);
  if (!parsed.success || parsed.data.format !== expectedFormat(analysisType)) {
    return fallbackReport(analysisType, injected);
  }
  const input = parsed.data;
  const base = {
    schema_version: REPORT_SCHEMA_VERSION,
    metadata: metadata(input.metadata, injected),
  } as const;
  if (input.format === "A") {
    return {
      ...base,
      format: "A",
      sections: {
        key_metrics: normalizedMetrics(input.sections.key_metrics, sources),
        investment_thesis: normalizedBlocks(input.sections.investment_thesis, sources),
        upside_factors: normalizedBlocks(input.sections.upside_factors, sources),
        key_risks: normalizedBlocks(input.sections.key_risks, sources),
      },
    };
  }
  return {
    ...base,
    format: "C",
    sections: {
      executive_summary: normalizedBlocks(input.sections.executive_summary, sources),
      company_business_model: normalizedBlocks(input.sections.company_business_model, sources),
      industry_competition: normalizedBlocks(input.sections.industry_competition, sources),
      results_financial_condition: normalizedBlocks(input.sections.results_financial_condition, sources),
      valuation: normalizedBlocks(input.sections.valuation, sources),
      price_technical_analysis: normalizedBlocks(input.sections.price_technical_analysis, sources),
      catalysts_and_risks: normalizedBlocks(input.sections.catalysts_and_risks, sources),
      monitoring_indicators: normalizedBlocks(input.sections.monitoring_indicators, sources),
    },
  };
}

const SECTION_LABELS: Record<string, string> = {
  key_metrics: "핵심 지표",
  investment_thesis: "투자 의견",
  upside_factors: "상승 요인",
  key_risks: "핵심 위험",
  executive_summary: "요약",
  company_business_model: "기업 및 비즈니스 모델",
  industry_competition: "산업 및 경쟁",
  results_financial_condition: "실적 및 재무 상태",
  valuation: "가치 평가",
  price_technical_analysis: "주가 및 기술적 분석",
  catalysts_and_risks: "촉매 및 위험",
  monitoring_indicators: "모니터링 지표",
};

/** Compatibility text is generated from validated fields; the model's raw answer is never forwarded. */
export function reportPlainText(report: StructuredReport): string {
  const meta = report.metadata;
  const lines = [
    `기업: ${meta.company ?? UNAVAILABLE_TEXT}`,
    `티커: ${meta.ticker ?? UNAVAILABLE_TEXT}`,
    `기준일: ${meta.report_date}`,
    `검증 모델: ${meta.verified_model}`,
  ];
  for (const section of REPORT_SECTION_ORDER[report.format]) {
    lines.push("", SECTION_LABELS[section] ?? section);
    if (report.format === "A" && section === "key_metrics") {
      for (const metric of report.sections.key_metrics) lines.push(`- ${metric.label}: ${metric.value}`);
    } else {
      const blocks = (report.sections as unknown as Record<string, ReportBlock[]>)[section] ?? [];
      for (const block of blocks) lines.push(`- ${block.text}`);
    }
  }
  return lines.join("\n");
}

export const DETERMINISTIC_SOURCE: Source = {
  n: 1,
  id: "e1",
  tool: "price_history",
  label: "NVDA",
  subject: "NVDA",
  source: "self-test",
  asOf: "2026-01-02",
};

export function deterministicReportFixture(analysisType: AnalysisType): StructuredReport {
  const common = {
    schema_version: REPORT_SCHEMA_VERSION,
    metadata: { company: "NVIDIA", ticker: "NVDA" },
  } as const;
  const raw = analysisType === "report"
    ? {
        ...common,
        format: "A",
        sections: {
          key_metrics: [{ label: "검증 지표", value: "100 [e1]" }],
          investment_thesis: [{ text: "검증용 투자 의견입니다. [e1]" }],
          upside_factors: [{ text: "검증용 상승 요인입니다. [e1]" }],
          key_risks: [{ text: "검증용 핵심 위험입니다. [e1]" }],
        },
      }
    : {
        ...common,
        format: "C",
        sections: {
          executive_summary: [{ text: "검증용 요약입니다. [e1]" }],
          company_business_model: [{ text: "검증용 비즈니스 모델입니다. [e1]" }],
          industry_competition: [{ text: "검증용 산업 분석입니다. [e1]" }],
          results_financial_condition: [{ text: "검증용 재무 분석입니다. [e1]" }],
          valuation: [{ text: "검증용 가치 평가입니다. [e1]" }],
          price_technical_analysis: [{ text: "검증용 주가 분석입니다. [e1]" }],
          catalysts_and_risks: [{ text: "검증용 촉매 및 위험입니다. [e1]" }],
          monitoring_indicators: [{ text: "검증용 모니터링 지표입니다. [e1]" }],
        },
      };
  return normalizeModelReport(
    JSON.stringify(raw),
    analysisType,
    [DETERMINISTIC_SOURCE],
    { reportDate: "2026-01-02", verifiedModel: "deterministic-self-test" },
  );
}
