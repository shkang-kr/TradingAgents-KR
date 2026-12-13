// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, test } from "bun:test";
import { promises as fs } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import {
  emptyCoordinationMetrics,
  providerRequestCoordinator,
  withCoordinationContext,
  type CoordinationContext,
  type CoordinationEvent,
} from "../vendor/tradingagents/src/data/coordination/index.js";
import { DataError } from "../vendor/tradingagents/src/data/errors.js";
import { TauricApplications } from "../vendor/tradingagents/src/data/tauric/applications.js";
import { TauricClient } from "../vendor/tradingagents/src/data/tauric/client.js";

const temporary: string[] = [];
const servers: ReturnType<typeof Bun.serve>[] = [];

const account = {
  pools: [],
  rates: [],
  rate_limit_per_minute: 60,
  resets_at: "2026-01-03T00:00:00Z",
  concurrency: { ai: 1, research: 1 },
  storage: {
    used_bytes: 0,
    allowance_bytes: 0,
    applications: [],
    archive_bytes: 0,
    archive_allowance_bytes: 0,
    archive_applications: [],
  },
  id: "acct_fixture",
  tier: "test",
  tier_display_name: "Test",
  entitlements: [],
};

afterEach(async () => {
  for (const server of servers.splice(0)) server.stop(true);
  await Promise.all(temporary.splice(0).map((path) => fs.rm(path, { recursive: true, force: true })));
});

async function temp(): Promise<string> {
  const path = await fs.mkdtemp(join(tmpdir(), "tauric-integration-"));
  temporary.push(path);
  return path;
}

function fakeServer(handler: (request: Request) => Response | Promise<Response>) {
  const server = Bun.serve({ hostname: "127.0.0.1", port: 0, fetch: handler });
  servers.push(server);
  return `http://127.0.0.1:${server.port}`;
}

function client(dataDir: string, baseUrl: string, overrides: Record<string, number> = {}) {
  const coordinator = providerRequestCoordinator({
    dataDir,
    identity: { provider: "tauric", opaqueId: "e".repeat(32), scope: "account" },
    policy: {
      mode: "enforce",
      targetRequestsPerMinute: overrides.targetRequestsPerMinute ?? 6,
      windowMs: overrides.windowMs ?? 1_000,
      minSpacingMs: overrides.minSpacingMs ?? 100,
      maxRetries: overrides.maxRetries ?? 2,
      requiredMaxWaitMs: 5_000,
      optionalMaxWaitMs: 2_000,
      retryMaxElapsedMs: 5_000,
      queueCapacity: 256,
      requestTimeoutMs: 500,
    },
  });
  return {
    coordinator,
    applications: new TauricApplications({
      apiKey: "fixture-tauric-secret",
      application: "tradingagents",
      baseUrl,
      coordinator,
    }),
    market: new TauricClient({
      apiKey: "fixture-tauric-secret",
      baseUrl,
      coordinator,
    }),
  };
}

describe("Tauric physical request coordination", () => {
  test("paces a parallel Tesla-shaped specialist burst below the fake provider window", async () => {
    const received: number[] = [];
    let limited = 0;
    const baseUrl = fakeServer(() => {
      const now = performance.now();
      while (received.length && received[0]! <= now - 1_000) received.shift();
      if (received.length >= 10) {
        limited += 1;
        return Response.json(
          { error: { code: "rate_limit_exceeded", message: "limited", retry: "later" } },
          { status: 429, headers: { "Retry-After": "0.1" } },
        );
      }
      received.push(now);
      return Response.json(account);
    });
    const dataDir = await temp();
    const { applications } = client(dataDir, baseUrl);
    const events: CoordinationEvent[] = [];
    const specialists = ["main", "equity", "macro", "quant", "risk"];
    await Promise.all(Array.from({ length: 16 }, (_, index) => {
      const metrics = emptyCoordinationMetrics();
      return withCoordinationContext(
        {
          scope: { lane: specialists[index % specialists.length]!, deadlineAt: Date.now() + 6_000 },
          metrics,
          onState: (event) => events.push(event),
        },
        () => applications.account(),
      );
    }));
    expect(limited).toBe(0);
    expect(events.some((event) => event.state === "waiting_quota")).toBe(true);
    expect(events.every((event) => !String(event.code ?? "").includes("failure"))).toBe(true);
  }, 10_000);

  test("retries an allowlisted read after 429 and preserves attempt and wait evidence", async () => {
    let calls = 0;
    const baseUrl = fakeServer(() => {
      calls += 1;
      return calls === 1
        ? Response.json(
            { error: { code: "rate_limit_exceeded", message: "limited", retry: "later" } },
            { status: 429, headers: { "Retry-After": "0.2" } },
          )
        : Response.json(account);
    });
    const dataDir = await temp();
    const { applications } = client(dataDir, baseUrl, { minSpacingMs: 0 });
    const metrics = emptyCoordinationMetrics();
    const events: CoordinationEvent[] = [];
    await withCoordinationContext(
      {
        scope: { lane: "equity", deadlineAt: Date.now() + 4_000 },
        metrics,
        onState: (event) => events.push(event),
      },
      () => applications.account(),
    );
    expect(calls).toBe(2);
    expect(metrics.attempts).toBe(2);
    expect(metrics.cooldownWaitMs).toBeGreaterThan(0);
    expect(events.some((event) => event.state === "retry_wait")).toBe(true);
  });

  test("preserves the worst non-success result across several physical reads", async () => {
    let calls = 0;
    const baseUrl = fakeServer(() => {
      calls += 1;
      return calls === 1
        ? Response.json(
            { error: { code: "rate_limit_exceeded", message: "limited", retry: "later" } },
            { status: 429, headers: { "Retry-After": "0" } },
          )
        : Response.json(account);
    });
    const dataDir = await temp();
    const coordinator = providerRequestCoordinator({
      dataDir,
      identity: { provider: "tauric", opaqueId: "f".repeat(32), scope: "account" },
      policy: {
        mode: "observe",
        targetRequestsPerMinute: 1,
        windowMs: 1_000,
        minSpacingMs: 0,
        maxRetries: 2,
        requiredMaxWaitMs: 5_000,
        optionalMaxWaitMs: 2_000,
        retryMaxElapsedMs: 5_000,
        queueCapacity: 256,
        requestTimeoutMs: 500,
      },
    });
    const applications = new TauricApplications({
      apiKey: "fixture-tauric-secret",
      application: "tradingagents",
      baseUrl,
      coordinator,
    });
    const coordination: CoordinationContext = {
      scope: { lane: "main", deadlineAt: Date.now() + 4_000 },
      metrics: emptyCoordinationMetrics(),
    };
    await withCoordinationContext(coordination, async () => {
      await expect(applications.account()).rejects.toBeInstanceOf(DataError);
      await applications.account();
    });
    expect(calls).toBe(2);
    expect(coordination.terminalResult).toBe("final_failure");
    expect(coordination.metrics.attempts).toBe(2);
  });

  test("retries read-only quotes POST with an identical fresh body", async () => {
    const bodies: string[] = [];
    const baseUrl = fakeServer(async (request) => {
      bodies.push(await request.text());
      return bodies.length === 1
        ? Response.json(
            { error: { code: "rate_limit_exceeded", message: "limited", retry: "later" } },
            { status: 429, headers: { "Retry-After": "0.01" } },
          )
        : Response.json({ object: "list", next_cursor: null, data: [], errors: [] });
    });
    const dataDir = await temp();
    const { market } = client(dataDir, baseUrl, { minSpacingMs: 0 });
    const metrics = emptyCoordinationMetrics();
    const result = await withCoordinationContext(
      { scope: { lane: "main", deadlineAt: Date.now() + 4_000 }, metrics },
      () => market.quotes(["TSLA-US"]),
    );
    expect(result.data).toEqual([]);
    expect(bodies).toHaveLength(2);
    expect(bodies[1]).toBe(bodies[0]);
    expect(JSON.parse(bodies[0]!)).toEqual({ instruments: ["TSLA-US"] });
    expect(metrics.attempts).toBe(2);
  });

  test("does not retry a Tauric mutation after 429", async () => {
    let calls = 0;
    const baseUrl = fakeServer(() => {
      calls += 1;
      return Response.json(
        { error: { code: "rate_limit_exceeded", message: "limited", retry: "later" } },
        { status: 429, headers: { "Retry-After": "0" } },
      );
    });
    const dataDir = await temp();
    const { applications } = client(dataDir, baseUrl, { minSpacingMs: 0 });
    await expect(applications.putSession("fixture-session", { title: "fixture" })).rejects.toBeInstanceOf(DataError);
    expect(calls).toBe(1);
  });

  test("returns the final Tauric rate limit after two retries so existing fallback can succeed", async () => {
    let calls = 0;
    const baseUrl = fakeServer(() => {
      calls += 1;
      return Response.json(
        { error: { code: "rate_limit_exceeded", message: "limited", retry: "later" } },
        { status: 429, headers: { "Retry-After": "0" } },
      );
    });
    const dataDir = await temp();
    const { applications } = client(dataDir, baseUrl, { minSpacingMs: 0 });
    const source = await applications.account().then(
      () => "tauric",
      (error: unknown) => {
        expect(error).toBeInstanceOf(DataError);
        expect((error as DataError).kind).toBe("rate_limited");
        return "yahoo";
      },
    );
    expect(source).toBe("yahoo");
    expect(calls).toBe(3);
  });

  test("cancels a no-context application request while it waits for quota", async () => {
    let calls = 0;
    const baseUrl = fakeServer(() => {
      calls += 1;
      return Response.json(account);
    });
    const dataDir = await temp();
    const { applications, coordinator } = client(dataDir, baseUrl, {
      targetRequestsPerMinute: 1,
      windowMs: 300,
      minSpacingMs: 0,
    });
    await applications.account();

    const controller = new AbortController();
    const started = performance.now();
    const pending = applications.account({ signal: controller.signal }).then(
      () => undefined,
      (error: unknown) => error,
    );
    let registered = false;
    for (let check = 0; check < 50; check += 1) {
      if ((await coordinator.store.inspect())?.tickets.length === 1) {
        registered = true;
        break;
      }
      await Bun.sleep(10);
    }
    expect(registered).toBe(true);

    controller.abort();
    expect(await pending).toBeInstanceOf(DataError);
    expect(performance.now() - started).toBeLessThan(250);
    expect((await coordinator.store.inspect())?.tickets).toHaveLength(0);
    await Bun.sleep(350);
    expect(calls).toBe(1);
  });

  test("preserves the pre-coordinator Tauric 429 mapping when no coordinator is supplied", async () => {
    let calls = 0;
    const baseUrl = fakeServer(() => {
      calls += 1;
      return Response.json(
        { error: { code: "rate_limit_exceeded", message: "limited", retry: "later" } },
        { status: 429, headers: { "Retry-After": "2" } },
      );
    });
    const applications = new TauricApplications({
      apiKey: "fixture-tauric-secret",
      application: "tradingagents",
      baseUrl,
    });
    const error = await applications.account().then(
      () => undefined,
      (cause: unknown) => cause,
    );
    expect(error).toBeInstanceOf(DataError);
    expect((error as DataError).kind).toBe("rate_limited");
    expect((error as DataError).details.retryAfterMs).toBe(2_000);
    expect(calls).toBe(1);
  });

  test("does not route non-Tauric fetches through Tauric coordination", async () => {
    const baseUrl = fakeServer(() => Response.json({ ok: true }));
    const dataDir = await temp();
    const { coordinator } = client(dataDir, baseUrl);
    const response = await fetch(baseUrl);
    expect(response.ok).toBe(true);
    expect(await coordinator.store.inspect()).toBeUndefined();
  });
});
