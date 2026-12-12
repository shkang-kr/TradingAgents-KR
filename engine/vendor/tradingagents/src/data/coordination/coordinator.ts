// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
// Modified by TradingAgents Web contributors in 2026 to coordinate provider requests privately.

import { createHash } from "node:crypto";
import { resolve } from "node:path";
import { emptyCoordinationMetrics } from "./context.js";
import { rateLimitUntil, retryable } from "./policies.js";
import { CoordinationStateError, SharedCoordinationStore } from "./store.js";
import type {
  AttemptContext,
  AttemptResult,
  CoordinationEvent,
  CoordinationMetrics,
  CoordinationOutcome,
  CoordinationPolicy,
  CoordinationRuntime,
  PhysicalRequest,
  QuotaIdentity,
  TerminalResult,
} from "./types.js";

export type ProviderRequestCoordinatorOptions = {
  dataDir: string;
  identity: QuotaIdentity;
  policy: CoordinationPolicy;
  runtime?: Partial<CoordinationRuntime>;
};

const REGISTRY = new Map<string, ProviderRequestCoordinator>();

/** One process-wide coordinator per private provider/quota identity. */
export function providerRequestCoordinator(
  options: ProviderRequestCoordinatorOptions,
): ProviderRequestCoordinator {
  const key = `${resolve(options.dataDir)}\0${options.identity.provider}\0${options.identity.opaqueId}`;
  const existing = REGISTRY.get(key);
  if (existing) return existing;
  const created = new ProviderRequestCoordinator(options);
  REGISTRY.set(key, created);
  return created;
}

export class ProviderRequestCoordinator {
  readonly store: SharedCoordinationStore;
  readonly policy: CoordinationPolicy;
  private readonly runtime: CoordinationRuntime;

  constructor(options: ProviderRequestCoordinatorOptions) {
    this.policy = { ...options.policy };
    this.runtime = {
      clock: options.runtime?.clock ?? systemClock,
      random: options.runtime?.random ?? Math.random,
    };
    this.store = new SharedCoordinationStore(options.dataDir, options.identity, this.runtime);
  }

  async dispatch<T>(
    request: PhysicalRequest,
    attempt: (context: AttemptContext) => Promise<AttemptResult<T>>,
  ): Promise<CoordinationOutcome<T>> {
    const metrics = emptyCoordinationMetrics();
    if (this.policy.mode === "off") return this.uncoordinated(request, attempt, metrics);

    const priority = request.scope.priority ?? "required";
    const maximumWait =
      priority === "required" ? this.policy.requiredMaxWaitMs : this.policy.optionalMaxWaitMs;
    const startedMonotonic = this.runtime.clock.monotonicNow();
    const callerDeadline = request.scope.deadlineAt ?? Number.MAX_SAFE_INTEGER;
    const waitDeadlineMonotonic = startedMonotonic + maximumWait;
    const ticketDeadline = callerDeadline - this.policy.requestTimeoutMs;
    const lane = opaqueLane(request.scope.lane);
    let attempts = 0;
    let retrying = false;
    let hasWaited = false;
    let lastEvent = "";

    const remainingWait = () => {
      const now = this.runtime.clock.monotonicNow();
      const queueRemaining = waitDeadlineMonotonic - now;
      const retryRemaining = retrying
        ? this.policy.retryMaxElapsedMs - (now - startedMonotonic)
        : Number.POSITIVE_INFINITY;
      return Math.min(queueRemaining, retryRemaining);
    };

    const emit = (event: CoordinationEvent) => {
      const waitMs = event.waitMs === undefined
        ? undefined
        : Math.round(Math.max(0, Math.min(
            event.waitMs,
            Math.max(0, remainingWait()),
            Math.max(this.policy.requiredMaxWaitMs, this.policy.optionalMaxWaitMs),
          )));
      const bounded = waitMs === undefined ? event : { ...event, waitMs };
      const key = `${bounded.state}\0${bounded.attempt}\0${bounded.code ?? ""}`;
      if (key === lastEvent) return;
      lastEvent = key;
      request.onState?.(bounded);
    };
    emit({ state: "queued", attempt: 0 });

    while (true) {
      if (request.scope.signal?.aborted)
        return outcome("cancelled", metrics);
      const terminal = this.deadlineResult(callerDeadline, this.runtime.clock.wallNow());
      if (terminal) return outcome(terminal, metrics);
      if (hasWaited && remainingWait() <= 0) return outcome("provider_unavailable", metrics);
      if (
        retrying &&
        this.runtime.clock.monotonicNow() - startedMonotonic >= this.policy.retryMaxElapsedMs
      )
        return outcome("provider_unavailable", metrics);

      const ticket = this.store.newTicket(lane, priority, ticketDeadline);
      let admitted = false;
      try {
        while (true) {
          if (request.scope.signal?.aborted) return outcome("cancelled", metrics);
          const deadline = this.deadlineResult(callerDeadline, this.runtime.clock.wallNow());
          if (deadline) return outcome(deadline, metrics);
          if (hasWaited && remainingWait() <= 0) return outcome("provider_unavailable", metrics);
          const admission = await this.store.admit(ticket, this.policy);
          if (admission.kind === "deadline") return outcome("deadline_exceeded", metrics);
          if (admission.kind === "queue_full") return outcome("provider_unavailable", metrics);
          if (admission.kind === "reserved") {
            // Observe mode records the reservation and cooldown/window state privately, but does
            // not report a user-facing wait because it never delays this request.
            admitted = true;
            break;
          }
          const state = admission.reason === "cooldown" ? "waiting_cooldown" : "waiting_quota";
          const code =
            admission.reason === "cooldown"
              ? "cooldown"
              : admission.reason === "lock"
                ? "lock_busy"
                : "quota";
          emit({ state, attempt: attempts + 1, waitMs: admission.waitMs, code });
          const maximum = remainingWait();
          if (maximum <= 0) return outcome("provider_unavailable", metrics);
          hasWaited = true;
          const slept = await this.wait(
            admission.reason,
            admission.waitMs,
            maximum,
            request,
            metrics,
            retrying,
          );
          if (!slept) return outcome(request.scope.signal?.aborted ? "cancelled" : "deadline_exceeded", metrics);
        }
      } catch (error) {
        if (error instanceof CoordinationStateError || error instanceof Error)
          return outcome("provider_unavailable", metrics);
        return outcome("provider_unavailable", metrics);
      } finally {
        if (!admitted) await this.store.removeTicket(ticket.id, this.policy).catch(() => {});
      }

      // Admission writes the slot while holding the short shared-state lock. Recheck as close as
      // possible to the physical attempt so a cancellation or deadline does not start network I/O.
      if (request.scope.signal?.aborted) return outcome("cancelled", metrics);
      const admittedDeadline = this.deadlineResult(callerDeadline, this.runtime.clock.wallNow());
      if (admittedDeadline) return outcome(admittedDeadline, metrics);

      attempts += 1;
      metrics.attempts = attempts;
      emit({ state: "in_flight", attempt: attempts });
      let result: AttemptResult<T>;
      try {
        result = await attempt({ attempt: attempts, ...(request.scope.signal ? { signal: request.scope.signal } : {}) });
      } catch (error) {
        result = { ok: false, error };
      }
      if (request.scope.signal?.aborted) return outcome("cancelled", metrics, result);
      if (result.ok) return outcome("success", metrics, result);
      if (!rateLimited(result)) return outcome("final_failure", metrics, result);

      const headerUntil = rateLimitUntil(result.headers, this.runtime.clock.wallNow());
      try {
        while (true) {
          const cooldown = await this.store.applyCooldown(
            this.policy,
            headerUntil,
            Math.floor(clampRandom(this.runtime.random()) * 501),
          );
          if (!cooldown.busy) break;
          const maximum = remainingWait();
          if (maximum <= 0) return outcome("provider_unavailable", metrics, result);
          hasWaited = true;
          const slept = await this.wait("lock", 25, maximum, request, metrics, retrying);
          if (!slept)
            return outcome(request.scope.signal?.aborted ? "cancelled" : "deadline_exceeded", metrics, result);
        }
      } catch {
        return outcome("provider_unavailable", metrics, result);
      }

      if (this.policy.mode !== "enforce") return outcome("final_failure", metrics, result);
      if (!retryable(request.idempotency) || attempts > this.policy.maxRetries)
        return outcome("provider_unavailable", metrics, result);
      if (this.runtime.clock.monotonicNow() - startedMonotonic >= this.policy.retryMaxElapsedMs)
        return outcome("provider_unavailable", metrics, result);
      if (this.runtime.clock.wallNow() + this.policy.requestTimeoutMs > callerDeadline)
        return outcome("deadline_exceeded", metrics, result);
      await cancelSupersededResponse(result);
      retrying = true;
      emit({ state: "retry_wait", attempt: attempts, code: "rate_limited" });
    }
  }

  private async uncoordinated<T>(
    request: PhysicalRequest,
    attempt: (context: AttemptContext) => Promise<AttemptResult<T>>,
    metrics: CoordinationMetrics,
  ): Promise<CoordinationOutcome<T>> {
    metrics.attempts = 1;
    try {
      const result = await attempt({ attempt: 1, ...(request.scope.signal ? { signal: request.scope.signal } : {}) });
      if (request.scope.signal?.aborted) return outcome("cancelled", metrics, result);
      return outcome(result.ok ? "success" : "final_failure", metrics, result);
    } catch (error) {
      return outcome("final_failure", metrics, { ok: false, error });
    }
  }

  private deadlineResult(
    callerDeadline: number,
    nowWall: number,
  ): TerminalResult | undefined {
    if (nowWall + this.policy.requestTimeoutMs > callerDeadline) return "deadline_exceeded";
    return undefined;
  }

  private async wait<T>(
    reason: "quota" | "cooldown" | "queue" | "lock",
    requestedMs: number,
    maximumMs: number,
    request: PhysicalRequest,
    metrics: CoordinationMetrics,
    retrying: boolean,
  ): Promise<boolean> {
    const callerDeadline = request.scope.deadlineAt ?? Number.MAX_SAFE_INTEGER;
    const deadlineWait = Math.max(0, callerDeadline - this.policy.requestTimeoutMs - this.runtime.clock.wallNow());
    const waitMs = Math.min(Math.max(1, requestedMs), deadlineWait, Math.max(0, maximumMs));
    if (waitMs <= 0) return false;
    const before = this.runtime.clock.monotonicNow();
    try {
      await this.runtime.clock.sleep(waitMs, request.scope.signal);
    } catch {
      return false;
    }
    const elapsed = Math.max(0, this.runtime.clock.monotonicNow() - before);
    if (reason === "cooldown") metrics.cooldownWaitMs += elapsed;
    else if (reason === "quota") metrics.quotaWaitMs += elapsed;
    else metrics.queueWaitMs += elapsed;
    if (retrying) metrics.retryWaitMs += elapsed;
    return !request.scope.signal?.aborted;
  }
}

async function cancelSupersededResponse<T>(result: AttemptResult<T>): Promise<void> {
  if (result.ok || !(result.error instanceof Response)) return;
  await result.error.body?.cancel().catch(() => undefined);
}

function rateLimited<T>(result: AttemptResult<T>): boolean {
  return !result.ok &&
    (result.status === 429 || result.code?.trim().toLowerCase() === "rate_limit_exceeded");
}

function opaqueLane(value: string): string {
  return createHash("sha256").update(value).digest("hex").slice(0, 32);
}

function outcome<T>(
  terminalResult: TerminalResult,
  metrics: CoordinationMetrics,
  result?: AttemptResult<T>,
): CoordinationOutcome<T> {
  return { terminalResult, ...(result ? { result } : {}), metrics: { ...metrics } };
}

function clampRandom(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(0.999999, value));
}

const systemClock = {
  wallNow: () => Date.now(),
  monotonicNow: () => performance.now(),
  sleep: (ms: number, signal?: AbortSignal) =>
    new Promise<void>((resolveSleep, reject) => {
      if (signal?.aborted) {
        reject(new Error("cancelled"));
        return;
      }
      const timer = setTimeout(done, ms);
      function done() {
        signal?.removeEventListener("abort", aborted);
        resolveSleep();
      }
      function aborted() {
        clearTimeout(timer);
        signal?.removeEventListener("abort", aborted);
        reject(new Error("cancelled"));
      }
      signal?.addEventListener("abort", aborted, { once: true });
    }),
} satisfies CoordinationRuntime["clock"];
