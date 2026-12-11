// Copyright 2026 TradingAgents Web contributors
// SPDX-License-Identifier: Apache-2.0

import { mkdir } from "node:fs/promises";
import { dirname } from "node:path";

const args = process.argv.slice(2);
const targetIndex = args.indexOf("--target");
const requested = targetIndex >= 0 ? args[targetIndex + 1] : "current";
const targets: Record<string, Bun.Build.CompileTarget> = {
  "darwin-arm64": "bun-darwin-arm64",
  "darwin-x64": "bun-darwin-x64",
  "linux-x64": "bun-linux-x64",
  "linux-arm64": "bun-linux-arm64",
};
if (!requested) throw new Error("--target requires a value");
if (requested !== "current" && !targets[requested]) throw new Error(`unsupported target: ${requested}`);

const outfile = "dist-bin/tradingagents-web-engine";
await mkdir(dirname(outfile), { recursive: true });
const result = await Bun.build({
  entrypoints: ["dist/src/bridge.js"],
  minify: true,
  define: { "process.env.NODE_ENV": '"production"' },
  compile: {
    outfile,
    autoloadDotenv: false,
    autoloadBunfig: false,
    ...(requested === "current" ? {} : { target: targets[requested] }),
  },
});
if (!result.success) {
  for (const log of result.logs) console.error(log);
  process.exit(1);
}
console.log(`compiled ${outfile}`);
