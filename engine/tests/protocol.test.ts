// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from "bun:test";
import { parseEnvelope } from "../vendor/tradingagents/src/contracts/events.js";
import { selfTestEvents } from "../src/protocol.js";

describe("deterministic bridge self-test", () => {
  test("emits valid schema-v1 planning and result events", () => {
    const events = selfTestEvents();
    expect(events.length).toBeGreaterThan(8);
    for (const event of events) expect(parseEnvelope(event).ok).toBe(true);
    expect(events.filter((item) => item.event.type === "plan.updated")).toHaveLength(2);
    expect(events.some((item) => item.event.type === "tool.called")).toBe(true);
    const completed = events.filter((item) => item.event.type === "turn.completed");
    expect(completed).toHaveLength(4);
    expect(completed.some((item) => "sources" in item.event)).toBe(true);
  });
});
