// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
// Modified by TradingAgents Web contributors in 2026 to coordinate provider requests privately.

import { createHash, createHmac, randomBytes } from "node:crypto";
import { join } from "node:path";
import { Lock, readPrivate, writePrivate } from "../../store/index.js";
import type { QuotaIdentity } from "./types.js";

const SECRET_BYTES = 32;
const SECRET_FILE = "local-secret";

export type QuotaIdentityInput = {
  dataDir: string;
  provider: string;
  origin: string;
  accountId?: string;
  rawKey?: string;
};

/** Build an opaque identity, keeping raw account/key material inside this boundary. */
export async function buildQuotaIdentity(input: QuotaIdentityInput): Promise<QuotaIdentity> {
  const provider = normalizeProvider(input.provider);
  const origin = normalizeOrigin(input.origin);
  const rawKey = input.rawKey?.trim();
  if (input.accountId?.trim()) {
    const opaqueId = digest(`${provider}\0${origin}\0${input.accountId.trim()}`);
    if (!rawKey) return { provider, opaqueId, scope: "account" };
    const secret = await localSecret(input.dataDir);
    return {
      provider,
      opaqueId,
      scope: "account",
      keyBinding: hmac(secret, `${provider}\0${origin}\0${rawKey}`),
    };
  }
  if (rawKey) {
    const secret = await localSecret(input.dataDir);
    return {
      provider,
      opaqueId: hmac(secret, `${provider}\0${origin}\0${rawKey}`),
      scope: "key",
    };
  }
  return { provider, opaqueId: digest(`${provider}\0${origin}\0anonymous`), scope: "anonymous" };
}

export function coordinationRoot(dataDir: string): string {
  return join(dataDir, "provider-coordination");
}

async function localSecret(dataDir: string): Promise<Buffer> {
  const root = coordinationRoot(dataDir);
  const path = join(root, SECRET_FILE);
  const existing = await readSecret(path);
  if (existing) return existing;
  const lockPath = join(root, `${SECRET_FILE}.lock`);
  const until = Date.now() + 5_000;
  while (Date.now() <= until) {
    const lock = await Lock.acquire(lockPath);
    if (lock instanceof Lock) {
      try {
        const afterLock = await readSecret(path);
        if (afterLock) return afterLock;
        const created = randomBytes(SECRET_BYTES);
        await writePrivate(path, `${created.toString("hex")}\n`);
        return created;
      } finally {
        await lock.release();
      }
    }
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  throw new Error("provider coordination secret is unavailable");
}

async function readSecret(path: string): Promise<Buffer | undefined> {
  const text = await readPrivate(path);
  if (text === undefined) return undefined;
  const value = text.trim();
  if (!/^[a-f0-9]{64}$/.test(value)) throw new Error("provider coordination secret is invalid");
  return Buffer.from(value, "hex");
}

function normalizeProvider(value: string): string {
  const provider = value.trim().toLowerCase();
  if (!/^[a-z0-9_-]{1,40}$/.test(provider)) throw new Error("invalid provider identity");
  return provider;
}

function normalizeOrigin(value: string): string {
  const url = new URL(value);
  if (url.protocol !== "https:" && url.protocol !== "http:") throw new Error("invalid provider origin");
  if (url.username || url.password) throw new Error("invalid provider origin");
  return url.origin.toLowerCase();
}

function digest(value: string): string {
  return createHash("sha256").update(value).digest("hex").slice(0, 32);
}

function hmac(secret: Buffer, value: string): string {
  return createHmac("sha256", secret).update(value).digest("hex").slice(0, 32);
}
