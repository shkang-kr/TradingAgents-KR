// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0
"use strict";

const state = {
  researchId: null, source: null, phase: null, analysisType: "comprehensive", sources: [], report: null,
  adjudication: null, adjudicationLists: {}, lastAdjudicationTrigger: null,
  toolLabels: new Map(), activityItems: new Map(), turnActive: false, followupEditVersion: 0,
  followupSubmission: 0,
  reportVersion: 0
};
const CANCEL_TIMEOUT_MS = 10000;
const UNAVAILABLE_TEXT = "확인되지 않음: 내용이 제공되지 않음";
const EMPTY_SOURCES_TEXT = "출처 없음";
const byId = (id) => document.getElementById(id);

const AGENT_LABELS = {
  main: "보고서 구성",
  equity: "기업 분석",
  macro: "거시환경 분석",
  quant: "가격·정량 분석",
  risk: "위험 분석",
  bull: "시나리오·논지 검증",
  bear: "시나리오·논지 검증",
  "bull-research": "시나리오·논지 검증",
  "bear-research": "시나리오·논지 검증",
  "thesis-review": "시나리오·논지 검증"
};

const TOOL_LABELS = {
  article: "기사 원문 확인", beta: "베타 분석", calc: "수치 계산", comps: "비교기업 분석",
  corporate_actions: "기업행동 조회", correlation: "상관관계 분석", dcf: "DCF 가치평가",
  estimates: "시장 전망치 조회", evidence: "근거 자료 확인", filing_section: "공시 항목 확인",
  filings: "공시 조회", find_instrument: "종목 식별", indicators: "지표 계산",
  macro_series: "거시경제 지표 조회", markets: "시장 현황 조회", news: "뉴스 조회",
  optimize_portfolio: "포트폴리오 최적화", ownership: "소유구조 조회",
  portfolio_risk: "포트폴리오 위험 분석", prediction_markets: "예측시장 조회",
  price_history: "가격 이력 조회", profile: "기업 정보 조회", quote: "시세 조회",
  recall_memory: "이전 분석 확인", record_decision: "분석 판단 기록", returns_risk: "수익률·위험 분석",
  run_agent: "전문 분석 요청", save_note: "분석 메모 저장", screen: "종목 선별", shares: "주식 수 계산",
  statements: "재무제표 조회", tauric_view: "Tauric 리서치 조회", technicals: "기술적 지표 조회",
  update_plan: "조사 계획 갱신", use_skill: "분석 절차 불러오기"
};

const NOTICE_LABELS = {
  answer_cut: "답변 길이 제한으로 일부 내용이 생략되었습니다.",
  answer_empty: "제한 시간 안에 답변을 완성하지 못했습니다.",
  capability_unavailable: "필요한 데이터 기능을 사용할 수 없습니다.",
  context_elided: "이전 분석 자료 일부를 제외하고 계속합니다.",
  memory_failed: "분석 메모를 저장하지 못했습니다.",
  model_retry: "모델 응답을 다시 요청하고 있습니다.",
  cap_steps: "분석 단계 제한에 도달해 현재 자료로 마무리합니다.",
  cap_subagents: "전문 분석 횟수 제한에 도달해 현재 자료로 마무리합니다.",
  cap_tokens: "토큰 제한에 도달해 현재 자료로 마무리합니다.",
  cap_time: "분석 시간 제한에 도달해 현재 자료로 마무리합니다."
};

const PLAN_STATUS_LABELS = {
  pending: "대기", active: "수행 중", done: "완료", skipped: "건너뜀 · 완료 확인되지 않음"
};
const ACTIVITY_STATUS_LABELS = {
  active: "수행 중", done: "완료", failed: "최종 실패", capped: "제한 도달",
  queued: "대기열", waiting_quota: "요청 간격 대기",
  waiting_cooldown: "공급자 제한 해제 대기", in_flight: "자료 요청 중",
  success: "완료", cancelled: "중지", deadline_exceeded: "기한 초과",
  provider_unavailable: "공급자 이용 불가", final_failure: "최종 실패"
};

const REPORT_SECTIONS = {
  A: [
    ["key_metrics", "핵심 지표"],
    ["investment_thesis", "투자 논지"],
    ["upside_factors", "상승 요인"],
    ["key_risks", "핵심 위험"]
  ],
  C: [
    ["executive_summary", "핵심 요약"],
    ["company_business_model", "기업과 사업 모델"],
    ["industry_competition", "산업 및 경쟁 구도"],
    ["results_financial_condition", "실적 및 재무 상태"],
    ["valuation", "밸류에이션"],
    ["price_technical_analysis", "가격 및 기술적 분석"],
    ["catalysts_and_risks", "촉매와 위험"],
    ["monitoring_indicators", "모니터링 지표"]
  ]
};

const elements = {
  researchView: byId("research-view"), workspace: byId("workspace"), researchForm: byId("research-form"),
  question: byId("question"), model: byId("model-select"), title: byId("research-title"),
  kicker: byId("workspace-kicker"), status: byId("status"), planPanel: byId("plan-panel"),
  planList: byId("plan-list"), revisionForm: byId("revision-form"), revision: byId("revision"),
  approve: byId("approve-plan"), progressPanel: byId("progress-panel"),
  progressPlanList: byId("progress-plan-list"), progressList: byId("progress-list"),
  reportPanel: byId("report-panel"), reportTitle: byId("report-title"), reportBody: byId("report-body"),
  adjudicationPanel: byId("adjudication-panel"), adjudicationTitle: byId("adjudication-title"),
  adjudicationCards: byId("adjudication-cards"), generateReport: byId("generate-report"),
  adjudicationDialog: byId("adjudication-dialog"), adjudicationDialogTitle: byId("adjudication-dialog-title"),
  adjudicationList: byId("adjudication-list"), closeAdjudicationDialog: byId("close-adjudication-dialog"),
  reportMetadata: byId("report-metadata"), reportEdition: byId("report-edition"),
  reportCompany: byId("report-company"), reportTicker: byId("report-ticker"),
  reportDate: byId("report-date"), reportModel: byId("report-model"),
  reportSummary: byId("report-summary"), reportSummaryText: byId("report-summary-text"),
  reportSummaryDetail: byId("report-summary-detail"),
  reportSections: byId("report-sections"), reportSources: byId("report-sources"),
  reportUnverified: byId("report-unverified"), unverifiedList: byId("unverified-list"),
  sourceList: byId("source-list"),
  followupForm: byId("followup-form"), followup: byId("followup"), error: byId("error-box"),
  cancel: byId("cancel-turn"), pdf: byId("pdf-button"), settings: byId("settings-dialog"),
  settingsMessage: byId("settings-message"), pdfCover: byId("pdf-cover"),
  pdfScope: byId("pdf-scope"),
  tauricStatus: byId("tauric-status"), bedrockStatus: byId("bedrock-status")
};

function setText(element, value) {
  element.textContent = typeof value === "string" ? value : "";
}

function show(element, visible = true) {
  element.classList.toggle("hidden", !visible);
}

function displayValue(value) {
  if (typeof value !== "string") return UNAVAILABLE_TEXT;
  const trimmed = value.replace(/^[\s\u0085\u001C-\u001F]+|[\s\u0085\u001C-\u001F]+$/gu, "");
  return trimmed || UNAVAILABLE_TEXT;
}

function resetReportTemplate() {
  state.reportVersion += 1;
  state.report = null;
  state.sources = [];
  elements.reportBody.classList.remove("template-a", "template-c");
  elements.reportMetadata.removeAttribute("data-section");
  elements.reportSummary.dataset.section = "one_line_summary";
  setText(elements.reportEdition, "");
  setText(elements.reportCompany, "");
  setText(elements.reportTicker, "");
  setText(elements.reportDate, "");
  setText(elements.reportModel, "");
  setText(elements.reportSummaryText, "");
  elements.reportSummaryDetail.replaceChildren();
  elements.reportSections.replaceChildren();
  elements.unverifiedList.replaceChildren();
  show(elements.reportUnverified, false);
  elements.sourceList.replaceChildren();
  elements.pdf.disabled = true;
}

function resetAdjudication() {
  state.adjudication = null;
  state.adjudicationLists = {};
  state.lastAdjudicationTrigger = null;
  elements.adjudicationList.replaceChildren();
  show(elements.adjudicationPanel, false);
  if (elements.adjudicationDialog.open) elements.adjudicationDialog.close();
  elements.adjudicationCards.querySelectorAll("button").forEach((button) => {
    setText(button.querySelector("strong"), "0");
    const empty = button.querySelector("small");
    if (empty) setText(empty, "해당 항목 없음");
  });
  elements.generateReport.disabled = true;
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body !== undefined) headers.set("Content-Type", "application/json");
  if ((options.method || "GET") !== "GET") headers.set("X-TradingAgents-Web-Request", "1");
  const response = await fetch(path, {...options, headers, credentials: "same-origin"});
  let payload = {};
  try { payload = await response.json(); } catch { payload = {}; }
  if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : "요청을 처리하지 못했습니다.");
  return payload;
}

function showError(message) {
  setText(elements.error, message);
  show(elements.error, true);
  elements.error.focus();
}

function clearError() {
  setText(elements.error, "");
  show(elements.error, false);
}

function agentLabel(agent) {
  return typeof agent === "string" && AGENT_LABELS[agent] ? AGENT_LABELS[agent] : "전문 분석 에이전트";
}

function toolLabel(event) {
  const base = typeof event.name === "string" && TOOL_LABELS[event.name] ? TOOL_LABELS[event.name] : "분석 자료 처리";
  const args = event.args && typeof event.args === "object" ? event.args : {};
  const subject = [args.symbol, args.ticker, args.instrument].find((value) => typeof value === "string" && value);
  const symbols = Array.isArray(args.symbols)
    ? args.symbols.filter((value) => typeof value === "string" && value).join(", ")
    : "";
  return subject || symbols ? `${base} · ${subject || symbols}` : base;
}

function noticeLabel(event) {
  if (typeof event.code === "string" && NOTICE_LABELS[event.code]) return NOTICE_LABELS[event.code];
  return event.level === "error" ? "분석 중 오류 알림이 발생했습니다." : "분석 진행 알림이 있습니다.";
}

function stage(name) {
  const order = ["plan", "run", "report"];
  document.querySelectorAll("[data-stage]").forEach((item) => {
    const current = order.indexOf(item.dataset.stage);
    const selected = order.indexOf(name);
    item.classList.toggle("active", current === selected);
    item.classList.toggle("done", current < selected);
  });
}

function beginWorkspace(question, analysisType) {
  state.analysisType = analysisType;
  state.turnActive = true;
  setText(elements.title, question);
  setText(elements.reportTitle, analysisType === "report" ? "리서치 보고서" : "종합 분석");
  show(elements.researchView, false);
  show(elements.workspace, true);
  show(elements.planPanel, true);
  show(elements.progressPanel, false);
  resetAdjudication();
  show(elements.reportPanel, false);
  show(elements.cancel, true);
  clearError();
  elements.planList.replaceChildren();
  elements.progressPlanList.replaceChildren();
  elements.progressList.replaceChildren();
  resetReportTemplate();
  state.toolLabels.clear();
  state.activityItems.clear();
  stage("plan");
  window.scrollTo({top: 0, behavior: "smooth"});
}

function openEventStream(researchId) {
  if (state.source) state.source.close();
  const source = new EventSource(`/api/research/${encodeURIComponent(researchId)}/events`);
  state.source = source;
  source.onmessage = (message) => {
    try { handleEvent(JSON.parse(message.data)); }
    catch { showError("분석 이벤트를 읽지 못했습니다."); }
  };
  source.onerror = () => {
    if (source.readyState === EventSource.CLOSED) showError("분석 연결이 종료되었습니다.");
  };
}

function handleEvent(payload) {
  if (!payload || typeof payload !== "object") return;
  if (payload.type === "web.state") {
    handleWebState(payload);
    return;
  }
  if (payload.type === "web.error") {
    showError(payload.message);
    return;
  }
  const event = payload.event;
  if (!event || typeof event !== "object") return;
  switch (event.type) {
    case "turn.started":
      setText(elements.status, event.mode === "plan" ? "계획 작성 중" : "분석 중");
      break;
    case "plan.updated":
      if (state.phase === "approve") renderApprovedPlan(event.steps);
      else renderPlan(event.steps);
      break;
    case "agent.started":
      updateActivity(`agent:${payload.run || event.agent || "unknown"}`, agentLabel(event.agent), "active");
      break;
    case "agent.completed":
      updateActivity(`agent:${payload.run || event.agent || "unknown"}`, agentLabel(event.agent), "done");
      break;
    case "agent.failed":
      updateActivity(`agent:${payload.run || event.agent || "unknown"}`, agentLabel(event.agent), "failed");
      break;
    case "agent.capped":
      updateActivity(`agent:${payload.run || event.agent || "unknown"}`, agentLabel(event.agent), "capped");
      break;
    case "tool.called": {
      const label = toolLabel(event);
      if (typeof event.call === "string") state.toolLabels.set(event.call, label);
      updateActivity(`tool:${event.call || "unknown"}`, label, "active");
      break;
    }
    case "tool.coordination": {
      const label = typeof event.call === "string" ? state.toolLabels.get(event.call) : null;
      const status = typeof event.state === "string" ? event.state : "active";
      updateActivity(`tool:${event.call || "unknown"}`, label || "자료 조회", status, event.attempt);
      break;
    }
    case "tool.completed": {
      const label = typeof event.call === "string" ? state.toolLabels.get(event.call) : null;
      updateActivity(`tool:${event.call || "unknown"}`, label || "자료 조회", "done");
      break;
    }
    case "tool.failed": {
      const label = typeof event.call === "string" ? state.toolLabels.get(event.call) : null;
      updateActivity(`tool:${event.call || "unknown"}`, label || "자료 조회", event.result || "final_failure");
      break;
    }
    case "notice":
      addProgress(noticeLabel(event), event.level !== "error");
      break;
    case "turn.completed":
      break;
    case "turn.failed":
      showError(event.error && event.error.message ? event.error.message : "분석을 완료하지 못했습니다.");
      break;
    case "turn.cancelled":
      setText(elements.status, "중지됨");
      break;
  }
}

function handleWebState(payload) {
  if (payload.state === "running") {
    state.phase = payload.phase;
    state.turnActive = true;
    show(elements.cancel, true);
    setControlsDisabled(true);
    resetAdjudication();
    if (payload.phase === "approve") {
      stage("run");
      elements.progressPlanList.replaceChildren();
      elements.progressList.replaceChildren();
      state.toolLabels.clear();
      state.activityItems.clear();
      resetReportTemplate();
      resetAdjudication();
      show(elements.reportPanel, false);
      show(elements.planPanel, false);
      show(elements.progressPanel, true);
      setText(elements.kicker, "AGENT RESEARCH");
      setText(elements.status, "분석 중");
      setText(elements.title, "승인한 계획을 실행하고 있습니다");
    } else {
      stage("plan");
      elements.planList.replaceChildren();
      elements.progressPlanList.replaceChildren();
      elements.progressList.replaceChildren();
      state.toolLabels.clear();
      state.activityItems.clear();
      resetReportTemplate();
      resetAdjudication();
      show(elements.reportPanel, false);
      show(elements.progressPanel, false);
      show(elements.planPanel, true);
      setText(elements.kicker, "PLAN MODE");
      setText(elements.status, "계획 작성 중");
      setText(elements.title, payload.phase === "revise" ? "조사 계획을 수정하고 있습니다" : "조사 범위를 설계하고 있습니다");
    }
    return;
  }
  state.turnActive = false;
  show(elements.cancel, false);
  if (payload.state === "awaiting_approval") {
    stage("plan");
    elements.progressPlanList.replaceChildren();
    elements.progressList.replaceChildren();
    state.toolLabels.clear();
    state.activityItems.clear();
    resetReportTemplate();
    resetAdjudication();
    show(elements.planPanel, true);
    show(elements.progressPanel, false);
    show(elements.reportPanel, false);
    if (Array.isArray(payload.plan)) renderPlan(payload.plan.map((text) => ({text})));
    setPlanControls(true);
    setText(elements.status, "승인 대기");
    setText(elements.kicker, "PLAN MODE");
    setText(elements.title, "조사 범위를 확인해 주세요");
    elements.revision.focus();
  } else if (payload.state === "adjudication_ready") {
    resetReportTemplate();
    if (Array.isArray(payload.plan_steps)) renderApprovedPlan(payload.plan_steps);
    if (Array.isArray(payload.activity)) renderActivitySnapshot(payload.activity);
    renderAdjudication(payload.adjudication);
    stage("report");
    setPlanControls(false);
    setText(elements.status, "검토 완료");
    setText(elements.kicker, "RESEARCH REVIEW");
    setText(elements.title, "리서치 검토가 완료되었습니다");
    show(elements.planPanel, false);
    show(elements.progressPanel, true);
    show(elements.reportPanel, false);
    show(elements.adjudicationPanel, true);
    elements.adjudicationTitle.focus();
  } else if (payload.state === "ready_for_followup" && payload.report_ready === true) {
    if (payload.report && typeof payload.report === "object") renderReport(payload.report, payload.sources || []);
    if (payload.adjudication && typeof payload.adjudication === "object") state.adjudication = payload.adjudication;
    if (Array.isArray(payload.plan_steps)) renderApprovedPlan(payload.plan_steps);
    if (Array.isArray(payload.activity)) renderActivitySnapshot(payload.activity);
    stage("report");
    setPlanControls(false);
    setText(elements.status, "보고서 준비 완료");
    setText(elements.kicker, "RESEARCH COMPLETE");
    setText(elements.title, state.analysisType === "report" ? "리서치 보고서가 완성되었습니다" : "종합 보고서가 완성되었습니다");
    show(elements.planPanel, false);
    show(elements.progressPanel, true);
    show(elements.adjudicationPanel, false);
    show(elements.reportPanel, true);
    byId("report-title").focus();
  } else if (payload.state === "cancelled" || payload.state === "error") {
    elements.progressPlanList.replaceChildren();
    elements.progressList.replaceChildren();
    state.toolLabels.clear();
    state.activityItems.clear();
    resetReportTemplate();
    resetAdjudication();
    show(elements.planPanel, false);
    show(elements.progressPanel, false);
    show(elements.reportPanel, false);
    setControlsDisabled(true);
    stage(payload.phase === "approve" ? "run" : "plan");
    setText(elements.kicker, payload.state === "cancelled" ? "ANALYSIS STOPPED" : "ANALYSIS ERROR");
    setText(elements.title, payload.state === "cancelled" ? "분석이 중지되었습니다" : "분석을 완료하지 못했습니다");
    setText(elements.status, payload.state === "cancelled" ? "중지됨" : "오류");
  }
}

function renderPlan(steps) {
  elements.planList.replaceChildren();
  if (!Array.isArray(steps)) return;
  steps.forEach((step) => {
    const item = document.createElement("li");
    setText(item, step && step.text);
    elements.planList.append(item);
  });
}

function renderApprovedPlan(steps) {
  elements.progressPlanList.replaceChildren();
  if (!Array.isArray(steps)) return;
  steps.forEach((step) => {
    const item = document.createElement("li");
    const text = document.createElement("span");
    const status = document.createElement("strong");
    const code = step && typeof step.status === "string" ? step.status : "pending";
    setText(text, step && step.text);
    setText(status, PLAN_STATUS_LABELS[code] || "상태 확인되지 않음");
    item.dataset.status = code;
    item.append(text, status);
    elements.progressPlanList.append(item);
  });
}

function activityStatusLabel(status, attempt) {
  if (status === "retry_wait") {
    const retry = Number.isInteger(attempt) && attempt >= 1 && attempt <= 2 ? attempt : 1;
    return `재시도 ${retry}/2`;
  }
  return ACTIVITY_STATUS_LABELS[status] || "상태 확인되지 않음";
}

function updateActivity(key, label, status, attempt) {
  let item = state.activityItems.get(key);
  if (!item) {
    item = document.createElement("li");
    state.activityItems.set(key, item);
    elements.progressList.append(item);
  }
  item.replaceChildren();
  const text = document.createElement("span");
  const stateText = document.createElement("strong");
  setText(text, label);
  setText(stateText, activityStatusLabel(status, attempt));
  item.dataset.status = status;
  item.className = status;
  item.append(text, stateText);
}

function renderActivitySnapshot(activity) {
  if (!Array.isArray(activity)) return;
  elements.progressList.replaceChildren();
  state.activityItems.clear();
  activity.forEach((item) => {
    const event = item && item.event && typeof item.event === "object" ? item.event : {};
    const label = item && item.kind === "agent" ? agentLabel(event.agent) : toolLabel(event);
    let status = item && item.status;
    if (item && item.kind === "tool") {
      if (item.status === "active" && typeof item.coordination_state === "string") {
        status = item.coordination_state;
      } else if (typeof item.terminal_result === "string") {
        status = item.terminal_result === "success" ? "done" : item.terminal_result;
      }
    }
    const attempt = status === "retry_wait" ? (event.attempt || item.attempts) : undefined;
    updateActivity(`${item && item.kind}:${item && item.id}`, label, status, attempt);
  });
}

function addProgress(label, done) {
  const item = document.createElement("li");
  setText(item, label);
  item.classList.toggle("done", done);
  elements.progressList.append(item);
}

function findingText(item) {
  if (item && typeof item.original_text === "string" && item.original_text) return item.original_text;
  if (item && (typeof item.original_label === "string" || typeof item.original_value === "string")) {
    return `${displayValue(item.original_label)}: ${displayValue(item.original_value)}`;
  }
  if (item && typeof item.text === "string") return item.text;
  if (item && (typeof item.label === "string" || typeof item.value === "string")) {
    return `${displayValue(item.label)}: ${displayValue(item.value)}`;
  }
  return UNAVAILABLE_TEXT;
}

function sourceContext(sourceIds, sources = state.adjudication && state.adjudication.sources) {
  const safeSources = Array.isArray(sources) ? sources : [];
  const byIdentifier = new Map(safeSources.map((source) => [source && source.id, source]));
  if (!Array.isArray(sourceIds) || !sourceIds.length) return "연결된 출처 없음";
  return sourceIds.map((identifier) => {
    const source = byIdentifier.get(identifier);
    return source ? `${identifier} · ${sourceText(source)}` : identifier;
  }).join(" / ");
}

function renderAdjudication(adjudication) {
  resetAdjudication();
  if (!adjudication || typeof adjudication !== "object") return;
  const execution = adjudication.plan_execution && typeof adjudication.plan_execution === "object"
    ? adjudication.plan_execution : {};
  const findings = Array.isArray(adjudication.findings) ? adjudication.findings : [];
  const withExecutionStatus = (items, status) => (Array.isArray(items) ? items : []).map((item) => ({...item, execution_status: status}));
  state.adjudication = adjudication;
  state.adjudicationLists = {
    approved: withExecutionStatus(execution.approved_plan, "승인된 계획"),
    completed: withExecutionStatus(execution.completed_steps, "조사 완료"),
    exceptions: [
      ...withExecutionStatus(execution.failed_steps, "조사 실패"),
      ...withExecutionStatus(execution.capped_steps, "조사 제한"),
      ...withExecutionStatus(execution.skipped_steps, "건너뜀")
    ],
    accepted: findings.filter((item) => item && item.disposition === "accepted"),
    rejected: findings.filter((item) => item && item.disposition === "rejected"),
    unverified: findings.filter((item) => item && item.disposition === "unverified")
  };
  elements.adjudicationCards.querySelectorAll("button").forEach((button) => {
    const items = state.adjudicationLists[button.dataset.adjudicationCard] || [];
    setText(button.querySelector("strong"), String(items.length));
    const empty = button.querySelector("small");
    if (empty) setText(empty, items.length ? "항목을 눌러 확인" : "해당 항목 없음");
  });
  elements.generateReport.disabled = false;
  setText(elements.generateReport, state.analysisType === "report" ? "리서치 보고서 생성" : "종합 보고서 생성");
  show(elements.adjudicationPanel, true);
}

function detailRow(list, term, value) {
  const wrapper = document.createElement("div");
  const name = document.createElement("dt");
  const detail = document.createElement("dd");
  setText(name, term);
  setText(detail, value);
  wrapper.append(name, detail);
  list.append(wrapper);
}

function openAdjudicationList(card) {
  const key = card.dataset.adjudicationCard;
  const items = state.adjudicationLists[key] || [];
  const label = card.querySelector("span").textContent || "검토 항목";
  state.lastAdjudicationTrigger = card;
  setText(elements.adjudicationDialogTitle, label);
  elements.adjudicationList.replaceChildren();
  if (!items.length) {
    const empty = document.createElement("li");
    empty.className = "empty-state";
    setText(empty, "해당 항목이 없습니다.");
    elements.adjudicationList.append(empty);
  } else {
    items.forEach((item) => {
      const row = document.createElement("li");
      const text = document.createElement("h3");
      const details = document.createElement("dl");
      const isFinding = ["accepted", "rejected", "unverified"].includes(item.disposition);
      setText(text, isFinding ? findingText(item) : (item.text || item.plan_step || UNAVAILABLE_TEXT));
      detailRow(details, "상태", item.execution_status || ({accepted: "평가 채택", rejected: "평가 거부", unverified: "확인되지 않음"}[item.disposition] || "상태 확인 필요"));
      detailRow(details, "사유", item.reason || "별도 사유 없음");
      detailRow(details, "계획 단계", item.plan_step || item.text || "연결된 계획 단계 없음");
      detailRow(details, "평가 주체/단계", [item.actor, item.stage].filter((value) => typeof value === "string" && value).join(" · ") || "해당 없음");
      detailRow(details, "출처", sourceContext(item.source_ids));
      row.append(text, details);
      elements.adjudicationList.append(row);
    });
  }
  elements.adjudicationDialog.showModal();
  elements.closeAdjudicationDialog.focus();
}

let rejectionPopoverSequence = 0;

function rejectionControl(item, visibleText) {
  const wrapper = document.createElement("span");
  wrapper.className = "rejected-finding";
  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.className = "rejected-trigger";
  trigger.setAttribute("aria-expanded", "false");
  const popover = document.createElement("span");
  const popoverId = `rejection-detail-${++rejectionPopoverSequence}`;
  popover.id = popoverId;
  popover.className = "rejection-popover";
  popover.setAttribute("role", "tooltip");
  trigger.setAttribute("aria-describedby", popoverId);
  setText(trigger, visibleText);
  setText(
    popover,
    `원문: ${findingText(item)}\n거부 사유: ${displayValue(item && item.reason)}\n평가: ${displayValue(item && item.actor)} · ${displayValue(item && item.stage)}\n출처: ${sourceContext(item && item.source_ids, state.sources)}`
  );
  trigger.addEventListener("click", () => {
    const open = !wrapper.classList.contains("open");
    wrapper.classList.toggle("open", open);
    trigger.setAttribute("aria-expanded", String(open));
  });
  trigger.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      wrapper.classList.remove("open");
      trigger.setAttribute("aria-expanded", "false");
      trigger.focus();
    }
  });
  wrapper.append(trigger, popover);
  return wrapper;
}

function reportSection(name, title, items) {
  const section = document.createElement("section");
  section.className = `report-section report-section-${name.replaceAll("_", "-")}`;
  section.dataset.section = name;
  const heading = document.createElement("h3");
  setText(heading, title);
  section.append(heading);
  const visibleItems = Array.isArray(items)
    ? items.filter((item) => item && item.disposition !== "unverified") : [];

  if (name === "key_metrics") {
    const grid = document.createElement("div");
    grid.className = "metric-grid";
    if (!visibleItems.length) {
      const empty = document.createElement("p");
      empty.className = "section-empty";
      setText(empty, "이 섹션에 표시할 채택 또는 거부 항목이 없습니다.");
      grid.append(empty);
    }
    visibleItems.forEach((metric) => {
      const card = document.createElement("article");
      card.className = "metric-card";
      if (metric.disposition === "rejected") {
        card.classList.add("rejected");
        card.append(rejectionControl(metric, findingText(metric)));
      } else {
        const label = document.createElement("p");
        const value = document.createElement("strong");
        setText(label, displayValue(metric.label));
        setText(value, displayValue(metric.value));
        card.append(label, value);
      }
      grid.append(card);
    });
    section.append(grid);
    return section;
  }

  const list = document.createElement("ul");
  list.className = "report-items";
  if (!visibleItems.length) {
    const empty = document.createElement("li");
    empty.className = "section-empty";
    setText(empty, "이 섹션에 표시할 채택 또는 거부 항목이 없습니다.");
    list.append(empty);
  }
  visibleItems.forEach((block) => {
    const item = document.createElement("li");
    if (block.disposition === "rejected") {
      item.className = "rejected";
      item.append(rejectionControl(block, findingText(block)));
    } else {
      setText(item, displayValue(block.text));
    }
    list.append(item);
  });
  section.append(list);
  return section;
}

function sourceText(source) {
  const number = source && Number.isInteger(source.n) && source.n > 0
    ? `[${source.n}]`
    : "[출처 번호 확인할 수 없습니다.]";
  const fields = [
    ["자료", source && source.label],
    ["대상", source && source.subject],
    ["도구", source && source.tool],
    ["원문", source && source.source],
    ["기준일", source && source.asOf]
  ];
  return `${number} ${fields.map(([label, value]) => `${label}: ${displayValue(value)}`).join(" · ")}`;
}

function renderReport(report, sources) {
  resetReportTemplate();
  const format = report && (report.format === "A" || report.format === "C") ? report.format : null;
  if (!format) return;
  const metadata = report && report.metadata && typeof report.metadata === "object" ? report.metadata : {};
  const sections = report && report.sections && typeof report.sections === "object" ? report.sections : {};
  const safeSources = Array.isArray(sources) ? sources : [];

  state.report = report && typeof report === "object" ? report : null;
  state.sources = safeSources;
  elements.reportBody.classList.add(format === "A" ? "template-a" : "template-c");
  elements.reportSummary.dataset.section = format === "C" ? "executive_summary" : "one_line_summary";
  if (format === "A") elements.reportMetadata.dataset.section = "metadata";
  setText(elements.reportEdition, format === "A" ? "EQUITY RESEARCH · FORMAT A" : "COMPREHENSIVE COMPANY REPORT · FORMAT C");
  setText(elements.reportCompany, displayValue(metadata.company));
  setText(elements.reportTicker, displayValue(metadata.ticker));
  setText(elements.reportDate, displayValue(metadata.report_date));
  setText(elements.reportModel, displayValue(metadata.verified_model));

  const summary = report.one_line_summary && typeof report.one_line_summary === "object"
    ? report.one_line_summary : null;
  if (summary && summary.disposition === "accepted") {
    setText(elements.reportSummaryText, displayValue(summary.text));
  } else if (summary && summary.disposition === "rejected") {
    elements.reportSummaryDetail.append(rejectionControl(summary, findingText(summary)));
  }

  if (format === "C") {
    const executiveDetails = reportSection("executive_summary", "핵심 요약", sections.executive_summary);
    executiveDetails.querySelector("h3").remove();
    elements.reportSummaryDetail.append(...executiveDetails.childNodes);
  }

  REPORT_SECTIONS[format].forEach(([name, title]) => {
    if (format === "C" && name === "executive_summary") return;
    elements.reportSections.append(reportSection(name, title, sections[name]));
  });

  const unverified = [
    ...(summary && summary.disposition === "unverified" ? [{...summary, section: "one_line_summary"}] : []),
    ...REPORT_SECTIONS[format].flatMap(([name]) => (
      Array.isArray(sections[name])
        ? sections[name].filter((item) => item && item.disposition === "unverified").map((item) => ({...item, section: name}))
        : []
    ))
  ];
  if (unverified.length) {
    unverified.forEach((finding) => {
      const item = document.createElement("li");
      const claim = document.createElement("strong");
      const details = document.createElement("span");
      setText(claim, findingText(finding));
      setText(
        details,
        `사유: ${displayValue(finding.reason)} · 계획 단계: ${displayValue(finding.plan_step)} · 평가: ${displayValue(finding.actor)} / ${displayValue(finding.stage)} · 출처: ${sourceContext(finding.source_ids, safeSources)}`
      );
      item.append(claim, details);
      elements.unverifiedList.append(item);
    });
    show(elements.reportUnverified, true);
  }

  if (safeSources.length) {
    safeSources.forEach((source) => {
      const item = document.createElement("li");
      setText(item, sourceText(source));
      elements.sourceList.append(item);
    });
  } else {
    const item = document.createElement("li");
    item.className = "unavailable";
    setText(item, EMPTY_SOURCES_TEXT);
    elements.sourceList.append(item);
  }
  elements.pdf.disabled = state.report === null;
}

function setPlanControls(awaitingApproval) {
  elements.approve.disabled = !awaitingApproval;
  elements.revision.disabled = !awaitingApproval;
  elements.revisionForm.querySelector("button[type='submit']").disabled = !awaitingApproval;
  elements.followup.disabled = awaitingApproval;
  elements.followupForm.querySelector("button").disabled = awaitingApproval;
}

function setControlsDisabled(disabled) {
  elements.approve.disabled = disabled;
  elements.revision.disabled = disabled;
  elements.revisionForm.querySelector("button[type='submit']").disabled = disabled;
  elements.followup.disabled = disabled;
  elements.followupForm.querySelector("button").disabled = disabled;
}

async function loadSettings(openWhenMissing = true) {
  const settings = await api("/api/settings");
  updateConnection(elements.tauricStatus, settings.tauric && settings.tauric.configured);
  updateConnection(elements.bedrockStatus, settings.model && settings.model.configured);
  if (settings.pdf) {
    elements.pdfCover.checked = settings.pdf.include_cover !== false;
    elements.pdfScope.checked = settings.pdf.include_approved_scope !== false;
  }
  if (settings.model && settings.model.configured && Array.isArray(settings.model.models)) {
    setVerifiedModels(settings.model.models);
  } else {
    setVerifiedModels([]);
  }
  if (openWhenMissing && (!settings.model || !settings.model.configured)) openSettings();
  return settings;
}

function updateConnection(element, connected) {
  setText(element, connected ? "연결됨 · ••••••••" : "연결 필요");
  element.classList.toggle("connected", Boolean(connected));
}

function setVerifiedModels(models, preferred = null) {
  const verified = Array.isArray(models)
    ? models.filter((model, index) => typeof model === "string" && model && models.indexOf(model) === index)
    : [];
  elements.model.replaceChildren();
  if (verified.length) {
    verified.forEach((model) => {
      const option = document.createElement("option");
      option.value = model;
      setText(option, model);
      elements.model.append(option);
    });
    elements.model.value = verified.includes(preferred) ? preferred : verified[0];
    elements.model.disabled = false;
    return;
  }
  const option = document.createElement("option");
  option.value = "";
  setText(option, "설정에서 모델을 확인해 주세요");
  elements.model.append(option);
  elements.model.disabled = true;
}

function openSettings() {
  if (!elements.settings.open) elements.settings.showModal();
  byId("tauric-key").focus();
}

elements.researchForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError();
  const question = elements.question.value.trim();
  const analysisType = new FormData(elements.researchForm).get("analysis-type");
  if (!question || (analysisType !== "report" && analysisType !== "comprehensive")) return;
  try {
    const result = await api("/api/research", {
      method: "POST",
      body: JSON.stringify({question, model: elements.model.value, analysis_type: analysisType})
    });
    state.researchId = result.research_id;
    beginWorkspace(question, analysisType);
    openEventStream(result.research_id);
  } catch (error) {
    showError(error.message);
    if (error.message.includes("모델")) openSettings();
  }
});

elements.revisionForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const revision = elements.revision.value.trim();
  if (!state.researchId || !revision) return;
  try {
    await api(`/api/research/${encodeURIComponent(state.researchId)}/revise`, {
      method: "POST", body: JSON.stringify({revision})
    });
    elements.revision.value = "";
  } catch (error) { showError(error.message); }
});

elements.approve.addEventListener("click", async () => {
  if (!state.researchId) return;
  try { await api(`/api/research/${encodeURIComponent(state.researchId)}/approve`, {method: "POST"}); }
  catch (error) { showError(error.message); }
});

elements.adjudicationCards.addEventListener("click", (event) => {
  const card = event.target.closest("button[data-adjudication-card]");
  if (card) openAdjudicationList(card);
});

elements.closeAdjudicationDialog.addEventListener("click", () => elements.adjudicationDialog.close());
elements.adjudicationDialog.addEventListener("close", () => {
  if (state.lastAdjudicationTrigger) state.lastAdjudicationTrigger.focus();
});
elements.adjudicationDialog.addEventListener("cancel", () => {
  if (state.lastAdjudicationTrigger) window.setTimeout(() => state.lastAdjudicationTrigger.focus(), 0);
});

elements.generateReport.addEventListener("click", async () => {
  if (!state.researchId || !state.adjudication) return;
  elements.generateReport.disabled = true;
  try {
    await api(`/api/research/${encodeURIComponent(state.researchId)}/generate-report`, {method: "POST"});
  } catch (error) {
    elements.generateReport.disabled = false;
    showError(error.message);
  }
});

elements.followup.addEventListener("input", () => { state.followupEditVersion += 1; });

elements.followupForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const rawQuestion = elements.followup.value;
  const question = rawQuestion.trim();
  const editVersion = state.followupEditVersion;
  const submission = ++state.followupSubmission;
  const reportVersion = state.reportVersion;
  if (!state.researchId || !question) return;
  try {
    await api(`/api/research/${encodeURIComponent(state.researchId)}/follow-up`, {
      method: "POST", body: JSON.stringify({question})
    });
    if (state.reportVersion === reportVersion && state.report !== null) {
      state.turnActive = true;
      elements.planList.replaceChildren();
      elements.progressPlanList.replaceChildren();
  elements.progressList.replaceChildren();
      state.toolLabels.clear();
  state.activityItems.clear();
      resetReportTemplate();
      resetAdjudication();
      show(elements.reportPanel, false);
      show(elements.progressPanel, false);
      show(elements.planPanel, true);
      show(elements.cancel, true);
      setControlsDisabled(true);
      stage("plan");
      setText(elements.status, "계획 작성 중");
      setText(elements.kicker, "PLAN MODE");
      setText(elements.title, "조사 범위를 설계하고 있습니다");
    }
    if (
      state.followupSubmission === submission &&
      state.followupEditVersion === editVersion &&
      elements.followup.value === rawQuestion
    ) elements.followup.value = "";
  } catch (error) { showError(error.message); }
});

elements.pdf.addEventListener("click", () => {
  if (!state.researchId) return;
  window.location.assign(`/api/research/${encodeURIComponent(state.researchId)}/pdf`);
});

elements.cancel.addEventListener("click", async () => {
  if (!state.researchId) return;
  try { await api(`/api/research/${encodeURIComponent(state.researchId)}/cancel`, {method: "POST"}); }
  catch (error) { showError(error.message); }
});

function resetResearch() {
  if (state.source) state.source.close();
  state.source = null;
  state.researchId = null;
  state.turnActive = false;
  show(elements.workspace, false);
  show(elements.researchView, true);
  elements.question.focus();
}

async function cancelActiveResearch() {
  if (!state.researchId || !state.turnActive) return true;
  if (!window.confirm("진행 중인 분석을 취소하고 새 리서치를 시작할까요?")) return false;
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), CANCEL_TIMEOUT_MS);
  try {
    await api(`/api/research/${encodeURIComponent(state.researchId)}/cancel`, {
      method: "POST", signal: controller.signal
    });
    return true;
  } catch (error) {
    showError(error.name === "AbortError" ? "분석 취소 시간이 초과되었습니다." : error.message);
    return false;
  } finally {
    window.clearTimeout(timeout);
  }
}

byId("new-research").addEventListener("click", async () => {
  if (!await cancelActiveResearch()) return;
  resetResearch();
});
byId("open-settings").addEventListener("click", openSettings);

byId("tauric-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = byId("tauric-key");
  const candidate = input.value;
  input.value = "";
  try {
    const settings = await api("/api/settings/tauric", {method: "POST", body: JSON.stringify({candidate})});
    updateConnection(elements.tauricStatus, settings.tauric.configured);
    setText(elements.settingsMessage, "Tauric 연결을 확인했습니다.");
  } catch (error) { setText(elements.settingsMessage, error.message); }
});

byId("pdf-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api("/api/settings/pdf", {
      method: "POST",
      body: JSON.stringify({
        include_cover: elements.pdfCover.checked,
        include_approved_scope: elements.pdfScope.checked
      })
    });
    setText(elements.settingsMessage, "PDF 출력 설정을 저장했습니다.");
  } catch (error) { setText(elements.settingsMessage, error.message); }
});

byId("model-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = byId("model-key");
  const candidate = input.value;
  input.value = "";
  try {
    const settings = await api("/api/settings/model", {
      method: "POST",
      body: JSON.stringify({candidate, base_url: byId("endpoint").value, model: byId("settings-model").value})
    });
    updateConnection(elements.bedrockStatus, settings.model.configured);
    setVerifiedModels(settings.model.models, byId("settings-model").value);
    setText(elements.settingsMessage, "Bedrock 모델 연결을 확인했습니다.");
  } catch (error) { setText(elements.settingsMessage, error.message); }
});

window.addEventListener("beforeunload", () => { if (state.source) state.source.close(); });
loadSettings().catch(() => showError("설정을 불러오지 못했습니다."));
