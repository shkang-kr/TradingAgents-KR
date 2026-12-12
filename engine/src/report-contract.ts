// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0
/** Versioned structured reports shared by the JSONL bridge and deterministic renderers. */

import { z } from "zod";
import { citedIds, numberCitations, type Source } from "../vendor/tradingagents/src/contracts/citations.js";

export const REPORT_SCHEMA_VERSION = 1 as const;
export const UNAVAILABLE_PREFIX = "확인되지 않음:";
export const UNAVAILABLE_REASONS = {
  missing: "내용이 제공되지 않음",
  citation: "인용 형식을 확인할 수 없음",
  quantitative: "수치 근거가 확인되지 않음",
  empty: "유효한 내용이 제공되지 않음",
} as const;
export const UNAVAILABLE_TEXT = `${UNAVAILABLE_PREFIX} ${UNAVAILABLE_REASONS.missing}`;

export class ReportCompositionError extends Error {
  constructor(message = "structured report composition failed") {
    super(message);
    this.name = "ReportCompositionError";
  }
}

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

export function safeUnicodeText(value: string): string {
  return [...value].map((character) => {
    const codePoint = character.codePointAt(0) ?? 0;
    return codePoint >= 0xD800 && codePoint <= 0xDFFF ? "\uFFFD" : character;
  }).join("");
}

function displayTrim(value: string | null): string | undefined {
  return value === null
    ? undefined
    : safeUnicodeText(value).replace(/^[\s\u0085\u001C-\u001F]+|[\s\u0085\u001C-\u001F]+$/gu, "");
}

function hasResolvedEvidence(value: string, sources: readonly Source[]): boolean | null {
  const sourceIds = sources.map((source) => source.id);
  const referenced = citedIds(value, sourceIds);
  if (!referenced.length) return null;
  const known = new Set(sourceIds);
  return referenced.every((id) => known.has(id));
}

const MEASURED_QUANTITATIVE = /(?:\p{Nd}[\p{Nd},.]*\s*(?:조|억)(?:\s*\p{Nd}[\p{Nd},.]*\s*(?:조|억))*\s*원?|\p{Nd}[\p{Nd},.]*\s*(?:%|퍼센트|×|[xX]|달러|원|배|bps|큐비트)|[$€₩]\s*\p{Nd})/giu;

function maskedCitationText(value: string): string {
  return value
    .replace(RAW_EVIDENCE_GROUP, (match) => " ".repeat(match.length))
    .replace(MODEL_NUMBERED_CITATION, (match) => " ".repeat(match.length));
}

function evidenceWindowEnd(value: string, start: number, upperBound: number): number {
  let depth = 0;
  for (let index = start; index < upperBound; index += 1) {
    const character = value[index];
    if (character === "[") depth += 1;
    else if (character === "]" && depth > 0) depth -= 1;
    else if (depth === 0 && character && /[;.!?。！？\n]/u.test(character)) {
      const after = value.slice(index + 1, upperBound);
      const trailing = after.match(new RegExp(
        `^[\\s\\u0085\\u001C-\\u001F]*(${RAW_EVIDENCE_GROUP.source})`,
        "iu",
      ));
      return trailing ? index + 1 + trailing[0].length : index + 1;
    }
  }
  return upperBound;
}

function hasResolvedTerminalEvidence(value: string, sources: readonly Source[]): boolean {
  const groups = [...value.matchAll(new RegExp(RAW_EVIDENCE_GROUP.source, "giu"))];
  const terminal = groups.at(-1);
  if (!terminal || terminal.index === undefined) return false;
  if (value.slice(terminal.index + terminal[0].length).trim() !== "") return false;
  return hasResolvedEvidence(terminal[0], sources) === true;
}

function hasUnsupportedQuantitativeClaim(
  value: string,
  sources: readonly Source[],
  strictNumeric = false,
): boolean {
  const masked = maskedCitationText(value);
  if (strictNumeric) {
    return /\p{Nd}/u.test(masked) && hasResolvedEvidence(value, sources) !== true;
  }
  const matches = [...masked.matchAll(MEASURED_QUANTITATIVE)];
  if (matches.length && hasResolvedTerminalEvidence(value, sources)) return false;
  return matches.some((match, index) => {
    const start = (match.index ?? 0) + match[0].length;
    const upperBound = matches[index + 1]?.index ?? value.length;
    const end = evidenceWindowEnd(value, start, upperBound);
    return hasResolvedEvidence(value.slice(start, end), sources) !== true;
  });
}

type NormalizedModelText = { text: string | null; reason: string | null };

function unavailable(reason: string): string {
  return `${UNAVAILABLE_PREFIX} ${reason}`;
}

function normalizedModelText(
  value: string | null,
  sources: readonly Source[],
  requireQuantitativeEvidence = false,
  strictNumericEvidence = false,
): NormalizedModelText {
  const trimmed = displayTrim(value);
  if (!trimmed) return { text: null, reason: UNAVAILABLE_REASONS.missing };
  if (hasUnfinishedEvidenceGroup(trimmed) || /\[[^\]]*\[/u.test(trimmed)) {
    return { text: null, reason: UNAVAILABLE_REASONS.citation };
  }
  if (
    requireQuantitativeEvidence &&
    hasUnsupportedQuantitativeClaim(trimmed, sources, strictNumericEvidence)
  ) return { text: null, reason: UNAVAILABLE_REASONS.quantitative };
  const evidenceResolved = hasResolvedEvidence(trimmed, sources);
  const hadModelNumber = MODEL_NUMBERED_CITATION_PRESENT.test(trimmed);
  if (evidenceResolved === false || hadModelNumber) {
    return { text: null, reason: UNAVAILABLE_REASONS.citation };
  }
  const withoutModelNumbers = displayTrim(trimmed.replace(MODEL_NUMBERED_CITATION, ""));
  if (!withoutModelNumbers) return { text: null, reason: UNAVAILABLE_REASONS.empty };
  const normalized = displayTrim(numberCitations(withoutModelNumbers, sources));
  if (!normalized || !citationGrammarIsValid(normalized)) {
    return { text: null, reason: UNAVAILABLE_REASONS.citation };
  }
  const substantive = displayTrim(normalized.replace(NUMBERED_CITATION, ""));
  return substantive && SUBSTANTIVE_TEXT.test(substantive)
    ? { text: normalized, reason: null }
    : { text: null, reason: UNAVAILABLE_REASONS.empty };
}

function optionalMetadata(value: string | null, sources: readonly Source[]): string | null {
  return normalizedModelText(value, sources).text;
}

function normalizedText(
  value: string | null,
  sources: readonly Source[],
  requireQuantitativeEvidence = false,
  strictNumericEvidence = false,
): ReportBlock {
  const normalized = normalizedModelText(
    value,
    sources,
    requireQuantitativeEvidence,
    strictNumericEvidence,
  );
  if (!normalized.text) {
    return { text: unavailable(normalized.reason ?? UNAVAILABLE_REASONS.empty), unavailable: true };
  }
  return { text: normalized.text, unavailable: false };
}

function normalizedBlocks(
  values: readonly { text: string | null }[],
  sources: readonly Source[],
): ReportBlock[] {
  if (!values.length) return [{ text: UNAVAILABLE_TEXT, unavailable: true }];
  return values.map((value) => normalizedText(value.text, sources, true));
}

function normalizedMetrics(
  values: readonly { label: string | null; value: string | null }[],
  sources: readonly Source[],
): ReportMetric[] {
  if (!values.length) {
    return [{ label: UNAVAILABLE_TEXT, value: UNAVAILABLE_TEXT, unavailable: true }];
  }
  return values.map((metric) => {
    const label = normalizedText(metric.label, sources, true);
    const value = normalizedText(metric.value, sources, true, true);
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
  sources: readonly Source[],
): ReportMetadata {
  return {
    company: optionalMetadata(input.company, sources),
    ticker: optionalMetadata(input.ticker, sources),
    report_date: injected.reportDate,
    verified_model: safeUnicodeText(injected.verifiedModel),
  };
}

const NUMBERED_CITATION = /\[([0-9]+(?:,[ \t\r\n]*[0-9]+)*)\]/g;
const MODEL_NUMBERED_CITATION = /\[[0-9]+(?:,[ \t\r\n]*[0-9]+)*\]/g;
const MODEL_NUMBERED_CITATION_PRESENT = /\[[0-9]+(?:,[ \t\r\n]*[0-9]+)*\]/;
const RAW_EVIDENCE_GROUP = /\[\s*e[1-9]\d*(?:\s*[-\u2013\u2014]\s*e[1-9]\d*)?(?:\s*[,;]\s*e[1-9]\d*(?:\s*[-\u2013\u2014]\s*e[1-9]\d*)?)*\s*\]/giu;
const SUBSTANTIVE_TEXT = /[\p{L}\p{N}\p{S}]/u;
const BRACKET_CONTENT = /\[([^\]]*)\]/gu;
const VALID_CITATION_CONTENT = /^[0-9]+(?:,[ \t\r\n]*[0-9]+)*$/;
const NUMERIC_CITATION_SHAPE = /^[\p{Nd},.;/·~〜～\-\u2013\u2014\p{White_Space}\uFEFF\u001C-\u001F]+$/u;
const DECIMAL = /\p{Nd}/u;
const EVIDENCE_HINT = /(?:^|[^\p{L}\p{Nd}_])[eE]\p{Nd}+(?=$|[^\p{L}\p{Nd}_])/u;

function citationContentLooksLike(content: string): boolean {
  return EVIDENCE_HINT.test(content) ||
    (NUMERIC_CITATION_SHAPE.test(content) && DECIMAL.test(content));
}

function hasUnfinishedEvidenceGroup(text: string): boolean {
  const open = text.lastIndexOf("[");
  return open > text.lastIndexOf("]") && citationContentLooksLike(text.slice(open + 1));
}

function citationGrammarIsValid(text: string): boolean {
  for (const match of text.matchAll(BRACKET_CONTENT)) {
    const content = match[1] ?? "";
    const citationLike = citationContentLooksLike(content);
    if (citationLike && !VALID_CITATION_CONTENT.test(content)) return false;
  }
  return true;
}

function reportText(report: StructuredReport): string[] {
  const values = [
    report.metadata.company,
    report.metadata.ticker,
    report.metadata.verified_model,
  ].filter((value): value is string => value !== null);
  for (const items of Object.values(report.sections)) {
    for (const item of items) {
      if ("label" in item) values.push(item.label, item.value);
      else values.push(item.text);
    }
  }
  return values;
}

export function citedSourceNumbers(report: StructuredReport): Set<number> {
  const numbers = new Set<number>();
  for (const text of reportText(report)) {
    for (const match of text.matchAll(NUMBERED_CITATION)) {
      for (const number of (match[1] ?? "").split(",")) numbers.add(Number(number.trim()));
    }
  }
  return numbers;
}

function isUnavailableText(value: string): boolean {
  return value.startsWith(`${UNAVAILABLE_PREFIX} `) &&
    (Object.values(UNAVAILABLE_REASONS) as string[]).includes(value.slice(UNAVAILABLE_PREFIX.length + 1));
}

function finalReportIsValid(report: StructuredReport, sources: readonly Source[]): boolean {
  const sourceNumbers = new Set(sources.map((source) => source.n));
  const sourceIds = new Set(sources.map((source) => source.id));
  if (sourceNumbers.size !== sources.length || sourceIds.size !== sources.length) return false;
  for (const text of reportText(report)) {
    if (!displayTrim(text) || !citationGrammarIsValid(text)) return false;
    for (const match of text.matchAll(NUMBERED_CITATION)) {
      const numbers = (match[1] ?? "").split(",").map((number) => Number(number.trim()));
      if (numbers.some((number) => !sourceNumbers.has(number))) return false;
    }
  }
  for (const items of Object.values(report.sections)) {
    for (const item of items) {
      if ("label" in item) {
        if (item.unavailable && !isUnavailableText(item.label) && !isUnavailableText(item.value)) return false;
      } else if (item.unavailable && !isUnavailableText(item.text)) return false;
    }
  }
  return true;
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
      verified_model: safeUnicodeText(injected.verifiedModel),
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
    throw new ReportCompositionError("model output is not valid JSON");
  }
  const parsed = modelReportSchema.safeParse(decoded);
  if (!parsed.success || parsed.data.format !== expectedFormat(analysisType)) {
    throw new ReportCompositionError("model output does not match the selected report schema");
  }
  const input = parsed.data;
  const base = {
    schema_version: REPORT_SCHEMA_VERSION,
    metadata: metadata(input.metadata, injected, sources),
  } as const;
  let report: StructuredReport;
  if (input.format === "A") {
    report = {
      ...base,
      format: "A",
      sections: {
        key_metrics: normalizedMetrics(input.sections.key_metrics, sources),
        investment_thesis: normalizedBlocks(input.sections.investment_thesis, sources),
        upside_factors: normalizedBlocks(input.sections.upside_factors, sources),
        key_risks: normalizedBlocks(input.sections.key_risks, sources),
      },
    };
  } else {
    report = {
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
  if (!finalReportIsValid(report, sources)) {
    throw new ReportCompositionError("normalized report failed final validation");
  }
  return report;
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

export const DETERMINISTIC_SOURCES: readonly Source[] = [
  {
    n: 1,
    id: "e1",
    tool: "price_history",
    label: "NVDA 시장 자료",
    subject: "NVDA-US",
    source: "self-test-market",
    asOf: "2026-01-02",
  },
  {
    n: 2,
    id: "e2",
    tool: "filings",
    label: "NVIDIA 공시",
    subject: "NVIDIA-FILING",
    source: "self-test-filing",
    asOf: "2026-01-02",
  },
];
export const DETERMINISTIC_SOURCE = DETERMINISTIC_SOURCES[0] as Source;

export function deterministicSources(turn: "initial" | "followup"): readonly Source[] {
  if (turn === "initial") return DETERMINISTIC_SOURCES;
  return [
    {
      n: 1,
      id: "e3",
      tool: "price_history",
      label: "NVDA 후속 시장 자료",
      subject: "NVDA-US-FOLLOWUP",
      source: "self-test-followup-market",
      asOf: "2026-01-03",
    },
    {
      n: 2,
      id: "e4",
      tool: "filings",
      label: "NVIDIA 후속 공시",
      subject: "NVIDIA-FILING-FOLLOWUP",
      source: "self-test-followup-filing",
      asOf: "2026-01-03",
    },
  ];
}

export function deterministicReportFixture(
  analysisType: AnalysisType,
  verifiedModel = "deterministic-self-test",
  turn: "initial" | "followup" = "initial",
): StructuredReport {
  const turnLabel = turn === "followup" ? "후속" : "초기";
  const sources = deterministicSources(turn);
  const marketEvidence = sources[0]?.id ?? "e1";
  const filingEvidence = sources[1]?.id ?? "e2";
  const common = {
    schema_version: REPORT_SCHEMA_VERSION,
    metadata: { company: `NVIDIA [${filingEvidence}]`, ticker: "NVDA" },
  } as const;
  const raw = analysisType === "report"
    ? {
        ...common,
        format: "A",
        sections: {
          key_metrics: [{ label: `${turnLabel} 검증 지표`, value: `100 [${marketEvidence}]` }],
          investment_thesis: [{
            text: `${turnLabel} 검증용 투자 의견입니다. [${marketEvidence}, ${filingEvidence}]`,
          }],
          upside_factors: [{ text: `${turnLabel} 검증용 상승 요인입니다. [${filingEvidence}]` }],
          key_risks: [{ text: `${turnLabel} 검증용 핵심 위험입니다. [${marketEvidence}]` }],
        },
      }
    : {
        ...common,
        format: "C",
        sections: {
          executive_summary: [{
            text: `${turnLabel} 검증용 요약입니다. [${marketEvidence}, ${filingEvidence}]`,
          }],
          company_business_model: [{
            text: `${turnLabel} 검증용 비즈니스 모델입니다. [${filingEvidence}]`,
          }],
          industry_competition: [{ text: `${turnLabel} 검증용 산업 분석입니다. [${marketEvidence}]` }],
          results_financial_condition: [{
            text: `${turnLabel} 검증용 재무 분석입니다. [${marketEvidence}]`,
          }],
          valuation: [{
            text: `${turnLabel} 검증용 가치 평가입니다. [${marketEvidence}, ${filingEvidence}]`,
          }],
          price_technical_analysis: [{ text: `${turnLabel} 검증용 주가 분석입니다. [${marketEvidence}]` }],
          catalysts_and_risks: [{ text: `${turnLabel} 검증용 촉매 및 위험입니다. [${filingEvidence}]` }],
          monitoring_indicators: [{
            text: `${turnLabel} 검증용 모니터링 지표입니다. [${marketEvidence}]`,
          }],
        },
      };
  return normalizeModelReport(
    JSON.stringify(raw),
    analysisType,
    sources,
    { reportDate: turn === "followup" ? "2026-01-03" : "2026-01-02", verifiedModel },
  );
}
