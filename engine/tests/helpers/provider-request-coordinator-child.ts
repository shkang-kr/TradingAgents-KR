// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import { promises as fs } from "node:fs";
import { join } from "node:path";
import {
  buildQuotaIdentity,
  defaultCoordinationPolicy,
  ProviderRequestCoordinator,
} from "../../vendor/tradingagents/src/data/coordination/index.js";
import { Lock } from "../../vendor/tradingagents/src/store/index.js";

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

if (action === "hold-lock") {
  const lock = await Lock.acquire(coordinator.store.lockPath);
  if (!(lock instanceof Lock)) throw new Error("coordination lock unavailable");
  await fs.writeFile(join(dataDir, "coordination-lock-held"), "ready\n", { mode: 0o600 });
  await new Promise((resolve) => setTimeout(resolve, Number(targetText)));
  await lock.release();
  process.stdout.write("{\"released\":true}\n");
} else {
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
}
