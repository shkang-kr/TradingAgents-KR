// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, test } from "bun:test";
import { promises as fs } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { runAgent } from "../vendor/tradingagents/src/agents/loop.js";
import type { Event, ModelClient } from "../vendor/tradingagents/src/contracts/index.js";
import {
  emptyCoordinationMetrics,
  ProviderRequestCoordinator,
  providerRequestCoordinator,
  withCoordinationContext,
  type CoordinationClock,
  type CoordinationContext,
  type CoordinationEvent,
} from "../vendor/tradingagents/src/data/coordination/index.js";
import { DataError } from "../vendor/tradingagents/src/data/errors.js";
import { PolymarketClient } from "../vendor/tradingagents/src/data/polymarket/client.js";
import { polymarketProvider } from "../vendor/tradingagents/src/data/polymarket/provider.js";
import { route } from "../vendor/tradingagents/src/data/router.js";
import { TauricApplications } from "../vendor/tradingagents/src/data/tauric/applications.js";
import { TauricClient } from "../vendor/tradingagents/src/data/tauric/client.js";
import { tauricProvider } from "../vendor/tradingagents/src/data/tauric/provider.js";
import { type YahooClient, yahooProvider } from "../vendor/tradingagents/src/data/yahoo/provider.js";
import { quoteTool } from "../vendor/tradingagents/src/tools/quote.js";
import { ToolRegistry } from "../vendor/tradingagents/src/tools/registry.js";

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

function toolCallingClient(callId: string): ModelClient {
  return {
    model: "fixture-model",
    stream: async function* (request) {
      if (!request.messages.some((message) => message.role === "tool")) {
        yield {
          type: "tool-call",
          callId,
          name: "quote",
          args: { symbols: ["TSLA-US", "AAPL-US"] },
        };
        yield {
          type: "finish",
          reason: "tool-calls",
          usage: { inputTokens: 1, outputTokens: 1 },
        };
        return;
      }
      yield { type: "text", text: "done" };
      yield { type: "finish", reason: "stop", usage: { inputTokens: 1, outputTokens: 1 } };
    },
  };
}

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
    const clock = new FakeClock();
    const received: number[] = [];
    let physical = 0;
    let limited = 0;
    const baseUrl = fakeServer((request) => {
      physical += 1;
      const now = Number(request.headers.get("x-fixture-clock"));
      while (received.length && received[0]! < now - 60_000) received.shift();
      if (received.length >= 60) {
        limited += 1;
        return Response.json(
          { error: { code: "rate_limit_exceeded", message: "limited", retry: "later" } },
          { status: 429, headers: { "Retry-After": "0" } },
        );
      }
      received.push(now);
      return Response.json({ object: "list", next_cursor: null, data: [], errors: [] });
    });
    const dataDir = await temp();
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity: { provider: "tauric", opaqueId: "1".repeat(32), scope: "account" },
      policy: {
        mode: "enforce",
        targetRequestsPerMinute: 48,
        windowMs: 60_000,
        minSpacingMs: 0,
        maxRetries: 2,
        requiredMaxWaitMs: 120_000,
        optionalMaxWaitMs: 120_000,
        retryMaxElapsedMs: 120_000,
        queueCapacity: 256,
        requestTimeoutMs: 2_000,
      },
      runtime: { clock, random: () => 0 },
    });
    const timedFetch = (async (
      input: Parameters<typeof globalThis.fetch>[0],
      init?: RequestInit,
    ) => {
      const headers = new Headers(init?.headers);
      headers.set("x-fixture-clock", String(clock.now));
      return fetch(input, { ...init, headers });
    }) as unknown as typeof globalThis.fetch;
    const market = new TauricClient({
      apiKey: "fixture-tauric-secret",
      baseUrl,
      coordinator,
      fetch: timedFetch,
    });
    const routed = route({ tauric: tauricProvider(market) });
    const registry = new ToolRegistry([quoteTool(routed.capabilities.quotes)]);
    const events: Event[] = [];
    const specialists = ["main", "Equity", "Macro", "Quant", "Risk"];
    const started = performance.now();
    const outcomes = await Promise.all(specialists.flatMap((specialist) =>
      Array.from({ length: 13 }, (_, index) => {
        const callId = `${specialist}-${index}`;
        return runAgent(
          { name: specialist, system: "fixture", tools: ["quote"], caps: { steps: 2 } },
          "read TSLA",
          {
            client: toolCallingClient(callId),
            registry,
            emit: (event) => events.push(event),
            signal: new AbortController().signal,
            run: specialist,
          },
        );
      }),
    ));
    const elapsedMs = performance.now() - started;
    const completed = events.filter((event) => event.type === "tool.completed");
    const failed = events.filter((event) => event.type === "tool.failed");
    const waits = events.filter((event) =>
      event.type === "tool.coordination" &&
      ["queued", "waiting_quota", "waiting_cooldown", "retry_wait"].includes(event.state)
    );
    expect(outcomes).toHaveLength(65);
    expect(outcomes.every((outcome) => outcome.status === "completed")).toBe(true);
    expect(completed).toHaveLength(65);
    expect(failed).toHaveLength(0);
    expect(waits.length).toBeGreaterThan(0);
    expect(physical).toBe(65);
    expect(received).toHaveLength(17);
    expect(limited).toBe(0);
    expect(clock.now).toBeGreaterThan(60_000);
    expect(elapsedMs).toBeLessThan(10_000);
  }, 15_000);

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
    let tauricCalls = 0;
    const baseUrl = fakeServer(() => {
      tauricCalls += 1;
      return Response.json(
        { error: { code: "rate_limit_exceeded", message: "limited", retry: "later" } },
        { status: 429, headers: { "Retry-After": "0" } },
      );
    });
    const dataDir = await temp();
    const clock = new FakeClock();
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity: { provider: "tauric", opaqueId: "2".repeat(32), scope: "account" },
      policy: {
        mode: "enforce",
        targetRequestsPerMinute: 48,
        windowMs: 60_000,
        minSpacingMs: 0,
        maxRetries: 2,
        requiredMaxWaitMs: 5_000,
        optionalMaxWaitMs: 2_000,
        retryMaxElapsedMs: 5_000,
        queueCapacity: 256,
        requestTimeoutMs: 500,
      },
      runtime: { clock, random: () => 0 },
    });
    const market = new TauricClient({
      apiKey: "fixture-tauric-secret",
      baseUrl,
      coordinator,
    });
    let yahooCalls = 0;
    const yahoo: YahooClient = {
      async quote(symbol) {
        yahooCalls += 1;
        return {
          symbol,
          exchange: "NMS",
          fullExchangeName: "NasdaqGS",
          currency: "USD",
          marketState: "REGULAR",
          regularMarketPrice: 250,
          regularMarketTime: new Date("2026-01-02T20:00:00Z"),
          exchangeTimezoneName: "America/New_York",
        };
      },
      async chart() {
        throw new Error("not used");
      },
    };
    const routed = route({
      tauric: tauricProvider(market),
      yahoo: yahooProvider({ client: yahoo }),
    });
    const events: CoordinationEvent[] = [];
    const result = await withCoordinationContext(
      {
        scope: { lane: "equity", deadlineAt: Date.now() + 5_000 },
        metrics: emptyCoordinationMetrics(),
        onState: (event) => events.push(event),
      },
      () => routed.capabilities.quotes.quote("TSLA-US"),
    );
    expect(tauricCalls).toBe(3);
    expect((await coordinator.store.inspect())?.dispatches).toHaveLength(3);
    expect(yahooCalls).toBe(1);
    expect(result.source).toBe("Yahoo");
    expect(result.after).toEqual(["Tauric"]);
    expect(result.data.price).toBe(250);
    expect(result.notes).toHaveLength(1);
    expect(result.notes[0]).toContain("Tauric");
    expect(result.notes[0]?.toLowerCase()).toContain("limited");
    expect(events.filter((event) => event.state === "in_flight")).toHaveLength(3);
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
    const dataDir = await temp();
    const clock = new FakeClock();
    const coordinationEvents: CoordinationEvent[] = [];
    const coordinator = new ProviderRequestCoordinator({
      dataDir,
      identity: { provider: "tauric", opaqueId: "3".repeat(32), scope: "account" },
      policy: {
        mode: "enforce",
        targetRequestsPerMinute: 48,
        windowMs: 60_000,
        minSpacingMs: 1_250,
        maxRetries: 2,
        requiredMaxWaitMs: 5_000,
        optionalMaxWaitMs: 2_000,
        retryMaxElapsedMs: 5_000,
        queueCapacity: 256,
        requestTimeoutMs: 500,
      },
      runtime: { clock, random: () => 0 },
    });
    let yahooCalls = 0;
    const yahoo: YahooClient = {
      async quote(symbol) {
        yahooCalls += 1;
        return {
          symbol,
          exchange: "NMS",
          fullExchangeName: "NasdaqGS",
          currency: "USD",
          marketState: "REGULAR",
          regularMarketPrice: 260,
          regularMarketTime: new Date("2026-01-02T20:00:00Z"),
          exchangeTimezoneName: "America/New_York",
        };
      },
      async chart() {
        throw new Error("not used");
      },
    };
    let polymarketCalls = 0;
    const polymarketFetch = (async () => {
      polymarketCalls += 1;
      return Response.json({
        events: [{
          slug: "fixture-election",
          markets: [{
            question: "Will the fixture pass?",
            outcomes: '["Yes","No"]',
            outcomePrices: '["0.65","0.35"]',
            volumeNum: 10,
            endDate: "2027-01-01T00:00:00Z",
            closed: false,
            active: true,
            archived: false,
          }],
        }],
        pagination: { hasMore: false },
      });
    }) as unknown as typeof globalThis.fetch;
    const routed = route({
      yahoo: yahooProvider({ client: yahoo }),
      polymarket: polymarketProvider(new PolymarketClient(polymarketFetch)),
    });
    const context: CoordinationContext = {
      scope: { lane: "main", deadlineAt: Date.now() + 5_000 },
      metrics: emptyCoordinationMetrics(),
      onState: (event) => coordinationEvents.push(event),
    };
    const [quote, markets] = await withCoordinationContext(context, () => Promise.all([
      routed.capabilities.quotes.quote("TSLA-US"),
      routed.capabilities.predictionMarkets.search("fixture", new Date("2026-01-02T00:00:00Z")),
    ]));
    expect(quote.source).toBe("Yahoo");
    expect(quote.data.price).toBe(260);
    expect(markets.source).toBe("Polymarket");
    expect(markets.data.open).toHaveLength(1);
    expect(markets.data.open[0]?.outcomes).toEqual([
      { name: "Yes", price: 0.65 },
      { name: "No", price: 0.35 },
    ]);
    expect(yahooCalls).toBe(1);
    expect(polymarketCalls).toBe(1);
    expect(context.metrics.attempts).toBe(0);
    expect(coordinationEvents).toHaveLength(0);
    expect(await coordinator.store.inspect()).toBeUndefined();
  });
});
