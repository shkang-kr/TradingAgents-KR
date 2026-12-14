// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0
/** JSONL boundary between the loopback web service and the vendored TradingAgents engine. */

import { createInterface } from "node:readline";
import { homedir, platform } from "node:os";
import { join } from "node:path";
import { mkdir } from "node:fs/promises";
import type { Mode, ModelRoute } from "../vendor/tradingagents/src/contracts/index.js";
import { endpointOf, message } from "../vendor/tradingagents/src/contracts/index.js";
import {
  createEngine,
  deleteSession,
  listSessions,
  modelReplayKey,
  Session,
} from "../vendor/tradingagents/src/engine/index.js";
import {
  readCredentials,
  writeCredentials,
  writeModelCredential,
} from "../vendor/tradingagents/src/config/credentials.js";
import { TauricApplications } from "../vendor/tradingagents/src/data/tauric/applications.js";
import {
  parseCoordinationPolicy,
  providerRequestCoordinator,
  resolveTauricQuotaIdentity,
  saveTauricQuotaMetadata,
} from "../vendor/tradingagents/src/data/coordination/index.js";
import { TAURIC_BASE_URL } from "../vendor/tradingagents/src/data/tauric/transport.js";
import { selfTestEvents, selfTestTurnEvents } from "./protocol.js";
import {
  citedSourceNumbers,
  normalizeModelReport,
  referencedSourceIds,
  ReportCompositionError,
  reportPlainText,
  safeUnicodeText,
} from "./report-contract.js";

type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
type Command = { command: string; requestId?: string; [key: string]: unknown };
const MASK = "••••••••";
const TEST_HARNESS_ARGUMENT = "--test-harness";
const TEST_REPORT_COMPOSITION_FAILURE = "__test_report_composition_failure__";
const TEST_HARNESS = process.argv.length === 3 && process.argv[2] === TEST_HARNESS_ARGUMENT;

function deterministicSelfTest(): boolean {
  return TEST_HARNESS;
}

function appHome(): string {
  const configured = process.env.TRADINGAGENTS_WEB_HOME;
  if (configured) return configured;
  if (platform() === "darwin") return join(homedir(), "Library", "Application Support", "TradingAgents Web");
  if (platform() === "win32") return join(process.env.LOCALAPPDATA ?? homedir(), "TradingAgents Web");
  return join(process.env.XDG_DATA_HOME ?? join(homedir(), ".local", "share"), "tradingagents-web");
}

function credentialsPath(): string {
  return join(appHome(), "credentials.json");
}

function text(value: unknown, field: string): string {
  if (typeof value !== "string" || !value.trim()) throw new Error(`${field} is required`);
  return value.trim();
}

function candidate(value: unknown): string {
  const key = text(value, "candidate");
  if (key.length < 8 || /[\r\n]/.test(key)) throw new Error("candidate is invalid");
  return key;
}

function analysisType(value: unknown): "report" | "comprehensive" {
  if (value === "report" || value === "comprehensive") return value;
  throw new Error("analysisType is invalid");
}

function allowTestEndpoint(url: URL): boolean {
  return TEST_HARNESS &&
    (url.hostname === "127.0.0.1" || url.hostname === "localhost") &&
    url.username === "" && url.password === "" && url.search === "" && url.hash === "";
}

function modelEndpoint(value: unknown): URL {
  const raw = text(value, "baseURL");
  const url = new URL(raw);
  const runtime = /^bedrock-runtime\.[a-z]{2}(?:-[a-z0-9]+)+-[0-9]\.amazonaws\.com$/;
  const mantle = /^bedrock-mantle\.[a-z]{2}(?:-[a-z0-9]+)+-[0-9]\.api\.aws$/;
  const expectedPath = runtime.test(url.hostname)
    ? "/openai/v1"
    : mantle.test(url.hostname)
    ? "/v1"
    : undefined;
  const normalizedPath = url.pathname.endsWith("/") ? url.pathname.slice(0, -1) : url.pathname;
  const canonical = expectedPath === undefined ? undefined : `https://${url.hostname}${normalizedPath}`;
  const isBedrock = url.protocol === "https:" && expectedPath !== undefined &&
    normalizedPath === expectedPath && url.username === "" && url.password === "" &&
    url.port === "" && url.search === "" && url.hash === "" && !url.hostname.endsWith(".") &&
    raw === raw.trim() && (raw === canonical || raw === `${canonical}/`);
  if (!isBedrock && !allowTestEndpoint(url)) throw new Error("unsupported model endpoint");
  if (isBedrock) return new URL(`https://${url.hostname}${normalizedPath}`);
  return url;
}

function tauricBase(value: unknown): string | undefined {
  if (value === undefined) return undefined;
  const url = new URL(text(value, "baseURL"));
  if (!allowTestEndpoint(url)) throw new Error("custom Tauric endpoint is disabled");
  return url.toString();
}

function coordinationPolicy() {
  return parseCoordinationPolicy(undefined, process.env.TRADINGAGENTS_PROVIDER_COORDINATION).policy;
}

function tauricCoordinator(rawKey: string, origin = TAURIC_BASE_URL) {
  const policy = coordinationPolicy();
  if (policy.mode === "off") return undefined;
  const dataDir = appHome();
  return resolveTauricQuotaIdentity({ dataDir, origin, rawKey }).then(({ identity, serverLimit }) =>
    providerRequestCoordinator({
      dataDir,
      identity,
      policy: {
        ...policy,
        targetRequestsPerMinute: serverLimit === undefined
          ? policy.targetRequestsPerMinute
          : Math.min(policy.targetRequestsPerMinute, Math.max(1, Math.floor(serverLimit * 0.8))),
      },
    }),
  );
}

function safeWrite(value: unknown, secrets: readonly string[] = []): void {
  let output = JSON.stringify(value);
  for (const secret of secrets) if (secret) output = output.replaceAll(secret, "[REDACTED]");
  process.stdout.write(`${output}\n`);
}

async function credentialStatus(): Promise<Json> {
  const problems: string[] = [];
  const stored = await readCredentials(credentialsPath(), problems);
  const models = stored.modelProfiles?.map((profile) => profile.model) ??
    (stored.model && stored.modelName ? [stored.modelName] : []);
  return {
    tauric: { configured: Boolean(stored.tauric), mask: stored.tauric ? MASK : null },
    model: {
      configured: models.length > 0,
      mask: models.length > 0 ? MASK : null,
      models,
    },
    safe: problems.length === 0,
  };
}

async function verifyTauric(command: Command): Promise<Json> {
  const secret = candidate(command.candidate);
  if (deterministicSelfTest()) {
    await writeCredentials(credentialsPath(), { tauric: secret });
    return { verified: true, status: await credentialStatus() } as Json;
  }
  const baseUrl = tauricBase(command.baseURL);
  const origin = new URL(baseUrl ?? TAURIC_BASE_URL).origin;
  const coordinator = tauricCoordinator(secret, origin);
  const client = new TauricApplications({
    apiKey: secret,
    application: "tradingagents",
    ...(baseUrl ? { baseUrl } : {}),
    ...(coordinator ? { coordinator } : {}),
  });
  const account = await client.account();
  if (coordinationPolicy().mode !== "off")
    await saveTauricQuotaMetadata({
      dataDir: appHome(),
      origin,
      accountId: account.id,
      rawKey: secret,
      serverLimit: account.rate_limit_per_minute,
    });
  await writeCredentials(credentialsPath(), { tauric: secret });
  return { verified: true, status: await credentialStatus() } as Json;
}

async function verifyModel(command: Command): Promise<Json> {
  const secret = candidate(command.candidate);
  const baseURL = modelEndpoint(command.baseURL);
  const model = text(command.model, "model");
  if (deterministicSelfTest()) {
    await writeModelCredential(credentialsPath(), {
      apiKey: secret,
      endpoint: endpointOf(baseURL.toString()),
      model,
    });
    return { verified: true, status: await credentialStatus() } as Json;
  }
  const response = await fetch(`${baseURL.toString().replace(/\/$/, "")}/responses`, {
    method: "POST",
    headers: { Authorization: `Bearer ${secret}`, "Content-Type": "application/json" },
    body: JSON.stringify({
      model,
      input: [{ role: "user", content: [{ type: "input_text", text: "Reply with OK." }] }],
      max_output_tokens: 16,
      store: false,
    }),
    signal: AbortSignal.timeout(15_000),
  });
  if (!response.ok) throw new Error("model verification failed");
  await response.body?.cancel().catch(() => undefined);
  await writeModelCredential(credentialsPath(), {
    apiKey: secret,
    endpoint: endpointOf(baseURL.toString()),
    model,
  });
  return { verified: true, status: await credentialStatus() } as Json;
}

async function deleteLocalSession(command: Command): Promise<Json> {
  const session = text(command.session, "session");
  const sessions = await listSessions(appHome(), { limit: Number.MAX_SAFE_INTEGER });
  if (!sessions.some((item) => item.id === session)) return { deleted: false };
  await deleteSession(appHome(), session);
  return { deleted: true };
}

async function purgeLocalSessions(): Promise<Json> {
  const sessions = await listSessions(appHome(), { limit: Number.MAX_SAFE_INTEGER });
  for (const session of sessions) await deleteSession(appHome(), session.id);
  return { deleted: sessions.length };
}

async function runTurn(command: Command): Promise<void> {
  const question = text(command.question, "question");
  const modelInput = command.model;
  if (typeof modelInput !== "object" || modelInput === null) throw new Error("model is required");
  const raw = modelInput as Record<string, unknown>;
  const baseURL = modelEndpoint(raw.baseURL).toString();
  const modelName = text(raw.model, "model.model");
  const outputIntent = analysisType(command.analysisType);
  const problems: string[] = [];
  const stored = await readCredentials(credentialsPath(), problems);
  const endpoint = endpointOf(baseURL);
  const verified = stored.modelProfiles?.find(
    (profile) => profile.endpoint === endpoint && profile.model === modelName,
  );
  const legacyKey =
    stored.modelEndpoint === endpoint && stored.modelName === modelName ? stored.model : undefined;
  const modelKey = verified?.apiKey ?? legacyKey;
  if (problems.length || !modelKey) {
    throw new Error("verified model credentials are required");
  }
  if (deterministicSelfTest()) {
    if (command.phase === "approve" && question === TEST_REPORT_COMPOSITION_FAILURE) {
      normalizeModelReport(
        JSON.stringify({ schema_version: 2, format: outputIntent === "report" ? "A" : "C" }),
        outputIntent,
        [],
        { reportDate: "2026-01-02", verifiedModel: modelName },
      );
    }
    for (const event of selfTestTurnEvents(
      question,
      String(command.phase ?? "plan"),
      outputIntent,
      modelName,
    )) {
      safeWrite({ ok: true, requestId: command.requestId ?? null, event }, [modelKey, stored.tauric ?? ""]);
    }
    safeWrite({
      ok: true,
      requestId: command.requestId ?? null,
      session: "019b7e8a-1234-7abc-8def-123456789abc",
      done: true,
    });
    return;
  }
  const model: ModelRoute = {
    provider: "openai-compatible",
    model: modelName,
    baseURL,
    apiKey: modelKey,
    thinking: "none",
    sampling: { thinking: {}, plain: {} },
    api: "responses",
    ...(typeof raw.contextWindow === "number" ? { contextWindow: raw.contextWindow } : {}),
  };
  const home = appHome();
  await mkdir(home, { recursive: true, mode: 0o700 });
  const build = (init: Parameters<Parameters<typeof Session.start>[1]>[0]) =>
    createEngine({
      model,
      version: "1.0.2-web",
      dataDir: home,
      dataCoordination: coordinationPolicy(),
      ...(stored.tauric ? { tauricKey: stored.tauric } : {}),
      secrets: [modelKey, ...(stored.tauric ? [stored.tauric] : [])],
      asks: false,
      outputIntent,
      ...init,
    });
  const report = () => undefined;
  const sessionId = typeof command.session === "string" ? command.session : undefined;
  const session = sessionId
    ? await Session.resume(home, sessionId, modelReplayKey(model), build, report)
    : await Session.start(home, build, report);
  const phase = command.phase;
  const mode: Mode = phase === "plan" || phase === "revise" ? "plan" : "auto";
  const actualQuestion = phase === "approve" ? message("app.runPlan") : question;
  const reportDate = new Date().toISOString().slice(0, 10);
  const turn = session.ask(actualQuestion, { mode });
  const executionEvents: Array<{ type?: unknown; [key: string]: unknown }> = [];
  try {
    for await (const event of turn.events) {
      if (phase === "approve") {
        executionEvents.push({
          ...(event.event as unknown as { type?: unknown; [key: string]: unknown }),
          ...(event.run ? { event_run: event.run } : {}),
        });
      }
      if (phase === "approve" && event.event.type === "turn.completed") {
        const report = normalizeModelReport(
          event.event.answer,
          outputIntent,
          event.event.sources ?? [],
          { reportDate, verifiedModel: modelName },
          executionEvents,
        );
        const sourceNumbers = citedSourceNumbers(report);
        const sourceIds = referencedSourceIds(report);
        const sources = (event.event.sources ?? [])
          .filter((source) => sourceNumbers.has(source.n) || sourceIds.has(source.id))
          .map((source) => Object.fromEntries(
            Object.entries(source).map(([name, value]) => [
              name,
              typeof value === "string" ? safeUnicodeText(value) : value,
            ]),
          ) as typeof source);
        const { sources: _unfilteredSources, ...completed } = event.event;
        safeWrite(
          {
            ok: true,
            requestId: command.requestId ?? null,
            event: {
              ...event,
              event: {
                ...completed,
                answer: reportPlainText(report),
                report,
                ...(sources.length ? { sources } : {}),
              },
            },
          },
          [modelKey, stored.tauric ?? ""],
        );
      } else {
        safeWrite({ ok: true, requestId: command.requestId ?? null, event }, [modelKey, stored.tauric ?? ""]);
      }
    }
    await turn.outcome;
    safeWrite({ ok: true, requestId: command.requestId ?? null, session: session.id, done: true });
  } finally {
    await session.close();
  }
}

async function handle(command: Command): Promise<void> {
  switch (command.command) {
    case "self-test":
      for (const event of selfTestEvents()) safeWrite(event);
      return;
    case "credential-status":
      safeWrite({ ok: true, requestId: command.requestId ?? null, status: await credentialStatus() });
      return;
    case "verify-tauric": {
      const secret = candidate(command.candidate);
      safeWrite({ ok: true, requestId: command.requestId ?? null, result: await verifyTauric(command) }, [secret]);
      return;
    }
    case "verify-model": {
      const secret = candidate(command.candidate);
      safeWrite({ ok: true, requestId: command.requestId ?? null, result: await verifyModel(command) }, [secret]);
      return;
    }
    case "delete-session":
      safeWrite({ ok: true, requestId: command.requestId ?? null, result: await deleteLocalSession(command) });
      return;
    case "purge-sessions":
      safeWrite({ ok: true, requestId: command.requestId ?? null, result: await purgeLocalSessions() });
      return;
    case "turn":
      await runTurn(command);
      return;
    default:
      throw new Error("unknown command");
  }
}

async function main(): Promise<void> {
  if (process.argv.length > 3 ||
    (process.argv[2] !== undefined && process.argv[2] !== "self-test" && process.argv[2] !== TEST_HARNESS_ARGUMENT)) {
    throw new Error("unsupported command-line argument");
  }
  if (process.argv[2] === "self-test") {
    await handle({ command: "self-test" });
    return;
  }
  const lines = createInterface({ input: process.stdin, crlfDelay: Infinity, terminal: false });
  for await (const line of lines) {
    if (!line.trim()) continue;
    let command: Command | undefined;
    try {
      const parsed: unknown = JSON.parse(line);
      if (typeof parsed !== "object" || parsed === null || typeof (parsed as Command).command !== "string") {
        throw new Error("invalid command");
      }
      command = parsed as Command;
      await handle(command);
    } catch (error) {
      if (error instanceof ReportCompositionError) {
        safeWrite({
          ok: false,
          requestId: command?.requestId ?? null,
          error: "request failed",
          reason: "report_schema_mismatch",
          diagnostic: {
            stage: error.stage,
            issueCount: error.issueCount,
            issues: error.issues,
          },
        });
      } else {
        safeWrite({ ok: false, requestId: command?.requestId ?? null, error: "request failed" });
      }
    }
  }
}

await main();
