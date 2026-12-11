// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0
"use strict";

const state = {researchId: null, source: null, phase: null, analysisType: "comprehensive", sources: []};
const byId = (id) => document.getElementById(id);

const elements = {
  researchView: byId("research-view"), workspace: byId("workspace"), researchForm: byId("research-form"),
  question: byId("question"), model: byId("model-select"), title: byId("research-title"),
  kicker: byId("workspace-kicker"), status: byId("status"), planPanel: byId("plan-panel"),
  planList: byId("plan-list"), revisionForm: byId("revision-form"), revision: byId("revision"),
  approve: byId("approve-plan"), progressPanel: byId("progress-panel"), progressList: byId("progress-list"),
  reportPanel: byId("report-panel"), reportTitle: byId("report-title"), reportBody: byId("report-body"),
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
  setText(elements.title, question);
  setText(elements.reportTitle, analysisType === "report" ? "리서치 보고서" : "종합 분석");
  show(elements.researchView, false);
  show(elements.workspace, true);
  show(elements.planPanel, true);
  show(elements.progressPanel, false);
  show(elements.reportPanel, false);
  show(elements.cancel, true);
  clearError();
  elements.planList.replaceChildren();
  elements.progressList.replaceChildren();
  elements.reportBody.replaceChildren();
  elements.sourceList.replaceChildren();
  elements.pdf.disabled = true;
  state.sources = [];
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
      renderPlan(event.steps);
      break;
    case "agent.started":
      addProgress(event.label || event.agent || "에이전트 분석", false);
      break;
    case "agent.completed":
      markLatestProgressDone();
      break;
    case "tool.called":
      addProgress(event.label || event.name || "자료 조회", false);
      break;
    case "tool.completed":
      addProgress(event.summary || "자료 조회 완료", true);
      break;
    case "notice":
      addProgress(event.text || "분석 알림", event.level !== "error");
      break;
    case "turn.completed":
      if (state.phase === "approve") renderReport(event.answer, event.sources || []);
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
    show(elements.cancel, true);
    setControlsDisabled(true);
    if (payload.phase === "approve") {
      stage("run");
      show(elements.planPanel, false);
      show(elements.progressPanel, true);
      setText(elements.kicker, "AGENT RESEARCH");
      setText(elements.title, "승인한 계획을 실행하고 있습니다");
    } else {
      stage("plan");
      show(elements.planPanel, true);
      setText(elements.kicker, "PLAN MODE");
      setText(elements.title, payload.phase === "revise" ? "조사 계획을 수정하고 있습니다" : "조사 범위를 설계하고 있습니다");
    }
    return;
  }
  show(elements.cancel, false);
  setControlsDisabled(false);
  if (payload.state === "awaiting_approval") {
    setText(elements.status, "승인 대기");
    setText(elements.title, "조사 범위를 확인해 주세요");
    elements.revision.focus();
  } else if (payload.state === "ready_for_followup") {
    stage("report");
    setText(elements.status, "분석 완료");
    setText(elements.kicker, "RESEARCH COMPLETE");
    setText(elements.title, "리서치 보고서가 완성되었습니다");
    show(elements.progressPanel, false);
    show(elements.reportPanel, true);
    byId("report-title").focus();
  } else if (payload.state === "cancelled") {
    setText(elements.status, "중지됨");
  } else if (payload.state === "error") {
    setText(elements.status, "오류");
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

function addProgress(label, done) {
  const item = document.createElement("li");
  setText(item, label);
  item.classList.toggle("done", done);
  elements.progressList.append(item);
}

function markLatestProgressDone() {
  const item = elements.progressList.lastElementChild;
  if (item) item.classList.add("done");
}

function numberCitations(answer, sources) {
  const numbers = new Map();
  sources.forEach((source) => {
    if (source && typeof source.id === "string" && Number.isInteger(source.n)) numbers.set(source.id, source.n);
  });
  return answer.replace(/\[\s*(e[1-9]\d*(?:\s*[,;]\s*e[1-9]\d*)*)\s*\]/g, (whole, group) => {
    const cited = [];
    group.split(/[,;]/).forEach((id) => {
      const number = numbers.get(id.trim());
      if (number && !cited.includes(number)) cited.push(number);
    });
    return cited.length ? `[${cited.join(", ")}]` : whole;
  });
}

function renderReport(answer, sources) {
  const safeSources = Array.isArray(sources) ? sources : [];
  state.sources = safeSources;
  elements.pdf.disabled = false;
  setText(elements.reportBody, numberCitations(typeof answer === "string" ? answer : "", safeSources));
  elements.sourceList.replaceChildren();
  safeSources.forEach((source) => {
    const item = document.createElement("li");
    const parts = [source.tool, source.label, source.source, source.asOf].filter((value) => typeof value === "string" && value);
    setText(item, parts.join(" · "));
    if (Number.isInteger(source.n)) item.value = source.n;
    elements.sourceList.append(item);
  });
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
  if (settings.model && settings.model.configured && typeof settings.model.model === "string") {
    setVerifiedModel(settings.model.model);
  } else {
    setVerifiedModel(null);
  }
  if (openWhenMissing && (!settings.model || !settings.model.configured)) openSettings();
  return settings;
}

function updateConnection(element, connected) {
  setText(element, connected ? "연결됨 · ••••••••" : "연결 필요");
  element.classList.toggle("connected", Boolean(connected));
}

function setVerifiedModel(model) {
  elements.model.replaceChildren();
  const option = document.createElement("option");
  if (typeof model === "string" && model) {
    option.value = model;
    setText(option, model);
    elements.model.disabled = false;
  } else {
    option.value = "";
    setText(option, "설정에서 모델을 확인해 주세요");
    elements.model.disabled = true;
  }
  elements.model.append(option);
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

elements.followupForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = elements.followup.value.trim();
  if (!state.researchId || !question) return;
  try {
    await api(`/api/research/${encodeURIComponent(state.researchId)}/follow-up`, {
      method: "POST", body: JSON.stringify({question})
    });
    elements.followup.value = "";
    show(elements.reportPanel, false);
    show(elements.planPanel, true);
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

byId("new-research").addEventListener("click", () => {
  if (state.source) state.source.close();
  state.researchId = null;
  show(elements.workspace, false);
  show(elements.researchView, true);
  elements.question.focus();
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
    setVerifiedModel(settings.model.model);
    setText(elements.settingsMessage, "Bedrock 모델 연결을 확인했습니다.");
  } catch (error) { setText(elements.settingsMessage, error.message); }
});

window.addEventListener("beforeunload", () => { if (state.source) state.source.close(); });
loadSettings().catch(() => showError("설정을 불러오지 못했습니다."));
