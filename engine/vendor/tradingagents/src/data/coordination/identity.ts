// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
// Modified by TradingAgents Web contributors in 2026 to coordinate provider requests privately.

import { createHash, createHmac, randomBytes } from "node:crypto";
import { join } from "node:path";
import { Lock, readPrivate, writePrivate } from "../../store/index.js";
import type { QuotaIdentity } from "./types.js";

const SECRET_BYTES = 32;
const SECRET_FILE = "local-secret";
const TAURIC_METADATA_FILE = "tauric-account.json";

type TauricQuotaMetadata = {
  schema: 1;
  accountOpaqueId: string;
  keyBinding: string;
  serverLimit: number;
};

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

/** Save only opaque, key-bound Tauric account metadata in an owner-private file. */
export async function saveTauricQuotaMetadata(input: {
  dataDir: string;
  origin: string;
  accountId: string;
  rawKey: string;
  serverLimit: number;
}): Promise<QuotaIdentity> {
  if (!Number.isInteger(input.serverLimit) || input.serverLimit < 1 || input.serverLimit > 1_000)
    throw new Error("invalid Tauric account rate limit");
  const identity = await buildQuotaIdentity({
    dataDir: input.dataDir,
    provider: "tauric",
    origin: input.origin,
    accountId: input.accountId,
    rawKey: input.rawKey,
  });
  if (!identity.keyBinding) throw new Error("Tauric key binding is unavailable");
  const metadata: TauricQuotaMetadata = {
    schema: 1,
    accountOpaqueId: identity.opaqueId,
    keyBinding: identity.keyBinding,
    serverLimit: input.serverLimit,
  };
  const metadataPath = join(coordinationRoot(input.dataDir), TAURIC_METADATA_FILE);
  const previousText = await readPrivate(metadataPath);
  const previous = previousText === undefined ? undefined : parseTauricMetadata(previousText);
  if (
    !previous ||
    previous.accountOpaqueId !== metadata.accountOpaqueId ||
    previous.keyBinding !== metadata.keyBinding
  )
    await seedAccountCooldown(input.dataDir, metadata.accountOpaqueId);
  await writePrivate(metadataPath, `${JSON.stringify(metadata)}\n`);
  return identity;
}

/** Resolve account scope only when private metadata is bound to the current key. */
export async function resolveTauricQuotaIdentity(input: {
  dataDir: string;
  origin: string;
  rawKey: string;
}): Promise<{ identity: QuotaIdentity; serverLimit?: number }> {
  const keyIdentity = await buildQuotaIdentity({
    dataDir: input.dataDir,
    provider: "tauric",
    origin: input.origin,
    rawKey: input.rawKey,
  });
  const text = await readPrivate(join(coordinationRoot(input.dataDir), TAURIC_METADATA_FILE));
  if (text === undefined) return { identity: keyIdentity };
  const metadata = parseTauricMetadata(text);
  if (metadata.keyBinding !== keyIdentity.opaqueId) return { identity: keyIdentity };
  return {
    identity: {
      provider: "tauric",
      opaqueId: metadata.accountOpaqueId,
      scope: "account",
      keyBinding: metadata.keyBinding,
    },
    serverLimit: metadata.serverLimit,
  };
}

function parseTauricMetadata(text: string): TauricQuotaMetadata {
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    throw new Error("Tauric coordination metadata is invalid");
  }
  const metadata = value as Partial<TauricQuotaMetadata> | null;
  if (
    !metadata ||
    typeof metadata !== "object" ||
    metadata.schema !== 1 ||
    !/^[a-f0-9]{32}$/.test(String(metadata.accountOpaqueId)) ||
    !/^[a-f0-9]{32}$/.test(String(metadata.keyBinding)) ||
    !Number.isInteger(metadata.serverLimit) ||
    (metadata.serverLimit as number) < 1 ||
    (metadata.serverLimit as number) > 1_000 ||
    Object.keys(metadata).some((name) => !["schema", "accountOpaqueId", "keyBinding", "serverLimit"].includes(name))
  )
    throw new Error("Tauric coordination metadata is invalid");
  return metadata as TauricQuotaMetadata;
}

/** A new account identity starts conservatively so key-scoped traffic is not forgotten. */
async function seedAccountCooldown(dataDir: string, opaqueId: string): Promise<void> {
  const directory = join(coordinationRoot(dataDir), "tauric");
  const statePath = join(directory, `${opaqueId}.json`);
  const lockPath = join(directory, `${opaqueId}.lock`);
  const until = Date.now() + 5_000;
  while (Date.now() <= until) {
    const lock = await Lock.acquire(lockPath);
    if (lock instanceof Lock) {
      try {
        if (await readPrivate(statePath) !== undefined) return;
        const now = Date.now();
        await writePrivate(statePath, `${JSON.stringify({
          schema: 1,
          quotaId: opaqueId,
          lastObservedAt: now,
          dispatches: [],
          minNextDispatchAt: 0,
          cooldownUntil: now + 60_000,
          tickets: [],
          processes: [],
          reservations: 0,
        })}\n`);
        return;
      } finally {
        await lock.release();
      }
    }
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  throw new Error("Tauric account coordination state is unavailable");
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
