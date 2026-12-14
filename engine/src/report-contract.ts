// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0
/** Versioned structured reports shared by the JSONL bridge and deterministic renderers. */

import { z } from "zod";
import { citedIds, numberCitations, type Source } from "../vendor/tradingagents/src/contracts/citations.js";

export const REPORT_SCHEMA_VERSION = 2 as const;
export const UNAVAILABLE_PREFIX = "확인되지 않음:";
export const UNAVAILABLE_REASONS = {
  missing: "내용이 제공되지 않아 확인할 수 없습니다.",
  evidence: "주장을 확인할 근거가 제공되지 않았습니다.",
  plan: "연결된 계획 단계를 확인할 수 없습니다.",
} as const;
export const UNAVAILABLE_TEXT = `${UNAVAILABLE_PREFIX} ${UNAVAILABLE_REASONS.missing}`;
export const ADJUDICATION_ACTOR = "계약 검증기" as const;
export const ADJUDICATION_STAGE = "근거 및 인용 평가" as const;
export const UNCONFIRMED_PLAN_STEP_REASON = "완료 여부를 확인할 수 없어 건너뛰었습니다." as const;
export const ADJUDICATION_REASONS = {
  accepted: "근거와 인용 형식을 확인했습니다.",
  citation: "인용 형식이 올바르지 않거나 출처를 확인할 수 없어 평가에서 제외했습니다.",
  quantitative: "수치 주장을 뒷받침하는 출처를 확인할 수 없어 평가에서 제외했습니다.",
  summary: "한 줄 요약이 한 문장 한국어 형식을 충족하지 않아 평가에서 제외했습니다.",
  empty: UNAVAILABLE_REASONS.missing,
  evidence: UNAVAILABLE_REASONS.evidence,
  plan: UNAVAILABLE_REASONS.plan,
} as const;

export type ReportCompositionStage = "parse" | "structure" | "final";
export type ReportSchemaIssue = { path: string; code: string };

export class ReportCompositionError extends Error {
  readonly stage: ReportCompositionStage;
  readonly issues: readonly ReportSchemaIssue[];
  readonly issueCount: number;

  constructor(
    stage: ReportCompositionStage,
    issues: readonly ReportSchemaIssue[],
    issueCount = issues.length,
  ) {
    super("structured report composition failed");
    this.name = "ReportCompositionError";
    this.stage = stage;
    this.issues = issues.slice(0, 8);
    this.issueCount = Math.min(Math.max(issueCount, this.issues.length), 10_000);
  }
}

export type AnalysisType = "report" | "comprehensive";
export type ReportFormat = "A" | "C";
export type FindingDisposition = "accepted" | "rejected" | "unverified";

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
const planStepInput = z.string().trim().min(1);
const metadataInputSchema = z.strictObject({ company: nullableText, ticker: nullableText });
const blockInputSchema = z.strictObject({ text: nullableText, plan_step: planStepInput });
const summaryInputSchema = z.strictObject({ text: nullableText, plan_step: planStepInput });
const metricInputSchema = z.strictObject({
  label: nullableText,
  value: nullableText,
  plan_step: planStepInput,
});

const formatAInputSchema = z.strictObject({
  schema_version: z.literal(REPORT_SCHEMA_VERSION),
  format: z.literal("A"),
  metadata: metadataInputSchema,
  one_line_summary: summaryInputSchema,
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
  one_line_summary: summaryInputSchema,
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

/** Raw model output has no disposition field. The application alone adjudicates findings. */
export const modelReportSchema = z.discriminatedUnion("format", [
  formatAInputSchema,
  formatCInputSchema,
]);

export type PlanReference = { id: string; text: string };
export type PlanOutcome = {
  plan_step_id: string;
  plan_step: string;
  detail: string;
  reason: string | null;
  actor: string;
  stage: string;
};
export type PlanExecution = {
  approved_plan: PlanReference[];
  completed_steps: PlanOutcome[];
  failed_steps: PlanOutcome[];
  capped_steps: PlanOutcome[];
  skipped_steps: PlanOutcome[];
};

type FindingFields = {
  disposition: FindingDisposition;
  reason: string;
  actor: typeof ADJUDICATION_ACTOR;
  stage: typeof ADJUDICATION_STAGE;
  source_ids: string[];
  plan_step: string;
  plan_step_id: string | null;
  unavailable: boolean;
};
export type ReportBlock = FindingFields & { text: string; original_text: string | null };
export type ReportMetric = FindingFields & {
  label: string;
  value: string;
  original_text: string | null;
  original_label: string | null;
  original_value: string | null;
};
export type ReportMetadata = {
  company: string | null;
  ticker: string | null;
  report_date: string;
  verified_model: string;
};
export type FormatAReport = {
  schema_version: 2;
  format: "A";
  metadata: ReportMetadata;
  one_line_summary: ReportBlock;
  plan_execution: PlanExecution;
  sections: {
    key_metrics: ReportMetric[];
    investment_thesis: ReportBlock[];
    upside_factors: ReportBlock[];
    key_risks: ReportBlock[];
  };
};
export type FormatCReport = {
  schema_version: 2;
  format: "C";
  metadata: ReportMetadata;
  one_line_summary: ReportBlock;
  plan_execution: PlanExecution;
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

type TraceEvent = { type?: unknown; [key: string]: unknown };
type PlanStepState = { text: string; status: "pending" | "active" | "done" | "skipped" };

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

function tracePlanSteps(event: TraceEvent): PlanStepState[] | null {
  if (event.type !== "plan.updated" || !Array.isArray(event.steps)) return null;
  const steps: PlanStepState[] = [];
  for (const raw of event.steps) {
    if (typeof raw !== "object" || raw === null) return null;
    const step = raw as Record<string, unknown>;
    if (
      typeof step.text !== "string" ||
      !["pending", "active", "done", "skipped"].includes(String(step.status))
    ) return null;
    steps.push({ text: safeUnicodeText(step.text), status: step.status as PlanStepState["status"] });
  }
  return steps;
}

function outcome(
  reference: PlanReference,
  detail: string,
  reason: string | null,
  actor: string,
  stage: string,
): PlanOutcome {
  return {
    plan_step_id: reference.id,
    plan_step: reference.text,
    detail: safeUnicodeText(detail),
    reason,
    actor,
    stage,
  };
}

/** Derive execution facts only from emitted events; model output never supplies these statuses. */
export function derivePlanExecution(events: readonly TraceEvent[]): PlanExecution {
  type ActivityOrigin = { detail: string; references: PlanReference[]; startOrder: number };
  type TerminalCandidate = ActivityOrigin & { reason: string; actor: string };

  let approved: PlanReference[] = [];
  let latest: PlanStepState[] = [];
  let active: PlanReference[] = [];
  let nextStartOrder = 0;
  const calls = new Map<string, ActivityOrigin>();
  const agents = new Map<string, ActivityOrigin>();
  const anonymousAgents: ActivityOrigin[] = [];
  const failedCandidates: TerminalCandidate[] = [];
  const cappedCandidates: TerminalCandidate[] = [];

  const agentOrigin = (event: TraceEvent): ActivityOrigin | undefined => {
    if (typeof event.event_run === "string") {
      const origin = agents.get(event.event_run);
      agents.delete(event.event_run);
      return origin;
    }
    if (anonymousAgents.length === 1) return anonymousAgents.shift();
    return undefined;
  };
  const terminalOutcomes = (candidates: readonly TerminalCandidate[]): PlanOutcome[] => {
    const results: PlanOutcome[] = [];
    for (const candidate of [...candidates].sort((left, right) => left.startOrder - right.startOrder)) {
      for (const reference of candidate.references) {
        if (!results.some((item) => item.plan_step_id === reference.id)) {
          results.push(outcome(
            reference,
            candidate.detail,
            candidate.reason,
            candidate.actor,
            "리서치 실행",
          ));
        }
      }
    }
    return results;
  };

  for (const event of events) {
    const steps = tracePlanSteps(event);
    if (steps) {
      if (!approved.length) {
        approved = steps.map((step, index) => ({ id: `plan-step-${index + 1}`, text: step.text }));
      }
      latest = steps;
      active = steps.flatMap((step, index) => {
        const reference = approved[index];
        return step.status === "active" && reference ? [reference] : [];
      });
      continue;
    }
    if (event.type === "tool.called" && typeof event.call === "string") {
      const label = typeof event.label === "string" ? event.label : String(event.name ?? event.call);
      calls.set(event.call, {
        detail: safeUnicodeText(label), references: [...active], startOrder: nextStartOrder++,
      });
    } else if (event.type === "tool.failed" && typeof event.call === "string") {
      const origin = calls.get(event.call);
      calls.delete(event.call);
      if (origin) {
        failedCandidates.push({
          ...origin,
          reason: "조사 도구가 결과를 반환하지 못했습니다.",
          actor: "조사 도구",
        });
      }
    } else if (event.type === "tool.completed" && typeof event.call === "string") {
      calls.delete(event.call);
    } else if (event.type === "agent.started") {
      const detail = typeof event.label === "string" ? event.label : "조사 에이전트 실행";
      const origin = {
        detail: safeUnicodeText(detail), references: [...active], startOrder: nextStartOrder++,
      };
      if (typeof event.event_run === "string") agents.set(event.event_run, origin);
      else anonymousAgents.push(origin);
    } else if (event.type === "agent.failed") {
      const origin = agentOrigin(event);
      if (origin) {
        failedCandidates.push({
          ...origin,
          reason: "조사 에이전트가 결과를 반환하지 못했습니다.",
          actor: "조사 에이전트",
        });
      }
    } else if (event.type === "agent.capped") {
      const origin = agentOrigin(event);
      if (origin) {
        cappedCandidates.push({
          ...origin,
          reason: "실행 한도에 도달해 조사가 제한되었습니다.",
          actor: "조사 에이전트",
        });
      }
    } else if (event.type === "agent.completed") {
      agentOrigin(event);
    }
  }

  const completed_steps: PlanOutcome[] = [];
  const skipped_steps: PlanOutcome[] = [];
  latest.forEach((step, index) => {
    const reference = approved[index];
    if (!reference) return;
    if (step.status === "done") {
      completed_steps.push(outcome(reference, step.text, null, "조사 에이전트", "리서치 실행"));
    } else if (["skipped", "pending", "active"].includes(step.status)) {
      skipped_steps.push(outcome(
        reference,
        step.text,
        step.status === "skipped"
          ? "계획 실행 중 이 단계를 건너뛰었습니다."
          : UNCONFIRMED_PLAN_STEP_REASON,
        "조사 에이전트",
        "리서치 실행",
      ));
    }
  });
  return {
    approved_plan: approved,
    completed_steps,
    failed_steps: terminalOutcomes(failedCandidates),
    capped_steps: terminalOutcomes(cappedCandidates),
    skipped_steps,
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
const MEASURED_QUANTITATIVE = /(?:\p{Nd}[\p{Nd},.]*\s*(?:조|억)(?:\s*\p{Nd}[\p{Nd},.]*\s*(?:조|억))*\s*원?|\p{Nd}[\p{Nd},.]*\s*(?:%|퍼센트|×|[xX]|달러|원|배|bps|큐비트)|[$€₩]\s*\p{Nd})/giu;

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
    if (citationContentLooksLike(content) && !VALID_CITATION_CONTENT.test(content)) return false;
  }
  return true;
}

function hasResolvedEvidence(value: string, sources: readonly Source[]): boolean | null {
  const sourceIds = sources.map((source) => source.id);
  const referenced = citedIds(value, sourceIds);
  if (!referenced.length) return null;
  const known = new Set(sourceIds);
  return referenced.every((id) => known.has(id));
}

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

function sourceIdsFrom(value: string, sources: readonly Source[]): string[] {
  return [...new Set(citedIds(value, sources.map((source) => source.id)))];
}

function normalizedDisplay(value: string): string | null {
  const withoutModelNumbers = displayTrim(value.replace(MODEL_NUMBERED_CITATION, ""));
  if (!withoutModelNumbers) return null;
  const substantive = displayTrim(withoutModelNumbers.replace(RAW_EVIDENCE_GROUP, ""));
  return substantive && SUBSTANTIVE_TEXT.test(substantive) ? withoutModelNumbers : null;
}

type Decision = {
  disposition: FindingDisposition;
  reason: string;
  sourceIds: string[];
  display: string | null;
};

function decide(
  value: string | null,
  planStep: string,
  execution: PlanExecution,
  sources: readonly Source[],
  requireQuantitativeEvidence = true,
  strictNumericEvidence = false,
): Decision {
  const trimmed = displayTrim(value);
  if (!trimmed) {
    return { disposition: "unverified", reason: ADJUDICATION_REASONS.empty, sourceIds: [], display: null };
  }
  const sourceIds = sourceIdsFrom(trimmed, sources);
  if (
    hasUnfinishedEvidenceGroup(trimmed) ||
    /\[[^\]]*\[/u.test(trimmed) ||
    MODEL_NUMBERED_CITATION_PRESENT.test(trimmed) ||
    hasResolvedEvidence(trimmed, sources) === false
  ) {
    return { disposition: "rejected", reason: ADJUDICATION_REASONS.citation, sourceIds, display: trimmed };
  }
  if (
    requireQuantitativeEvidence &&
    hasUnsupportedQuantitativeClaim(trimmed, sources, strictNumericEvidence)
  ) {
    return { disposition: "rejected", reason: ADJUDICATION_REASONS.quantitative, sourceIds, display: trimmed };
  }
  const display = normalizedDisplay(trimmed);
  if (!display) {
    return { disposition: "unverified", reason: ADJUDICATION_REASONS.empty, sourceIds, display: null };
  }
  const reference = execution.approved_plan.find((step) => step.text === displayTrim(planStep));
  if (!reference) {
    return { disposition: "unverified", reason: ADJUDICATION_REASONS.plan, sourceIds, display };
  }
  if (hasResolvedEvidence(trimmed, sources) !== true) {
    return { disposition: "unverified", reason: ADJUDICATION_REASONS.evidence, sourceIds, display };
  }
  const numbered = displayTrim(numberCitations(display, sources));
  if (!numbered || !citationGrammarIsValid(numbered)) {
    return { disposition: "rejected", reason: ADJUDICATION_REASONS.citation, sourceIds, display };
  }
  return {
    disposition: "accepted",
    reason: ADJUDICATION_REASONS.accepted,
    sourceIds,
    display: numbered,
  };
}

function findingFields(
  decision: Decision,
  planStep: string,
  execution: PlanExecution,
): FindingFields {
  const normalizedPlanStep = displayTrim(planStep) ?? safeUnicodeText(planStep);
  const reference = execution.approved_plan.find((step) => step.text === normalizedPlanStep);
  return {
    disposition: decision.disposition,
    reason: decision.reason,
    actor: ADJUDICATION_ACTOR,
    stage: ADJUDICATION_STAGE,
    source_ids: decision.sourceIds,
    plan_step: normalizedPlanStep,
    plan_step_id: reference?.id ?? null,
    unavailable: decision.disposition === "unverified",
  };
}

function normalizedBlock(
  value: { text: string | null; plan_step: string },
  sources: readonly Source[],
  execution: PlanExecution,
): ReportBlock {
  const original = value.text === null ? null : safeUnicodeText(value.text);
  const decision = decide(value.text, value.plan_step, execution, sources);
  const text = decision.display
    ? decision.disposition === "accepted" ? decision.display : displayTrim(original) ?? UNAVAILABLE_TEXT
    : UNAVAILABLE_TEXT;
  return {
    text,
    original_text: original,
    ...findingFields(decision, value.plan_step, execution),
  };
}

function summaryGrammarIsValid(value: string): boolean {
  const trimmed = displayTrim(value);
  if (!trimmed || trimmed.length > 240 || /[\r\n]/u.test(trimmed) || !/[가-힣]/u.test(trimmed)) {
    return false;
  }
  const prose = trimmed.replace(/\[[^\]]+\]/gu, "").trim();
  return (prose.match(/[.!?。！？]/gu) ?? []).length <= 1;
}

function normalizedSummaryBlock(
  value: { text: string | null; plan_step: string },
  sources: readonly Source[],
  execution: PlanExecution,
): ReportBlock {
  if (value.text === null || !displayTrim(value.text) || summaryGrammarIsValid(value.text)) {
    return normalizedBlock(value, sources, execution);
  }
  const original = safeUnicodeText(value.text);
  const display = displayTrim(original) ?? original;
  const planStep = displayTrim(value.plan_step) ?? safeUnicodeText(value.plan_step);
  const hasPlanReference = execution.approved_plan.some((step) => step.text === planStep);
  const decision: Decision = {
    disposition: hasPlanReference ? "rejected" : "unverified",
    reason: ADJUDICATION_REASONS.summary,
    sourceIds: sourceIdsFrom(display, sources),
    display,
  };
  return {
    text: display,
    original_text: original,
    ...findingFields(decision, value.plan_step, execution),
  };
}

function normalizedBlocks(
  values: readonly { text: string | null; plan_step: string }[],
  sources: readonly Source[],
  execution: PlanExecution,
): ReportBlock[] {
  const fallbackPlan = execution.approved_plan.at(-1)?.text ?? "보고서 구성";
  if (!values.length) return [normalizedBlock({ text: null, plan_step: fallbackPlan }, sources, execution)];
  return values.map((value) => normalizedBlock(value, sources, execution));
}

function normalizedMetric(
  metric: { label: string | null; value: string | null; plan_step: string },
  sources: readonly Source[],
  execution: PlanExecution,
): ReportMetric {
  const originalLabel = metric.label === null ? null : safeUnicodeText(metric.label);
  const originalValue = metric.value === null ? null : safeUnicodeText(metric.value);
  const originalText = originalLabel === null && originalValue === null
    ? null
    : `${originalLabel ?? ""}: ${originalValue ?? ""}`;
  let decision = decide(originalText, metric.plan_step, execution, sources, true, false);
  if (metric.value !== null && hasUnsupportedQuantitativeClaim(metric.value, sources, true)) {
    decision = {
      ...decision,
      disposition: "rejected",
      reason: ADJUDICATION_REASONS.quantitative,
      display: displayTrim(originalText) ?? null,
    };
  }
  const label = decision.disposition === "accepted" && originalLabel
    ? displayTrim(numberCitations(originalLabel, sources)) ?? UNAVAILABLE_TEXT
    : displayTrim(originalLabel) ?? UNAVAILABLE_TEXT;
  const metricValue = decision.disposition === "accepted" && originalValue
    ? displayTrim(numberCitations(originalValue, sources)) ?? UNAVAILABLE_TEXT
    : displayTrim(originalValue) ?? UNAVAILABLE_TEXT;
  return {
    label,
    value: metricValue,
    original_text: originalText,
    original_label: originalLabel,
    original_value: originalValue,
    ...findingFields(decision, metric.plan_step, execution),
  };
}

function normalizedMetrics(
  values: readonly { label: string | null; value: string | null; plan_step: string }[],
  sources: readonly Source[],
  execution: PlanExecution,
): ReportMetric[] {
  const fallbackPlan = execution.approved_plan.at(-1)?.text ?? "보고서 구성";
  if (!values.length) {
    return [normalizedMetric({ label: null, value: null, plan_step: fallbackPlan }, sources, execution)];
  }
  return values.map((metric) => normalizedMetric(metric, sources, execution));
}

function optionalMetadata(value: string | null, sources: readonly Source[]): string | null {
  const trimmed = displayTrim(value);
  if (!trimmed || hasResolvedEvidence(trimmed, sources) === false || MODEL_NUMBERED_CITATION_PRESENT.test(trimmed)) {
    return null;
  }
  const normalized = displayTrim(numberCitations(trimmed, sources));
  return normalized && citationGrammarIsValid(normalized) ? normalized : null;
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

function reportItems(report: StructuredReport): Array<ReportBlock | ReportMetric> {
  return [report.one_line_summary, ...Object.values(report.sections).flat()] as Array<ReportBlock | ReportMetric>;
}

function reportText(report: StructuredReport): string[] {
  const values = [
    report.metadata.company,
    report.metadata.ticker,
    report.metadata.verified_model,
  ].filter((value): value is string => value !== null);
  for (const item of reportItems(report)) {
    if ("label" in item) values.push(item.label, item.value);
    else values.push(item.text);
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

export function referencedSourceIds(report: StructuredReport): Set<string> {
  return new Set(reportItems(report).flatMap((item) => item.source_ids));
}

function finalReportIsValid(report: StructuredReport, sources: readonly Source[]): boolean {
  const summary = report.one_line_summary;
  const summaryProse = summary.text.replace(/\[[^\]]+\]/gu, "").trim();
  if (
    summary.disposition === "accepted" &&
    (
      summary.text.length > 240 || /[\r\n]/u.test(summary.text) || !/[가-힣]/u.test(summary.text) ||
      (summaryProse.match(/[.!?。！？]/gu) ?? []).length > 1
    )
  ) return false;
  const sourceNumbers = new Set(sources.map((source) => source.n));
  const sourceIds = new Set(sources.map((source) => source.id));
  if (sourceNumbers.size !== sources.length || sourceIds.size !== sources.length) return false;
  for (const item of reportItems(report)) {
    if (!item.reason || !item.actor || !item.stage || !item.plan_step) return false;
    if (item.disposition === "accepted") {
      if (!item.source_ids.length || item.source_ids.some((id) => !sourceIds.has(id))) return false;
      const texts = "label" in item ? [item.label, item.value] : [item.text];
      for (const text of texts) {
        if (!displayTrim(text) || !citationGrammarIsValid(text)) return false;
        for (const match of text.matchAll(NUMBERED_CITATION)) {
          const numbers = (match[1] ?? "").split(",").map((number) => Number(number.trim()));
          if (numbers.some((number) => !sourceNumbers.has(number))) return false;
        }
      }
    }
    if (item.disposition === "rejected" && item.original_text === null) return false;
  }
  return true;
}

export function fallbackReport(
  analysisType: AnalysisType,
  injected: InjectedReportMetadata,
  executionEvents: readonly TraceEvent[] = [],
): StructuredReport {
  const execution = derivePlanExecution(executionEvents);
  const fallbackPlan = execution.approved_plan.at(-1)?.text ?? "보고서 구성";
  const unavailableBlock = (): ReportBlock[] => [normalizedBlock(
    { text: null, plan_step: fallbackPlan }, [], execution,
  )];
  const base = {
    schema_version: REPORT_SCHEMA_VERSION,
    metadata: {
      company: null,
      ticker: null,
      report_date: injected.reportDate,
      verified_model: safeUnicodeText(injected.verifiedModel),
    },
    one_line_summary: normalizedBlock({ text: null, plan_step: fallbackPlan }, [], execution),
    plan_execution: execution,
  } as const;
  if (analysisType === "report") {
    return {
      ...base,
      format: "A",
      sections: {
        key_metrics: [normalizedMetric({ label: null, value: null, plan_step: fallbackPlan }, [], execution)],
        investment_thesis: unavailableBlock(),
        upside_factors: unavailableBlock(),
        key_risks: unavailableBlock(),
      },
    };
  }
  return {
    ...base,
    format: "C",
    sections: {
      executive_summary: unavailableBlock(),
      company_business_model: unavailableBlock(),
      industry_competition: unavailableBlock(),
      results_financial_condition: unavailableBlock(),
      valuation: unavailableBlock(),
      price_technical_analysis: unavailableBlock(),
      catalysts_and_risks: unavailableBlock(),
      monitoring_indicators: unavailableBlock(),
    },
  };
}

const REPORT_SCHEMA_PATH_SEGMENTS = new Set([
  "schema_version", "format", "metadata", "company", "ticker", "one_line_summary", "text",
  "plan_step", "sections", ...REPORT_SECTION_ORDER.A, ...REPORT_SECTION_ORDER.C, "label", "value",
]);

function diagnosticPath(path: readonly PropertyKey[]): string {
  const parts: string[] = [];
  for (const segment of path) {
    if (typeof segment === "number" && Number.isSafeInteger(segment) && segment >= 0) {
      parts.push(String(segment));
    } else if (typeof segment === "string" && REPORT_SCHEMA_PATH_SEGMENTS.has(segment)) {
      parts.push(segment);
    } else {
      return "$";
    }
  }
  return parts.length ? parts.join(".") : "$";
}

function structureError(error: z.ZodError): ReportCompositionError {
  const issues = error.issues.slice(0, 8).map((issue) => ({
    path: diagnosticPath(issue.path),
    code: /^[a-z_]+$/u.test(issue.code) ? issue.code : "schema_issue",
  }));
  return new ReportCompositionError("structure", issues, error.issues.length);
}

export function normalizeModelReport(
  answer: string,
  analysisType: AnalysisType,
  sources: readonly Source[],
  injected: InjectedReportMetadata,
  executionEvents: readonly TraceEvent[] = [],
): StructuredReport {
  let decoded: unknown;
  try {
    decoded = JSON.parse(answer);
  } catch {
    throw new ReportCompositionError("parse", [{ path: "$", code: "invalid_json" }]);
  }
  const parsed = modelReportSchema.safeParse(decoded);
  if (!parsed.success) throw structureError(parsed.error);
  if (parsed.data.format !== expectedFormat(analysisType)) {
    throw new ReportCompositionError("structure", [{ path: "format", code: "format_mismatch" }]);
  }
  const input = parsed.data;
  const execution = derivePlanExecution(executionEvents);
  const base = {
    schema_version: REPORT_SCHEMA_VERSION,
    metadata: metadata(input.metadata, injected, sources),
    one_line_summary: normalizedSummaryBlock(input.one_line_summary, sources, execution),
    plan_execution: execution,
  } as const;
  let report: StructuredReport;
  if (input.format === "A") {
    report = {
      ...base,
      format: "A",
      sections: {
        key_metrics: normalizedMetrics(input.sections.key_metrics, sources, execution),
        investment_thesis: normalizedBlocks(input.sections.investment_thesis, sources, execution),
        upside_factors: normalizedBlocks(input.sections.upside_factors, sources, execution),
        key_risks: normalizedBlocks(input.sections.key_risks, sources, execution),
      },
    };
  } else {
    report = {
      ...base,
      format: "C",
      sections: {
        executive_summary: normalizedBlocks(input.sections.executive_summary, sources, execution),
        company_business_model: normalizedBlocks(input.sections.company_business_model, sources, execution),
        industry_competition: normalizedBlocks(input.sections.industry_competition, sources, execution),
        results_financial_condition: normalizedBlocks(input.sections.results_financial_condition, sources, execution),
        valuation: normalizedBlocks(input.sections.valuation, sources, execution),
        price_technical_analysis: normalizedBlocks(input.sections.price_technical_analysis, sources, execution),
        catalysts_and_risks: normalizedBlocks(input.sections.catalysts_and_risks, sources, execution),
        monitoring_indicators: normalizedBlocks(input.sections.monitoring_indicators, sources, execution),
      },
    };
  }
  if (!finalReportIsValid(report, sources)) {
    throw new ReportCompositionError("final", [{ path: "$", code: "final_validation" }]);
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
    "",
    "핵심 요약",
    `- ${report.one_line_summary.disposition === "accepted" ? report.one_line_summary.text : `${UNAVAILABLE_PREFIX} ${report.one_line_summary.reason}`}`,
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

export const DETERMINISTIC_PLAN_STEPS = [
  "시장 자료 수집",
  "공시와 재무 검토",
  "가치 평가",
  "보고서 구성",
] as const;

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

export function deterministicExecutionEvents(): TraceEvent[] {
  const plan = (statuses: PlanStepState["status"][]): TraceEvent => ({
    type: "plan.updated",
    steps: DETERMINISTIC_PLAN_STEPS.map(
      (text, index) => ({ text, status: statuses[index] ?? "pending" }),
    ),
  });
  return [
    plan(["active", "pending", "pending", "pending"]),
    { type: "tool.called", call: "call-failed", name: "news", args: {}, label: "뉴스 검색", kind: "data" },
    { type: "tool.failed", call: "call-failed", error: { kind: "data_no_data", message: "자료 없음" } },
    plan(["done", "active", "pending", "pending"]),
    {
      type: "agent.started",
      agent: "equity",
      label: "Equity Research",
      tier: "deep",
      model: "deterministic-self-test",
    },
    { type: "agent.capped", cap: "steps" },
    plan(["done", "done", "pending", "done"]),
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
    one_line_summary: {
      text: `${turnLabel} 분석의 핵심 결론은 검증된 시장 자료와 공시 근거에 기반합니다. [${marketEvidence}, ${filingEvidence}]`,
      plan_step: "보고서 구성",
    },
  } as const;
  const raw = analysisType === "report"
    ? {
        ...common,
        format: "A" as const,
        sections: {
          key_metrics: [{
            label: `${turnLabel} 검증 지표`, value: `100달러 [${marketEvidence}]`, plan_step: "시장 자료 수집",
          }],
          investment_thesis: [{
            text: `${turnLabel} 검증용 투자 의견입니다. [${marketEvidence}, ${filingEvidence}]`,
            plan_step: "보고서 구성",
          }],
          upside_factors: [{ text: "매출은 900% 증가했습니다.", plan_step: "공시와 재무 검토" }],
          key_risks: [{ text: "공식 전망 자료를 확보하지 못했습니다.", plan_step: "가치 평가" }],
        },
      }
    : {
        ...common,
        format: "C" as const,
        sections: {
          executive_summary: [
            {
              text: `${turnLabel} 검증용 요약입니다. [${marketEvidence}, ${filingEvidence}]`,
              plan_step: "보고서 구성",
            },
            { text: "영업이익은 900% 증가했습니다.", plan_step: "공시와 재무 검토" },
            { text: "경쟁사 전망은 추가 자료가 필요합니다.", plan_step: "가치 평가" },
          ],
          company_business_model: [{ text: `비즈니스 모델입니다. [${filingEvidence}]`, plan_step: "공시와 재무 검토" }],
          industry_competition: [{ text: `산업 분석입니다. [${marketEvidence}]`, plan_step: "시장 자료 수집" }],
          results_financial_condition: [{ text: `재무 분석입니다. [${filingEvidence}]`, plan_step: "공시와 재무 검토" }],
          valuation: [{ text: "가치 평가 근거를 확보하지 못했습니다.", plan_step: "가치 평가" }],
          price_technical_analysis: [{ text: `주가 분석입니다. [${marketEvidence}]`, plan_step: "시장 자료 수집" }],
          catalysts_and_risks: [{ text: `촉매 및 위험입니다. [${filingEvidence}]`, plan_step: "공시와 재무 검토" }],
          monitoring_indicators: [{ text: `모니터링 지표입니다. [${marketEvidence}]`, plan_step: "보고서 구성" }],
        },
      };
  return normalizeModelReport(
    JSON.stringify(raw),
    analysisType,
    sources,
    { reportDate: turn === "followup" ? "2026-01-03" : "2026-01-02", verifiedModel },
    deterministicExecutionEvents(),
  );
}
