// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
// Modified by TradingAgents Web contributors in 2026 to coordinate provider requests privately.

export type CoordinationMode = "enforce" | "observe" | "off";
export type RequestPriority = "required" | "optional";
export type RequestPhase = "queued" | "waiting_quota" | "waiting_cooldown" | "in_flight" | "retry_wait";
export type TerminalResult =
  | "success"
  | "cancelled"
  | "deadline_exceeded"
  | "provider_unavailable"
  | "final_failure";
export type RequestIdempotency = "safe" | "allowlisted_read_post" | "unsafe";

export type CoordinationPolicy = {
  mode: CoordinationMode;
  targetRequestsPerMinute: number;
  windowMs: number;
  minSpacingMs: number;
  maxRetries: number;
  requiredMaxWaitMs: number;
  optionalMaxWaitMs: number;
  retryMaxElapsedMs: number;
  queueCapacity: number;
  requestTimeoutMs: number;
};

/** Safe quota identity. It never contains an account id, origin, or API key. */
export type QuotaIdentity = {
  provider: string;
  opaqueId: string;
  scope: "account" | "key" | "anonymous";
  /** HMAC binding only; never the raw key. */
  keyBinding?: string;
};

export type CoordinationScope = {
  /** Opaque fairness lane, normally a hash of run and agent identity. */
  lane: string;
  priority?: RequestPriority;
  signal?: AbortSignal;
  /** Epoch milliseconds. */
  deadlineAt?: number;
};

export type CoordinationEvent = {
  state: RequestPhase;
  attempt: number;
  waitMs?: number;
  code?: "quota" | "cooldown" | "rate_limited" | "lock_busy";
};

export type PhysicalRequest = {
  method: string;
  /** Endpoint path only. It is used for the read-only POST allowlist and is never persisted. */
  path?: string;
  idempotency: RequestIdempotency;
  scope: CoordinationScope;
  onState?: (event: CoordinationEvent) => void;
};

export type HeaderSource =
  | { get(name: string): string | null | undefined }
  | Readonly<Record<string, string | undefined>>;

export type AttemptResult<T> =
  | { ok: true; value: T; status?: number; headers?: HeaderSource }
  | { ok: false; status?: number; code?: string; headers?: HeaderSource; error?: unknown };

export type AttemptContext = {
  attempt: number;
  signal?: AbortSignal;
};

export type CoordinationMetrics = {
  attempts: number;
  queueWaitMs: number;
  quotaWaitMs: number;
  cooldownWaitMs: number;
  retryWaitMs: number;
};

export type CoordinationOutcome<T> = {
  terminalResult: TerminalResult;
  result?: AttemptResult<T>;
  metrics: CoordinationMetrics;
};

export type CoordinationClock = {
  wallNow(): number;
  monotonicNow(): number;
  sleep(ms: number, signal?: AbortSignal): Promise<void>;
};

export type CoordinationRuntime = {
  clock: CoordinationClock;
  random(): number;
};

export type SharedTicket = {
  id: string;
  pid: number;
  host: string;
  processMarker: string;
  lane: string;
  priority: RequestPriority;
  enqueuedAt: number;
  deadlineAt: number;
};

export type SharedProcess = {
  pid: number;
  host: string;
  marker: string;
  lastSeenAt: number;
};

export type SharedQuotaState = {
  schema: 1;
  quotaId: string;
  lastObservedAt: number;
  dispatches: number[];
  minNextDispatchAt: number;
  cooldownUntil: number;
  tickets: SharedTicket[];
  processes: SharedProcess[];
  lastLane?: string;
  reservations: number;
};
