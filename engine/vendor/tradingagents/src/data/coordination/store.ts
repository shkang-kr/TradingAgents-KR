// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
// Modified by TradingAgents Web contributors in 2026 to coordinate provider requests privately.

import { randomBytes } from "node:crypto";
import { hostname } from "node:os";
import { join } from "node:path";
import { Lock, readPrivate, writePrivate } from "../../store/index.js";
import { coordinationRoot } from "./identity.js";
import type {
  CoordinationPolicy,
  CoordinationRuntime,
  QuotaIdentity,
  SharedProcess,
  SharedQuotaState,
  SharedTicket,
} from "./types.js";

const PROCESS_MARKER = randomBytes(12).toString("hex");
const MAX_DISPATCHES = 2_048;
const MAX_PROCESSES = 256;
const TICKET_CLEANUP_TIMEOUT_MS = 1_000;

export class CoordinationStateError extends Error {
  override readonly name = "CoordinationStateError";
}

export type Admission =
  | { kind: "reserved"; at: number; wouldWait?: "quota" | "cooldown" | "queue"; waitMs?: number }
  | { kind: "wait"; reason: "quota" | "cooldown" | "queue" | "lock"; waitMs: number }
  | { kind: "deadline" }
  | { kind: "queue_full" };

export class SharedCoordinationStore {
  readonly statePath: string;
  readonly lockPath: string;

  constructor(
    dataDir: string,
    readonly identity: QuotaIdentity,
    private readonly runtime: CoordinationRuntime,
  ) {
    if (!/^[a-z0-9_-]{1,40}$/.test(identity.provider) || !/^[a-f0-9]{32}$/.test(identity.opaqueId))
      throw new CoordinationStateError("invalid opaque quota identity");
    const directory = join(coordinationRoot(dataDir), identity.provider);
    this.statePath = join(directory, `${identity.opaqueId}.json`);
    this.lockPath = join(directory, `${identity.opaqueId}.lock`);
  }

  newTicket(lane: string, priority: "required" | "optional", deadlineAt: number): SharedTicket {
    if (!/^[a-f0-9]{32}$/.test(lane)) throw new CoordinationStateError("invalid opaque lane");
    return {
      id: randomBytes(16).toString("hex"),
      pid: process.pid,
      host: hostname(),
      processMarker: PROCESS_MARKER,
      lane,
      priority,
      enqueuedAt: this.runtime.clock.wallNow(),
      deadlineAt,
    };
  }

  async admit(ticket: SharedTicket, policy: CoordinationPolicy): Promise<Admission> {
    const transaction = await this.transaction(policy, (state, now) => {
      touchProcess(state, now);
      cleanState(state, now, policy);
      let own = state.tickets.find((item) => item.id === ticket.id);
      if (!own) {
        if (state.tickets.length >= policy.queueCapacity) return { kind: "queue_full" } as const;
        own = { ...ticket, enqueuedAt: now };
        state.tickets.push(own);
      }
      if (now > own.deadlineAt) {
        state.tickets = state.tickets.filter((item) => item.id !== own?.id);
        return { kind: "deadline" } as const;
      }
      const selected = selectedTicket(state.tickets, state.lastLane);
      const queueWait = selected?.id === own.id ? 0 : 25;
      const cooldownWait = Math.max(0, state.cooldownUntil - now);
      const oldest = state.dispatches[0];
      const windowWait =
        state.dispatches.length >= policy.targetRequestsPerMinute && oldest !== undefined
          ? Math.max(0, oldest + policy.windowMs + 1 - now)
          : 0;
      const spacingWait = Math.max(0, state.minNextDispatchAt - now);
      const quotaWait = Math.max(windowWait, spacingWait);
      const waitMs = Math.max(queueWait, cooldownWait, quotaWait);
      const reason: "queue" | "cooldown" | "quota" =
        queueWait > 0 ? "queue" : cooldownWait > 0 ? "cooldown" : "quota";
      if (policy.mode === "enforce" && waitMs > 0)
        return { kind: "wait", reason, waitMs } as const;
      state.dispatches.push(now);
      if (state.dispatches.length > MAX_DISPATCHES)
        state.dispatches = state.dispatches.slice(-MAX_DISPATCHES);
      state.minNextDispatchAt = Math.max(state.minNextDispatchAt, now + policy.minSpacingMs);
      state.tickets = state.tickets.filter((item) => item.id !== own?.id);
      state.lastLane = own.lane;
      state.reservations += 1;
      return {
        kind: "reserved",
        at: now,
        ...(waitMs > 0 ? { wouldWait: reason, waitMs } : {}),
      } as const;
    });
    if (transaction.busy) return { kind: "wait", reason: "lock", waitMs: lockPoll(this.runtime) };
    return transaction.value;
  }

  async applyCooldown(
    policy: CoordinationPolicy,
    headerUntil: number | undefined,
    jitterMs: number,
  ): Promise<{ busy: true } | { busy: false; until: number }> {
    const transaction = await this.transaction(policy, (state, now) => {
      const oldest = state.dispatches[0];
      const localRelease = Math.max(
        now + policy.windowMs,
        oldest === undefined ? 0 : oldest + policy.windowMs + 1,
      );
      const candidate = headerUntil ?? localRelease;
      if (candidate > state.cooldownUntil)
        state.cooldownUntil = candidate + Math.max(0, Math.min(500, jitterMs));
      return state.cooldownUntil;
    });
    return transaction.busy ? { busy: true } : { busy: false, until: transaction.value };
  }

  async removeTicket(ticketId: string, policy: CoordinationPolicy): Promise<void> {
    const cleanupDeadline = this.runtime.clock.monotonicNow() + TICKET_CLEANUP_TIMEOUT_MS;
    while (true) {
      const transaction = await this.transaction(policy, (state, now) => {
        touchProcess(state, now);
        cleanState(state, now, policy);
        state.tickets = state.tickets.filter((item) => item.id !== ticketId);
      });
      if (!transaction.busy) return;
      const remaining = cleanupDeadline - this.runtime.clock.monotonicNow();
      if (remaining <= 0)
        throw new CoordinationStateError("provider coordination ticket cleanup timed out");
      await this.runtime.clock.sleep(Math.min(lockPoll(this.runtime), remaining));
    }
  }

  async inspect(): Promise<SharedQuotaState | undefined> {
    const text = await readPrivate(this.statePath);
    if (text === undefined) return undefined;
    return parseState(text, this.identity.opaqueId);
  }

  private async transaction<T>(
    policy: CoordinationPolicy,
    change: (state: SharedQuotaState, now: number) => T,
  ): Promise<{ busy: true } | { busy: false; value: T }> {
    const lock = await Lock.acquire(this.lockPath);
    if (!(lock instanceof Lock)) {
      if (lock.stuck) throw new CoordinationStateError("provider coordination lock is stuck");
      return { busy: true };
    }
    try {
      const text = await readPrivate(this.statePath);
      const state = text === undefined ? freshState(this.identity.opaqueId) : parseState(text, this.identity.opaqueId);
      const wall = this.runtime.clock.wallNow();
      const now = Math.max(state.lastObservedAt, wall);
      state.lastObservedAt = now;
      state.dispatches = state.dispatches
        .filter((at) => at >= now - policy.windowMs)
        .slice(-MAX_DISPATCHES);
      const value = change(state, now);
      boundState(state, policy);
      await writePrivate(this.statePath, `${JSON.stringify(state)}\n`);
      return { busy: false, value };
    } finally {
      await lock.release();
    }
  }
}

function freshState(quotaId: string): SharedQuotaState {
  return {
    schema: 1,
    quotaId,
    lastObservedAt: 0,
    dispatches: [],
    minNextDispatchAt: 0,
    cooldownUntil: 0,
    tickets: [],
    processes: [],
    reservations: 0,
  };
}

function touchProcess(state: SharedQuotaState, now: number): void {
  state.processes = state.processes.filter(
    (item) => !(item.pid === process.pid && item.host === hostname() && item.marker !== PROCESS_MARKER),
  );
  const current = state.processes.find(
    (item) => item.pid === process.pid && item.host === hostname() && item.marker === PROCESS_MARKER,
  );
  if (current) current.lastSeenAt = now;
  else
    state.processes.push({
      pid: process.pid,
      host: hostname(),
      marker: PROCESS_MARKER,
      lastSeenAt: now,
    });
}

function cleanState(state: SharedQuotaState, now: number, policy: CoordinationPolicy): void {
  const maximumAge = Math.max(
    policy.requiredMaxWaitMs,
    policy.optionalMaxWaitMs,
    policy.retryMaxElapsedMs,
  ) + policy.requestTimeoutMs;
  const live = new Set<string>();
  state.processes = state.processes.filter((item) => {
    const staleByAge = now - item.lastSeenAt > maximumAge;
    const dead = item.host === hostname() && !pidAlive(item.pid);
    if (staleByAge || dead) return false;
    live.add(processKey(item));
    return true;
  });
  state.tickets = state.tickets.filter(
    (ticket) =>
      ticket.deadlineAt >= now &&
      now - ticket.enqueuedAt <= maximumAge &&
      live.has(processKey({
        pid: ticket.pid,
        host: ticket.host,
        marker: ticket.processMarker,
      })),
  );
}

function selectedTicket(tickets: readonly SharedTicket[], lastLane: string | undefined): SharedTicket | undefined {
  const heads = new Map<string, SharedTicket>();
  for (const ticket of tickets) {
    const current = heads.get(ticket.lane);
    if (!current || compareTicket(ticket, current) < 0) heads.set(ticket.lane, ticket);
  }
  const lanes = [...heads.values()].sort(compareTicket);
  if (!lanes.length) return undefined;
  if (!lastLane) return lanes[0];
  const index = lanes.findIndex((ticket) => ticket.lane === lastLane);
  return lanes[(index + 1) % lanes.length] ?? lanes[0];
}

function compareTicket(left: SharedTicket, right: SharedTicket): number {
  return left.enqueuedAt - right.enqueuedAt || left.id.localeCompare(right.id);
}

function boundState(state: SharedQuotaState, policy: CoordinationPolicy): void {
  if (state.tickets.length > policy.queueCapacity) state.tickets = state.tickets.slice(0, policy.queueCapacity);
  if (state.processes.length > MAX_PROCESSES)
    state.processes = state.processes
      .sort((left, right) => right.lastSeenAt - left.lastSeenAt)
      .slice(0, MAX_PROCESSES);
  if (state.dispatches.length > MAX_DISPATCHES) state.dispatches = state.dispatches.slice(-MAX_DISPATCHES);
}

function parseState(text: string, quotaId: string): SharedQuotaState {
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    throw new CoordinationStateError("provider coordination state is invalid");
  }
  if (
    !isRecord(value) ||
    !hasOnly(value, [
      "schema",
      "quotaId",
      "lastObservedAt",
      "dispatches",
      "minNextDispatchAt",
      "cooldownUntil",
      "tickets",
      "processes",
      "lastLane",
      "reservations",
    ]) ||
    value.schema !== 1 ||
    value.quotaId !== quotaId
  )
    throw new CoordinationStateError("provider coordination state is invalid");
  const dispatches = numberArray(value.dispatches, MAX_DISPATCHES);
  const tickets = ticketArray(value.tickets);
  const processes = processArray(value.processes);
  if (
    !finite(value.lastObservedAt) ||
    !finite(value.minNextDispatchAt) ||
    !finite(value.cooldownUntil) ||
    !Number.isSafeInteger(value.reservations) ||
    (value.lastLane !== undefined && !/^[a-f0-9]{32}$/.test(String(value.lastLane)))
  )
    throw new CoordinationStateError("provider coordination state is invalid");
  return {
    schema: 1,
    quotaId,
    lastObservedAt: value.lastObservedAt as number,
    dispatches,
    minNextDispatchAt: value.minNextDispatchAt as number,
    cooldownUntil: value.cooldownUntil as number,
    tickets,
    processes,
    ...(value.lastLane === undefined ? {} : { lastLane: String(value.lastLane) }),
    reservations: value.reservations as number,
  };
}

function numberArray(value: unknown, maximum: number): number[] {
  if (
    !Array.isArray(value) ||
    value.length > maximum ||
    !value.every(finite) ||
    value.some((item, index) => index > 0 && item < value[index - 1]!)
  )
    throw new CoordinationStateError("provider coordination state is invalid");
  return value as number[];
}

function ticketArray(value: unknown): SharedTicket[] {
  if (!Array.isArray(value) || value.length > 2_048) throw new CoordinationStateError("provider coordination state is invalid");
  return value.map((item) => {
    if (
      !isRecord(item) ||
      !hasOnly(item, [
        "id",
        "pid",
        "host",
        "processMarker",
        "lane",
        "priority",
        "enqueuedAt",
        "deadlineAt",
      ]) ||
      !/^[a-f0-9]{32}$/.test(String(item.id)) ||
      !Number.isSafeInteger(item.pid) ||
      typeof item.host !== "string" ||
      item.host.length > 255 ||
      !/^[a-f0-9]{24}$/.test(String(item.processMarker)) ||
      !/^[a-f0-9]{32}$/.test(String(item.lane)) ||
      (item.priority !== "required" && item.priority !== "optional") ||
      !finite(item.enqueuedAt) ||
      !finite(item.deadlineAt)
    )
      throw new CoordinationStateError("provider coordination state is invalid");
    return {
      id: String(item.id),
      pid: item.pid as number,
      host: item.host,
      processMarker: String(item.processMarker),
      lane: String(item.lane),
      priority: item.priority,
      enqueuedAt: item.enqueuedAt as number,
      deadlineAt: item.deadlineAt as number,
    };
  });
}

function processArray(value: unknown): SharedProcess[] {
  if (!Array.isArray(value) || value.length > MAX_PROCESSES)
    throw new CoordinationStateError("provider coordination state is invalid");
  return value.map((item) => {
    if (
      !isRecord(item) ||
      !hasOnly(item, ["pid", "host", "marker", "lastSeenAt"]) ||
      !Number.isSafeInteger(item.pid) ||
      typeof item.host !== "string" ||
      item.host.length > 255 ||
      !/^[a-f0-9]{24}$/.test(String(item.marker)) ||
      !finite(item.lastSeenAt)
    )
      throw new CoordinationStateError("provider coordination state is invalid");
    return {
      pid: item.pid as number,
      host: item.host,
      marker: String(item.marker),
      lastSeenAt: item.lastSeenAt as number,
    };
  });
}

function processKey(item: Pick<SharedProcess, "pid" | "host" | "marker">): string {
  return `${item.host}\0${item.pid}\0${item.marker}`;
}

function pidAlive(pid: number): boolean {
  if (pid === process.pid) return true;
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    return (error as NodeJS.ErrnoException).code !== "ESRCH";
  }
}

function finite(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function hasOnly(value: Record<string, unknown>, allowed: readonly string[]): boolean {
  const names = new Set(allowed);
  return Object.keys(value).every((name) => names.has(name));
}

function lockPoll(runtime: CoordinationRuntime): number {
  return 25 + Math.floor(Math.max(0, Math.min(0.999999, runtime.random())) * 76);
}
