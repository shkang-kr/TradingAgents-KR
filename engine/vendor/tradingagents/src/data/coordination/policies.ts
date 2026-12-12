// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
// Modified by TradingAgents Web contributors in 2026 to coordinate provider requests privately.

import { PROVIDER_COORDINATION } from "../../contracts/limits.js";
import type {
  CoordinationMode,
  CoordinationPolicy,
  HeaderSource,
  RequestIdempotency,
} from "./types.js";

export const COORDINATION_MODES = ["enforce", "observe", "off"] as const;

export type CoordinationSettings = {
  mode: CoordinationMode;
  tauric: Omit<CoordinationPolicy, "mode" | "requestTimeoutMs">;
};

export type ParsedCoordination = {
  policy: CoordinationPolicy;
  problems: string[];
};

const DEFAULT_POLICY: CoordinationPolicy = {
  mode: "enforce",
  targetRequestsPerMinute: PROVIDER_COORDINATION.target.default,
  windowMs: PROVIDER_COORDINATION.windowMs.default,
  minSpacingMs: PROVIDER_COORDINATION.spacingMs.default,
  maxRetries: PROVIDER_COORDINATION.retries.default,
  requiredMaxWaitMs: PROVIDER_COORDINATION.requiredWaitMs.default,
  optionalMaxWaitMs: PROVIDER_COORDINATION.optionalWaitMs.default,
  retryMaxElapsedMs: PROVIDER_COORDINATION.retryElapsedMs.default,
  queueCapacity: PROVIDER_COORDINATION.queue.default,
  requestTimeoutMs: PROVIDER_COORDINATION.requestTimeoutMs,
};

export function defaultCoordinationPolicy(): CoordinationPolicy {
  return { ...DEFAULT_POLICY };
}

/** Parse bounded config without ever echoing an invalid value into a problem. */
export function parseCoordinationPolicy(
  input: unknown,
  modeOverride?: string,
): ParsedCoordination {
  const problems: string[] = [];
  const policy = defaultCoordinationPolicy();
  if (isRecord(input)) {
    for (const name of Object.keys(input)) {
      if (name !== "mode" && name !== "tauric") problems.push(`invalid dataCoordination.${name}`);
    }
    if (input.mode !== undefined) policy.mode = mode(input.mode, "dataCoordination.mode", problems);
    if (input.tauric !== undefined) {
      if (!isRecord(input.tauric)) problems.push("invalid dataCoordination.tauric");
      else parseTauric(input.tauric, policy, problems);
    }
  } else if (input !== undefined) problems.push("invalid dataCoordination");
  if (modeOverride !== undefined) policy.mode = mode(modeOverride, "TRADINGAGENTS_PROVIDER_COORDINATION", problems);
  if (policy.minSpacingMs > policy.windowMs) {
    problems.push("invalid dataCoordination.tauric.minSpacingMs");
    policy.minSpacingMs = Math.min(DEFAULT_POLICY.minSpacingMs, policy.windowMs);
  }
  return { policy, problems };
}

function parseTauric(
  input: Record<string, unknown>,
  policy: CoordinationPolicy,
  problems: string[],
): void {
  const fields: Record<
    string,
    { target: keyof CoordinationPolicy; min: number; max: number; fallback: number }
  > = {
    targetRequestsPerMinute: {
      target: "targetRequestsPerMinute",
      min: PROVIDER_COORDINATION.target.min,
      max: PROVIDER_COORDINATION.target.max,
      fallback: DEFAULT_POLICY.targetRequestsPerMinute,
    },
    windowMs: {
      target: "windowMs",
      min: PROVIDER_COORDINATION.windowMs.min,
      max: PROVIDER_COORDINATION.windowMs.max,
      fallback: DEFAULT_POLICY.windowMs,
    },
    minSpacingMs: {
      target: "minSpacingMs",
      min: PROVIDER_COORDINATION.spacingMs.min,
      max: PROVIDER_COORDINATION.spacingMs.max,
      fallback: DEFAULT_POLICY.minSpacingMs,
    },
    maxRetries: {
      target: "maxRetries",
      min: PROVIDER_COORDINATION.retries.min,
      max: PROVIDER_COORDINATION.retries.max,
      fallback: DEFAULT_POLICY.maxRetries,
    },
    requiredMaxWaitMs: {
      target: "requiredMaxWaitMs",
      min: PROVIDER_COORDINATION.waitMs.min,
      max: PROVIDER_COORDINATION.waitMs.max,
      fallback: DEFAULT_POLICY.requiredMaxWaitMs,
    },
    optionalMaxWaitMs: {
      target: "optionalMaxWaitMs",
      min: PROVIDER_COORDINATION.waitMs.min,
      max: PROVIDER_COORDINATION.waitMs.max,
      fallback: DEFAULT_POLICY.optionalMaxWaitMs,
    },
    retryMaxElapsedMs: {
      target: "retryMaxElapsedMs",
      min: PROVIDER_COORDINATION.retryElapsedMs.min,
      max: PROVIDER_COORDINATION.retryElapsedMs.max,
      fallback: DEFAULT_POLICY.retryMaxElapsedMs,
    },
    queueCapacity: {
      target: "queueCapacity",
      min: PROVIDER_COORDINATION.queue.min,
      max: PROVIDER_COORDINATION.queue.max,
      fallback: DEFAULT_POLICY.queueCapacity,
    },
  };
  for (const name of Object.keys(input)) {
    const field = fields[name];
    if (!field) {
      problems.push(`invalid dataCoordination.tauric.${name}`);
      continue;
    }
    const value = input[name];
    if (!Number.isInteger(value) || (value as number) < field.min || (value as number) > field.max) {
      problems.push(`invalid dataCoordination.tauric.${name}`);
      (policy as unknown as Record<string, number>)[field.target] = field.fallback;
      continue;
    }
    (policy as unknown as Record<string, number>)[field.target] = value as number;
  }
}

function mode(value: unknown, field: string, problems: string[]): CoordinationMode {
  if (typeof value === "string" && (COORDINATION_MODES as readonly string[]).includes(value))
    return value as CoordinationMode;
  problems.push(`invalid ${field}`);
  return "enforce";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** GET/HEAD and only Tauric's explicitly read-only quotes POST may be retried. */
export function classifyIdempotency(method: string, path?: string): RequestIdempotency {
  const normalized = method.trim().toUpperCase();
  if (normalized === "GET" || normalized === "HEAD") return "safe";
  if (normalized === "POST" && path === "/v1/quotes") return "allowlisted_read_post";
  return "unsafe";
}

export function retryable(idempotency: RequestIdempotency): boolean {
  return idempotency === "safe" || idempotency === "allowlisted_read_post";
}

export function headerValue(headers: HeaderSource | undefined, name: string): string | undefined {
  if (!headers) return undefined;
  if ("get" in headers && typeof headers.get === "function") return headers.get(name) ?? undefined;
  const wanted = name.toLowerCase();
  for (const [key, value] of Object.entries(headers)) if (key.toLowerCase() === wanted) return value;
  return undefined;
}

/** Valid delay from Retry-After (delta/date) or allowlisted minute reset headers. */
export function rateLimitUntil(headers: HeaderSource | undefined, now: number): number | undefined {
  const values: number[] = [];
  const retryAfter = headerValue(headers, "Retry-After");
  if (retryAfter !== undefined) {
    const seconds = numericSeconds(retryAfter, 86_400);
    if (seconds !== undefined) values.push(now + seconds * 1_000);
    else {
      const date = Date.parse(retryAfter);
      if (Number.isFinite(date) && date >= now && date - now <= 86_400_000) values.push(date);
    }
  }
  for (const name of ["RateLimit-Reset", "X-RateLimit-Reset"]) {
    const raw = headerValue(headers, name);
    if (raw === undefined) continue;
    const numeric = Number(raw.trim());
    if (!Number.isFinite(numeric) || numeric < 0 || !Number.isInteger(numeric)) continue;
    const candidate = numeric > 1_000_000_000 ? numeric * 1_000 : now + numeric * 1_000;
    if (candidate >= now && candidate - now <= 3_600_000) values.push(candidate);
  }
  return values.length ? Math.max(...values) : undefined;
}

function numericSeconds(raw: string, max: number): number | undefined {
  const text = raw.trim();
  if (!/^\d+(?:\.\d+)?$/.test(text)) return undefined;
  const value = Number(text);
  return Number.isFinite(value) && value >= 0 && value <= max ? value : undefined;
}
