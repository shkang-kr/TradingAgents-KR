// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import { AsyncLocalStorage } from "node:async_hooks";
import type {
  CoordinationEvent,
  CoordinationMetrics,
  CoordinationScope,
  TerminalResult,
} from "./types.js";

export type CoordinationContext = {
  scope: CoordinationScope;
  metrics: CoordinationMetrics;
  terminalResult?: TerminalResult;
  onState?: (event: CoordinationEvent) => void;
};

const storage = new AsyncLocalStorage<CoordinationContext>();

export function emptyCoordinationMetrics(): CoordinationMetrics {
  return { attempts: 0, queueWaitMs: 0, quotaWaitMs: 0, cooldownWaitMs: 0, retryWaitMs: 0 };
}

export function withCoordinationContext<T>(
  context: CoordinationContext,
  work: () => T,
): T {
  return storage.run(context, work);
}

export function currentCoordinationContext(): CoordinationContext | undefined {
  return storage.getStore();
}
