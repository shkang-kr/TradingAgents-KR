// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import {
  buildQuotaIdentity,
  defaultCoordinationPolicy,
  ProviderRequestCoordinator,
} from "../../vendor/tradingagents/src/data/coordination/index.js";

const [dataDir, action = "success", targetText = "1"] = process.argv.slice(2);
if (!dataDir) throw new Error("data directory required");

const identity = await buildQuotaIdentity({
  dataDir,
  provider: "tauric",
  origin: "https://api.tauric.example",
  rawKey: "fixture-child-key-never-print",
});
const policy = {
  ...defaultCoordinationPolicy(),
  targetRequestsPerMinute: Number(targetText),
  windowMs: 1_000,
  minSpacingMs: 0,
  maxRetries: 0,
  requiredMaxWaitMs: 5_000,
  requestTimeoutMs: 50,
};
const coordinator = new ProviderRequestCoordinator({ dataDir, identity, policy });
const outcome = await coordinator.dispatch(
  {
    method: "GET",
    idempotency: "safe",
    scope: { lane: `child-${process.pid}`, deadlineAt: Date.now() + 5_000 },
  },
  async () =>
    action === "rate"
      ? { ok: false as const, status: 429, headers: { "Retry-After": "1" } }
      : { ok: true as const, value: Date.now() },
);
const value = outcome.result?.ok ? outcome.result.value : undefined;
process.stdout.write(`${JSON.stringify({ terminal: outcome.terminalResult, value })}\n`);
