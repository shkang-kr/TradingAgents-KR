// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, test } from "bun:test";
import { promises as fs } from "node:fs";
import { hostname, tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  buildQuotaIdentity,
  classifyIdempotency,
  coordinationRoot,
  defaultCoordinationPolicy,
  parseCoordinationPolicy,
  ProviderRequestCoordinator,
  providerRequestCoordinator,
  rateLimitUntil,
  resolveTauricQuotaIdentity,
  saveTauricQuotaMetadata,
  type CoordinationClock,
  type CoordinationEvent,
  type CoordinationPolicy,
  type QuotaIdentity,
} from "../vendor/tradingagents/src/data/coordination/index.js";
import { dataProviders } from "../vendor/tradingagents/src/engine/factory.js";

const temporary: string[] = [];
const identity: QuotaIdentity = { provider: "tauric", opaqueId: "a".repeat(32), scope: "key" };

class FakeClock implements CoordinationClock {
  constructor(public now = 0) {}
  readonly sleeps: number[] = [];
  wallNow = () => this.now;
  monotonicNow = () => this.now;
  async sleep(ms: number, signal?: AbortSignal): Promise<void> {
    if (signal?.aborted) throw new Error("cancelled");
    this.sleeps.push(ms);
    this.now += ms;
    await Promise.resolve();
    if (signal?.aborted) throw new Error("cancelled");
  }
}

class BlockingClock extends FakeClock {
  override sleep(ms: number, signal?: AbortSignal): Promise<void> {
    this.sleeps.push(ms);
    return new Promise((resolve, reject) => {
      const aborted = () => {
        signal?.removeEventListener("abort", aborted);
        reject(new Error("cancelled"));
      };
      signal?.addEventListener("abort", aborted, { once: true });
    });
  }
}

class PausedClock extends FakeClock {
  private released = false;
  private pending: (() => void)[] = [];
  override sleep(ms: number, signal?: AbortSignal): Promise<void> {
    if (this.released) return super.sleep(ms, signal);
    if (ms < 500) {
      this.sleeps.push(ms);
      return Promise.resolve();
    }
    this.sleeps.push(ms);
    return new Promise((resolve, reject) => {
      const aborted = () => reject(new Error("cancelled"));
      signal?.addEventListener("abort", aborted, { once: true });
      this.pending.push(() => {
        signal?.removeEventListener("abort", aborted);
        resolve();
      });
    });
  }
  release(at: number): void {
    this.now = at;
    this.released = true;
    for (const resolve of this.pending.splice(0)) resolve();
  }
}

function policy(overrides: Partial<CoordinationPolicy> = {}): CoordinationPolicy {
  return { ...defaultCoordinationPolicy(), ...overrides };
}

async function temp(): Promise<string> {
  const path = await fs.mkdtemp(join(tmpdir(), "provider-coordinator-"));
  temporary.push(path);
  return path;
}

afterEach(async () => {
  await Promise.all(temporary.splice(0).map((path) => fs.rm(path, { recursive: true, force: true })));
});

function request(
  lane: string,
  extras: Partial<Parameters<ProviderRequestCoordinator["dispatch"]>[0]> = {},
) {
  return {
    method: "GET",
    idempotency: "safe" as const,
    scope: { lane },
    ...extras,
  };
}

async function successfulDispatch(
  coordinator: ProviderRequestCoordinator,
  lane: string,
  at: number[],
  clock: FakeClock,
) {
  return coordinator.dispatch(request(lane), async () => {
    at.push(clock.now);
    return { ok: true as const, value: clock.now };
  });
}

async function waitFor(check: () => boolean | Promise<boolean>, timeoutMs = 2_000): Promise<void> {
  const until = Date.now() + timeoutMs;
  while (!(await check())) {
    if (Date.now() >= until) throw new Error("condition timed out");
    await new Promise((resolve) => setTimeout(resolve, 5));
  }
}

describe("strict sliding-window admission", () => {
  test("keeps the exact 60,001ms boundary, 48-per-window cap, and 1,250ms spacing", async () => {
    const dataDir = await temp();
    const clock = new FakeClock();
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy(),
      runtime: { clock, random: () => 0 },
    });
    const dispatches: number[] = [];
    for (let index = 0; index < 49; index += 1) {
      const outcome = await successfulDispatch(coordinator, `lane-${index % 4}`, dispatches, clock);
      expect(outcome.terminalResult).toBe("success");
    }
    for (let index = 1; index < dispatches.length; index += 1)
      expect(dispatches[index]! - dispatches[index - 1]!).toBeGreaterThanOrEqual(1_250);
    for (const start of dispatches)
      expect(dispatches.filter((at) => at >= start && at < start + 60_000).length).toBeLessThanOrEqual(48);
    expect(dispatches[0]).toBe(0);
    expect(dispatches[48]).toBe(60_001);
  });

  test("includes t=0 at t=60,000 and releases it at t=60,001", async () => {
    const dataDir = await temp();
    const clock = new FakeClock();
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy({ targetRequestsPerMinute: 1, minSpacingMs: 0 }),
      runtime: { clock, random: () => 0 },
    });
    const dispatches: number[] = [];
    await successfulDispatch(coordinator, "first", dispatches, clock);
    clock.now = 60_000;
    await successfulDispatch(coordinator, "second", dispatches, clock);
    expect(dispatches).toEqual([0, 60_001]);
    expect(clock.sleeps).toContain(1);
  });

  test("pins persisted time when the wall clock rolls backward", async () => {
    const dataDir = await temp();
    const clock = new FakeClock(10_000);
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy({ targetRequestsPerMinute: 1, windowMs: 1_000, minSpacingMs: 0 }),
      runtime: { clock, random: () => 0 },
    });
    const dispatches: number[] = [];
    await successfulDispatch(coordinator, "first", dispatches, clock);
    clock.now = 5_000;
    await successfulDispatch(coordinator, "second", dispatches, clock);
    expect(dispatches).toEqual([10_000, 11_001]);
    expect(clock.sleeps.reduce((sum, value) => sum + value, 0)).toBe(6_001);
  });
});

describe("fair sharing and private same-host state", () => {
  test("shares one coordinator in a process", async () => {
    const dataDir = await temp();
    const clock = new FakeClock();
    const options = { dataDir, identity, policy: policy(), runtime: { clock, random: () => 0 } };
    const first = providerRequestCoordinator(options);
    const second = providerRequestCoordinator(options);
    expect(second).toBe(first);
    const dispatches: number[] = [];
    await successfulDispatch(first, "main", dispatches, clock);
    await successfulDispatch(second, "equity", dispatches, clock);
    expect(dispatches).toEqual([0, 1_250]);
  });

  test("round-robins queued all-required lanes without starvation", async () => {
    const dataDir = await temp();
    const clock = new PausedClock();
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy({ targetRequestsPerMinute: 50, minSpacingMs: 0, maxRetries: 0 }),
      runtime: { clock, random: () => 0 },
    });
    await coordinator.dispatch(request("seed"), async () => ({
      ok: false as const,
      status: 429,
      headers: { "Retry-After": "1" },
    }));
    const order: string[] = [];
    const lanes = ["macro", "macro", "macro", "equity", "risk"];
    const running = lanes.map((lane) =>
      coordinator.dispatch(request(lane), async () => {
        order.push(lane);
        return { ok: true as const, value: lane };
      }),
    );
    await waitFor(async () => (await coordinator.store.inspect())?.tickets.length === lanes.length);
    clock.release(1_000);
    await Promise.all(running);
    expect(order).toHaveLength(5);
    expect(order.indexOf("equity")).toBeLessThan(order.lastIndexOf("macro"));
    expect(order.indexOf("risk")).toBeLessThan(order.lastIndexOf("macro"));
  });

  test("coordinates reservations across two child processes", async () => {
    const dataDir = await temp();
    const child = fileURLToPath(new URL("./helpers/provider-request-coordinator-child.ts", import.meta.url));
    const started = Date.now();
    const children = [0, 1].map(() => Bun.spawn([process.execPath, child, dataDir, "success", "1"], {
      stdout: "pipe",
      stderr: "pipe",
    }));
    const outputs = await Promise.all(children.map(async (process) => {
      const stdout = await new Response(process.stdout).text();
      const stderr = await new Response(process.stderr).text();
      expect(await process.exited, stderr).toBe(0);
      return JSON.parse(stdout) as { terminal: string; value: number };
    }));
    expect(outputs.every((item) => item.terminal === "success")).toBe(true);
    expect(Math.abs(outputs[0]!.value - outputs[1]!.value)).toBeGreaterThanOrEqual(950);
    expect(Date.now() - started).toBeGreaterThanOrEqual(950);
  });

  test("propagates provider cooldown across child processes", async () => {
    const dataDir = await temp();
    const child = fileURLToPath(new URL("./helpers/provider-request-coordinator-child.ts", import.meta.url));
    const limited = Bun.spawn([process.execPath, child, dataDir, "rate", "50"], { stdout: "pipe", stderr: "pipe" });
    await new Response(limited.stdout).text();
    expect(await limited.exited).toBe(0);
    const started = Date.now();
    const next = Bun.spawn([process.execPath, child, dataDir, "success", "50"], { stdout: "pipe", stderr: "pipe" });
    const output = JSON.parse(await new Response(next.stdout).text()) as { terminal: string };
    expect(await next.exited).toBe(0);
    expect(output.terminal).toBe("success");
    expect(Date.now() - started).toBeGreaterThanOrEqual(900);
  });

  test("removes a cancelled ticket after cross-process lock contention", async () => {
    const dataDir = await temp();
    const child = fileURLToPath(new URL("./helpers/provider-request-coordinator-child.ts", import.meta.url));
    const childIdentity = await buildQuotaIdentity({
      dataDir,
      provider: "tauric",
      origin: "https://api.tauric.example",
      rawKey: "fixture-child-key-never-print",
    });
    const configured = policy({
      targetRequestsPerMinute: 1,
      windowMs: 1_000,
      minSpacingMs: 0,
      maxRetries: 0,
      requiredMaxWaitMs: 5_000,
      requestTimeoutMs: 50,
    });
    const coordinator = new ProviderRequestCoordinator({ dataDir, identity: childIdentity, policy: configured });
    await coordinator.dispatch(request("seed"), async () => ({ ok: true as const, value: 1 }));

    const abort = new AbortController();
    const waiting = coordinator.dispatch(
      { ...request("cancelled-lane"), scope: { lane: "cancelled-lane", signal: abort.signal } },
      async () => ({ ok: true as const, value: 2 }),
    );
    await waitFor(async () => (await coordinator.store.inspect())?.tickets.length === 1);

    const holder = Bun.spawn([process.execPath, child, dataDir, "hold-lock", "300"], {
      stdout: "pipe",
      stderr: "pipe",
    });
    await waitFor(async () => {
      try {
        return (await fs.readFile(join(dataDir, "coordination-lock-held"), "utf8")).trim() === "ready";
      } catch {
        return false;
      }
    });
    abort.abort();
    const cancelled = await waiting;
    expect(cancelled.terminalResult).toBe("cancelled");
    const stderr = await new Response(holder.stderr).text();
    expect(await holder.exited, stderr).toBe(0);
    expect((await coordinator.store.inspect())?.tickets).toHaveLength(0);

    const next = await coordinator.dispatch(request("next-lane"), async () => ({ ok: true as const, value: 3 }));
    expect(next.terminalResult).toBe("success");
    expect((await coordinator.store.inspect())?.tickets).toHaveLength(0);
  });

  test("recovers dead-process tickets and a stale lock without discarding dispatch history", async () => {
    const dataDir = await temp();
    const clock = new FakeClock(10_000);
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy({ minSpacingMs: 0 }),
      runtime: { clock, random: () => 0 },
    });
    await fs.mkdir(dirname(coordinator.store.statePath), { recursive: true, mode: 0o700 });
    const staleId = "b".repeat(32);
    const state = {
      schema: 1,
      quotaId: identity.opaqueId,
      lastObservedAt: 10_000,
      dispatches: [9_500],
      minNextDispatchAt: 0,
      cooldownUntil: 0,
      tickets: [{
        id: staleId,
        pid: 99_999_999,
        host: hostname(),
        processMarker: "c".repeat(24),
        lane: "d".repeat(32),
        priority: "required",
        enqueuedAt: 9_500,
        deadlineAt: 100_000,
      }],
      processes: [{ pid: 99_999_999, host: hostname(), marker: "c".repeat(24), lastSeenAt: 9_500 }],
      reservations: 1,
    };
    await fs.writeFile(coordinator.store.statePath, JSON.stringify(state), { mode: 0o600 });
    await fs.writeFile(
      coordinator.store.lockPath,
      JSON.stringify({ pid: 99_999_999, host: hostname(), token: "stale-token" }),
      { mode: 0o600 },
    );
    const dispatches: number[] = [];
    const outcome = await successfulDispatch(coordinator, "live", dispatches, clock);
    expect(outcome.terminalResult).toBe("success");
    const recovered = await coordinator.store.inspect();
    expect(recovered?.tickets.some((ticket) => ticket.id === staleId)).toBe(false);
    expect(recovered?.dispatches).toContain(9_500);
    expect(recovered?.dispatches).toContain(10_000);
  });
});

describe("identity and state confidentiality", () => {
  test("uses account hash or local-secret HMAC and leaves owner-only files without sensitive text", async () => {
    const dataDir = await temp();
    const rawKey = "fixture-secret-key-987654321";
    const accountId = "fixture-account-12345";
    const origin = "https://private.example.test";
    const account = await buildQuotaIdentity({ dataDir, provider: "tauric", origin, accountId, rawKey });
    const key = await buildQuotaIdentity({ dataDir, provider: "tauric", origin, rawKey });
    expect(account.scope).toBe("account");
    expect(key.scope).toBe("key");
    expect(account.opaqueId).not.toBe(key.opaqueId);
    await saveTauricQuotaMetadata({
      dataDir,
      origin,
      accountId,
      rawKey,
      serverLimit: 60,
    });
    const matched = await resolveTauricQuotaIdentity({ dataDir, origin, rawKey });
    const changed = await resolveTauricQuotaIdentity({
      dataDir,
      origin,
      rawKey: "different-fixture-secret-123456",
    });
    expect(matched.identity.scope).toBe("account");
    expect(matched.identity.opaqueId).toBe(account.opaqueId);
    expect(matched.serverLimit).toBe(60);
    expect(changed.identity.scope).toBe("key");
    const clock = new FakeClock(Date.now() + 60_001);
    const events: CoordinationEvent[] = [];
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity: account,
      policy: policy(),
      runtime: { clock, random: () => 0 },
    });
    const seeded = await coordinator.store.inspect();
    expect((seeded?.cooldownUntil ?? 0) - (seeded?.lastObservedAt ?? 0)).toBe(60_000);
    await coordinator.dispatch(
      {
        method: "GET",
        path: "/fixture/private-url",
        idempotency: "safe",
        scope: { lane: "fixture question and source content" },
        onState: (event) => events.push(event),
      },
      async () => ({ ok: true as const, value: "not persisted" }),
    );
    const files = await walk(dataDir);
    const persisted = (await Promise.all(files.map((path) => fs.readFile(path, "utf8")))).join("\n");
    const captured = JSON.stringify(events);
    for (const secret of [
      rawKey,
      "different-fixture-secret-123456",
      accountId,
      origin,
      "fixture question",
      "/fixture/private-url",
      "not persisted",
    ])
      expect(`${persisted}\n${captured}`).not.toContain(secret);
    for (const path of files) expect((await fs.stat(path)).mode & 0o077).toBe(0);
    for (const path of await directories(dataDir)) expect((await fs.stat(path)).mode & 0o077).toBe(0);
  });

  test("fails closed on corrupt or unsafe state", async () => {
    const dataDir = await temp();
    const clock = new FakeClock();
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy(),
      runtime: { clock, random: () => 0 },
    });
    await fs.mkdir(dirname(coordinator.store.statePath), { recursive: true, mode: 0o700 });
    await fs.writeFile(coordinator.store.statePath, "{broken", { mode: 0o600 });
    let attempts = 0;
    const corrupt = await coordinator.dispatch(request("corrupt"), async () => {
      attempts += 1;
      return { ok: true as const, value: 1 };
    });
    expect(corrupt.terminalResult).toBe("provider_unavailable");
    expect(attempts).toBe(0);
    await fs.writeFile(coordinator.store.statePath, "{}", { mode: 0o644 });
    const unsafe = await coordinator.dispatch(request("unsafe"), async () => {
      attempts += 1;
      return { ok: true as const, value: 1 };
    });
    expect(unsafe.terminalResult).toBe("provider_unavailable");
    expect(attempts).toBe(0);
  });
});

describe("cooldown, retry, cancellation, and deadlines", () => {
  test("honors delta/date/reset headers and ignores malformed or out-of-range values", () => {
    const now = Date.parse("2026-01-01T00:00:00Z");
    expect(rateLimitUntil({ "Retry-After": "2" }, now)).toBe(now + 2_000);
    expect(rateLimitUntil({ "Retry-After": new Date(now + 3_000).toUTCString() }, now)).toBe(now + 3_000);
    expect(rateLimitUntil({ "RateLimit-Reset": "4" }, now)).toBe(now + 4_000);
    expect(rateLimitUntil({ "X-RateLimit-Reset": String(now / 1_000 + 5) }, now)).toBe(now + 5_000);
    expect(rateLimitUntil({ "Retry-After": "secret", "RateLimit-Reset": "999999999999" }, now)).toBeUndefined();
  });

  for (const retryAfter of ["3600", "86400"] as const) {
    test(`bounds coordination events for a valid ${retryAfter}s Retry-After`, async () => {
      const dataDir = await temp();
      const clock = new FakeClock();
      const coordinator = new ProviderRequestCoordinator({
        dataDir,
        identity,
        policy: policy({
          targetRequestsPerMinute: 50,
          minSpacingMs: 0,
          requiredMaxWaitMs: 100,
          retryMaxElapsedMs: 1_000,
        }),
        runtime: { clock, random: () => 0 },
      });
      const events: CoordinationEvent[] = [];
      const result = await coordinator.dispatch(
        { ...request(`long-${retryAfter}`), onState: (event) => events.push(event) },
        async () => ({
          ok: false as const,
          status: 429,
          headers: { "Retry-After": retryAfter },
        }),
      );
      expect(result.terminalResult).toBe("provider_unavailable");
      expect(result.metrics.attempts).toBe(1);
      expect(events.some((event) => event.state === "waiting_cooldown")).toBe(true);
      expect(events.every((event) => event.waitMs === undefined || event.waitMs <= 100)).toBe(true);
    });
  }

  test("retries only idempotent reads, at most twice, with a fresh slot per attempt", async () => {
    const dataDir = await temp();
    const clock = new FakeClock();
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy({ targetRequestsPerMinute: 50, minSpacingMs: 0 }),
      runtime: { clock, random: () => 0 },
    });
    let attempts = 0;
    const recovered = await coordinator.dispatch(request("retry"), async () => {
      attempts += 1;
      return attempts < 3
        ? { ok: false as const, status: 429, headers: { "Retry-After": "0" } }
        : { ok: true as const, value: "recovered" };
    });
    expect(recovered.terminalResult).toBe("success");
    expect(recovered.metrics.attempts).toBe(3);
    expect((await coordinator.store.inspect())?.dispatches).toHaveLength(3);

    let mutationAttempts = 0;
    const mutation = await coordinator.dispatch(
      { method: "POST", path: "/v1/orders", idempotency: "unsafe", scope: { lane: "mutation" } },
      async () => {
        mutationAttempts += 1;
        return { ok: false as const, status: 429, headers: { "Retry-After": "0" } };
      },
    );
    expect(mutation.terminalResult).toBe("provider_unavailable");
    expect(mutationAttempts).toBe(1);
    expect(classifyIdempotency("POST", "/v1/quotes")).toBe("allowlisted_read_post");
    expect(classifyIdempotency("POST", "/v1/orders")).toBe("unsafe");
  });

  test("cancels a superseded 429 response body before retrying", async () => {
    const dataDir = await temp();
    const clock = new FakeClock();
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy({ targetRequestsPerMinute: 50, minSpacingMs: 0 }),
      runtime: { clock, random: () => 0 },
    });
    let attempts = 0;
    let bodyCancelled = false;
    const outcome = await coordinator.dispatch(request("cancel-body"), async () => {
      attempts += 1;
      if (attempts > 1) return { ok: true as const, value: "recovered" };
      const body = new ReadableStream({
        cancel() {
          bodyCancelled = true;
        },
      });
      return {
        ok: false as const,
        status: 429,
        headers: { "Retry-After": "0" },
        error: new Response(body, { status: 429 }),
      };
    });
    expect(outcome.terminalResult).toBe("success");
    expect(attempts).toBe(2);
    expect(bodyCancelled).toBe(true);
  });

  test("returns provider_unavailable after the final Tauric retry for caller fallback", async () => {
    const dataDir = await temp();
    const clock = new FakeClock();
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy({ targetRequestsPerMinute: 50, minSpacingMs: 0 }),
      runtime: { clock, random: () => 0 },
    });
    let attempts = 0;
    const outcome = await coordinator.dispatch(request("exhausted"), async () => {
      attempts += 1;
      return { ok: false as const, code: "rate_limit_exceeded", headers: { "Retry-After": "0" } };
    });
    expect(outcome.terminalResult).toBe("provider_unavailable");
    expect(attempts).toBe(3);
    expect(outcome.result).toHaveProperty("code", "rate_limit_exceeded");
  });

  test("propagates a 429 cooldown to another local coordinator", async () => {
    const dataDir = await temp();
    const clock = new FakeClock();
    const configured = policy({ targetRequestsPerMinute: 50, minSpacingMs: 0, maxRetries: 0 });
    const first = new ProviderRequestCoordinator({ dataDir, identity, policy: configured, runtime: { clock, random: () => 0 } });
    const second = new ProviderRequestCoordinator({ dataDir, identity, policy: configured, runtime: { clock, random: () => 0 } });
    await first.dispatch(request("first"), async () => ({
      ok: false as const,
      status: 429,
      headers: { "Retry-After": "1" },
    }));
    const at: number[] = [];
    const outcome = await successfulDispatch(second, "second", at, clock);
    expect(outcome.terminalResult).toBe("success");
    expect(at).toEqual([1_000]);
    expect(outcome.metrics.cooldownWaitMs).toBe(1_000);
  });

  for (const waitState of ["quota", "cooldown", "retry"] as const) {
    test(`cleans its ticket when cancelled during ${waitState} wait`, async () => {
      const dataDir = await temp();
      const clock = new BlockingClock();
      const configured = policy({ targetRequestsPerMinute: waitState === "quota" ? 1 : 50, minSpacingMs: 0, maxRetries: 1 });
      const coordinator = new ProviderRequestCoordinator({ dataDir, identity, policy: configured, runtime: { clock, random: () => 0 } });
      if (waitState === "quota")
        await coordinator.dispatch(request("seed"), async () => ({ ok: true as const, value: 1 }));
      else if (waitState === "cooldown")
        await new ProviderRequestCoordinator({
          dataDir,
          identity,
          policy: { ...configured, maxRetries: 0 },
          runtime: { clock, random: () => 0 },
        }).dispatch(request("seed"), async () => ({ ok: false as const, status: 429, headers: { "Retry-After": "1" } }));
      const abort = new AbortController();
      let calls = 0;
      const running = coordinator.dispatch(
        { ...request("cancel"), scope: { lane: "cancel", signal: abort.signal } },
        async () => {
          calls += 1;
          return { ok: false as const, status: 429, headers: { "Retry-After": "1" } };
        },
      );
      await waitFor(() => clock.sleeps.length > 0);
      abort.abort();
      const outcome = await running;
      expect(outcome.terminalResult).toBe("cancelled");
      expect((await coordinator.store.inspect())?.tickets).toHaveLength(0);
      expect(calls).toBe(waitState === "retry" ? 1 : 0);
    });
  }

  test("rechecks cancellation after admission before starting the attempt", async () => {
    const dataDir = await temp();
    const clock = new FakeClock();
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy(),
      runtime: { clock, random: () => 0 },
    });
    const abort = new AbortController();
    const admit = coordinator.store.admit.bind(coordinator.store);
    coordinator.store.admit = async (ticket, configured) => {
      const admission = await admit(ticket, configured);
      abort.abort();
      return admission;
    };
    let attempts = 0;
    const outcome = await coordinator.dispatch(
      { ...request("post-admission-cancel"), scope: { lane: "post-admission-cancel", signal: abort.signal } },
      async () => {
        attempts += 1;
        return { ok: true as const, value: 1 };
      },
    );
    expect(outcome.terminalResult).toBe("cancelled");
    expect(outcome.metrics.attempts).toBe(0);
    expect(attempts).toBe(0);
  });

  test("refuses an attempt without a full request timeout before the deadline", async () => {
    const dataDir = await temp();
    const clock = new FakeClock(1_000);
    const coordinator = new ProviderRequestCoordinator({ dataDir, identity, policy: policy(), runtime: { clock, random: () => 0 } });
    let attempts = 0;
    const outcome = await coordinator.dispatch(
      { ...request("deadline"), scope: { lane: "deadline", deadlineAt: 30_999 } },
      async () => {
        attempts += 1;
        return { ok: true as const, value: 1 };
      },
    );
    expect(outcome.terminalResult).toBe("deadline_exceeded");
    expect(attempts).toBe(0);
  });
});

describe("safe modes and bounded configuration", () => {
  test("uses safe defaults and rejects out-of-range or unknown overrides", () => {
    const defaults = parseCoordinationPolicy(undefined);
    expect(defaults.policy).toMatchObject({
      mode: "enforce",
      targetRequestsPerMinute: 48,
      windowMs: 60_000,
      minSpacingMs: 1_250,
      maxRetries: 2,
      queueCapacity: 256,
      requestTimeoutMs: 30_000,
    });
    const parsed = parseCoordinationPolicy({
      mode: "observe",
      tauric: { targetRequestsPerMinute: 50, windowMs: 1_000, minSpacingMs: 1_001, maxRetries: 4, extra: 1 },
    });
    expect(parsed.policy.mode).toBe("observe");
    expect(parsed.policy.targetRequestsPerMinute).toBe(50);
    expect(parsed.policy.minSpacingMs).toBe(1_000);
    expect(parsed.policy.maxRetries).toBe(2);
    expect(parsed.problems).toHaveLength(3);
    expect(parseCoordinationPolicy(undefined, "off").policy.mode).toBe("off");
  });

  test("bounds queue waiting without blocking an immediately eligible request", async () => {
    const dataDir = await temp();
    const clock = new FakeClock();
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy({ targetRequestsPerMinute: 1, minSpacingMs: 0, requiredMaxWaitMs: 0 }),
      runtime: { clock, random: () => 0 },
    });
    let firstAttempts = 0;
    const first = await coordinator.dispatch(request("immediate"), async () => {
      firstAttempts += 1;
      return { ok: true as const, value: 1 };
    });
    let blockedAttempts = 0;
    const blocked = await coordinator.dispatch(request("blocked"), async () => {
      blockedAttempts += 1;
      return { ok: true as const, value: 2 };
    });
    expect(first.terminalResult).toBe("success");
    expect(firstAttempts).toBe(1);
    expect(blocked.terminalResult).toBe("provider_unavailable");
    expect(blockedAttempts).toBe(0);
    expect(clock.sleeps).toHaveLength(0);
  });

  test("off factory path creates no coordination state requirement", async () => {
    const dataDir = await temp();
    const providers = dataProviders({
      tauricKey: "fixture-secret-key-12345678",
      dataDir,
      dataCoordination: policy({ mode: "off" }),
    });
    expect(providers.tauric).toBeDefined();
    await expect(fs.stat(coordinationRoot(dataDir))).rejects.toHaveProperty("code", "ENOENT");
  });

  test("observe records a 429 without delaying or retrying the upstream request", async () => {
    const dataDir = await temp();
    const clock = new FakeClock();
    const observe = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy({ mode: "observe", targetRequestsPerMinute: 1, minSpacingMs: 1_250 }),
      runtime: { clock, random: () => 0 },
    });
    const events: CoordinationEvent[] = [];
    let attempts = 0;
    const result = await observe.dispatch(
      { ...request("observe-rate"), onState: (event) => events.push(event) },
      async () => {
        attempts += 1;
        return { ok: false as const, status: 429, headers: { "Retry-After": "60" } };
      },
    );
    expect(result.terminalResult).toBe("final_failure");
    expect(result.result).toHaveProperty("status", 429);
    expect(attempts).toBe(1);
    expect(clock.sleeps).toHaveLength(0);
    expect(events.some((event) => event.state === "retry_wait")).toBe(false);
    expect((await observe.store.inspect())?.dispatches).toHaveLength(1);
  });

  test("exposes real enforce waits but suppresses observe-only would-wait events", async () => {
    const observeDir = await temp();
    const observeClock = new FakeClock();
    const observe = new ProviderRequestCoordinator({
      dataDir: observeDir,
      identity,
      policy: policy({ mode: "observe", targetRequestsPerMinute: 1, minSpacingMs: 0 }),
      runtime: { clock: observeClock, random: () => 0 },
    });
    await successfulDispatch(observe, "observe-first", [], observeClock);
    const observeEvents: CoordinationEvent[] = [];
    await observe.dispatch(
      { ...request("observe-second"), onState: (event) => observeEvents.push(event) },
      async () => ({ ok: true as const, value: 2 }),
    );
    expect(observeClock.sleeps).toHaveLength(0);
    expect(observeEvents.some((event) =>
      event.state === "waiting_quota" || event.state === "waiting_cooldown"
    )).toBe(false);
    expect((await observe.store.inspect())?.reservations).toBe(2);
    await observe.dispatch(request("observe-rate-limit"), async () => ({
      ok: false as const,
      status: 429,
      headers: { "Retry-After": "10" },
    }));
    const observeCooldownEvents: CoordinationEvent[] = [];
    await observe.dispatch(
      { ...request("observe-after-rate-limit"), onState: (event) => observeCooldownEvents.push(event) },
      async () => ({ ok: true as const, value: 3 }),
    );
    expect(observeCooldownEvents.some((event) => event.state === "waiting_cooldown")).toBe(false);
    expect((await observe.store.inspect())?.reservations).toBe(4);

    const enforceDir = await temp();
    const enforceClock = new FakeClock();
    const enforce = new ProviderRequestCoordinator({
      dataDir: enforceDir,
      identity,
      policy: policy({ mode: "enforce", targetRequestsPerMinute: 1, minSpacingMs: 0 }),
      runtime: { clock: enforceClock, random: () => 0 },
    });
    await successfulDispatch(enforce, "enforce-first", [], enforceClock);
    const enforceEvents: CoordinationEvent[] = [];
    await enforce.dispatch(
      { ...request("enforce-second"), onState: (event) => enforceEvents.push(event) },
      async () => ({ ok: true as const, value: 2 }),
    );
    expect(enforceClock.sleeps).toContain(60_001);
    expect(enforceEvents.some((event) => event.state === "waiting_quota")).toBe(true);
  });

  test("off is a true kill switch and observe records without pacing", async () => {
    const dataDir = await temp();
    const clock = new FakeClock();
    const off = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy({ mode: "off", targetRequestsPerMinute: 1 }),
      runtime: { clock, random: () => 0 },
    });
    let offAttempts = 0;
    const disabled = await off.dispatch(request("off"), async () => {
      offAttempts += 1;
      return { ok: false as const, status: 429, headers: { "Retry-After": "60" } };
    });
    expect(disabled.terminalResult).toBe("final_failure");
    expect(offAttempts).toBe(1);
    expect(await off.store.inspect()).toBeUndefined();

    const observe = new ProviderRequestCoordinator({
      dataDir,
      identity,
      policy: policy({ mode: "observe", targetRequestsPerMinute: 1, minSpacingMs: 1_250 }),
      runtime: { clock, random: () => 0 },
    });
    const dispatches: number[] = [];
    await successfulDispatch(observe, "one", dispatches, clock);
    await successfulDispatch(observe, "two", dispatches, clock);
    expect(dispatches).toEqual([0, 0]);
    expect((await observe.store.inspect())?.dispatches).toHaveLength(2);
  });
});

async function walk(root: string): Promise<string[]> {
  const output: string[] = [];
  for (const entry of await fs.readdir(root, { withFileTypes: true })) {
    const path = join(root, entry.name);
    if (entry.isDirectory()) output.push(...await walk(path));
    else output.push(path);
  }
  return output;
}

async function directories(root: string): Promise<string[]> {
  const output = [root];
  for (const entry of await fs.readdir(root, { withFileTypes: true })) {
    if (entry.isDirectory()) output.push(...await directories(join(root, entry.name)));
  }
  return output;
}
