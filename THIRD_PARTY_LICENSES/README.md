# Third-party notices

This directory contains legal and provenance material bundled with TradingAgents-KR Web v1.0. The inherited Korean files document repository lineage; they do not describe a supported legacy CLI or current runtime behavior. Current product credits are in the repository root `CREDITS.md`, and product modifications are summarized in the root `NOTICE`.

## TradingAgents and Korean repository lineage

- Upstream project: TradingAgents v1.0.2
- Upstream repository: https://github.com/TauricResearch/TradingAgents
- Upstream copyright: Copyright 2026 Tauric Research
- Upstream v1.0.2 revision: `647ae8b7dde9571767a466cae08fe4290ef58f22`
- Included upstream Responses API revision: `f151375bc429f185b7a0015346174935c895df95`
- Upstream license: Apache License 2.0, copied in `TradingAgents-LICENSE`
- Modifications: see the repository root `NOTICE`

The repository history also inherits the Korea-market adaptation recorded at
`malda231125/TradingAgents-KR` revision
`ce0aa456419800c29325516f984fc55a9a8f14dd`. Fetched
`shkang-kr/TradingAgents-KR` main content resolved to that same revision. The
Web merge revision `b8e903b34b70bf39ed1dcb1cbdfd804b906da43d` retains the
Korean revision as its second parent while the repository evolves in place.
The exact inherited files are preserved here:

- `TradingAgents-KR-LICENSE`, Git blob `261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64`
- `TradingAgents-KR-NOTICE.md`, Git blob `a53ba9376b596b95cd54cc7079409e438334218b`
- `TradingAgents-KR-CREDITS.md`, Git blob `3b680f8b34ca17d3f983748161ce7e5a4c13c69c`

The Korean revision is a root commit and does not preserve shared Git ancestry
with TauricResearch/TradingAgents. It does not identify its exact Tauric parent
revision. Matching public revision IDs establish matching content, not GitHub
fork-account metadata. The current Web runtime separately vendors Tauric
TypeScript source; these inherited Korean notices document repository lineage
and do not claim that the Korean Python runtime is included in the Web runtime.

## Bun standalone runtime

- Project: Bun 1.4.5
- Source: https://github.com/oven-sh/bun/tree/bun-v1.4.5
- License and linked-library notices: `Bun-1.4.5-LICENSE.md`
- SHA-256: `362fe32c954ec829240bd7429c53d705eef08c6bfa45ffc2d02005f857cba4dd`

The release engine is compiled as a standalone Bun executable. The copied upstream Bun license file identifies Bun's MIT license, JavaScriptCore/WebKit obligations, statically linked libraries, polyfills, and their license families and source locations.

## First-run Python runtime dependencies

The release ZIP does not bundle Python wheels. On first launch, `pip` installs the exact versions in `requirements.lock` into the extracted release's `.venv`; that lock directly includes `charset-normalizer==3.5.3`, required by `reportlab==5.1.3`. These downloads occur after ZIP creation and are outside the ZIP checksum boundary. Package metadata and license terms come from each locked distribution fetched from the Python package index.

## Bundled npm production modules

`scripts/generate_runtime_licenses.py` builds the TypeScript bridge, asks Bun 1.4.5 for its exact bundle metafile, and records only npm modules present in that compiled module graph. `runtime-packages.json` is the machine-readable reviewed inventory, including source links. Every listed package has its complete license text under `npm/`; the published `@ai-sdk/provider-utils` package omits a license file and `@workflow/serde` ships only a pointer to its repository root, so both entries use the repository's complete Apache-2.0 text.

The source lock pins the transitive chain `yahoo-finance2@4.0.6` → `@modelcontextprotocol/sdk@1.32.2` → `cross-spawn@7.1.1`. Bun's compiled darwin-arm64 application graph excludes the MCP SDK and `cross-spawn`, so they are not listed as bundled runtime modules below.

| Package | Version | License | License text |
| --- | --- | --- | --- |
| `@ai-sdk/anthropic` | 4.0.110 | Apache-2.0 | `npm/ai-sdk__anthropic-4.0.110-LICENSE.txt` |
| `@ai-sdk/deepseek` | 3.0.91 | Apache-2.0 | `npm/ai-sdk__deepseek-3.0.91-LICENSE.txt` |
| `@ai-sdk/gateway` | 4.0.156 | Apache-2.0 | `npm/ai-sdk__gateway-4.0.156-LICENSE.txt` |
| `@ai-sdk/google` | 4.0.128 | Apache-2.0 | `npm/ai-sdk__google-4.0.128-LICENSE.txt` |
| `@ai-sdk/openai` | 4.0.125 | Apache-2.0 | `npm/ai-sdk__openai-4.0.125-LICENSE.txt` |
| `@ai-sdk/openai-compatible` | 3.0.96 | Apache-2.0 | `npm/ai-sdk__openai-compatible-3.0.96-LICENSE.txt` |
| `@ai-sdk/provider` | 4.0.39 | Apache-2.0 | `npm/ai-sdk__provider-4.0.39-LICENSE.txt` |
| `@ai-sdk/provider-utils` | 5.0.85 | Apache-2.0 | `npm/ai-sdk__provider-utils-5.0.85-LICENSE.txt` |
| `@openrouter/ai-sdk-provider` | 3.1.0 | Apache-2.0 | `npm/openrouter__ai-sdk-provider-3.1.0-LICENSE.txt` |
| `@vercel/oidc` | 3.2.0 | Apache-2.0 | `npm/vercel__oidc-3.2.0-LICENSE.txt` |
| `@workflow/serde` | 4.1.0 | Apache-2.0 | `npm/workflow__serde-4.1.0-LICENSE.txt` |
| `ai` | 7.0.183 | Apache-2.0 | `npm/ai-7.0.183-LICENSE.txt` |
| `ajv` | 8.20.0 | MIT | `npm/ajv-8.20.0-LICENSE.txt` |
| `eventsource-parser` | 3.1.1 | MIT | `npm/eventsource-parser-3.1.1-LICENSE.txt` |
| `fast-deep-equal` | 3.1.3 | MIT | `npm/fast-deep-equal-3.1.3-LICENSE.txt` |
| `fast-uri` | 3.1.9 | BSD-3-Clause | `npm/fast-uri-3.1.9-LICENSE.txt` |
| `json-schema-traverse` | 1.0.0 | MIT | `npm/json-schema-traverse-1.0.0-LICENSE.txt` |
| `openapi-fetch` | 0.17.0 | MIT | `npm/openapi-fetch-0.17.0-LICENSE.txt` |
| `tldts` | 7.4.19 | MIT | `npm/tldts-7.4.19-LICENSE.txt` |
| `tldts-core` | 7.4.20 | MIT | `npm/tldts-core-7.4.20-LICENSE.txt` |
| `tough-cookie` | 6.1.0 | BSD-3-Clause | `npm/tough-cookie-6.1.0-LICENSE.txt` |
| `uuid` | 14.0.3 | MIT | `npm/uuid-14.0.3-LICENSE.txt` |
| `yahoo-finance2` | 4.0.6 | MIT | `npm/yahoo-finance2-4.0.6-LICENSE.txt` |
| `yaml` | 2.9.1 | ISC | `npm/yaml-2.9.1-LICENSE.txt` |
| `zod` | 4.6.7 | MIT | `npm/zod-4.6.7-LICENSE.txt` |

## Nanum Gothic

- Project: Nanum Gothic
- Copyright: NAVER Corporation
- Source: Google Fonts `ofl/nanumgothic` directory at https://github.com/google/fonts
- License: SIL Open Font License 1.1, copied unmodified in `NanumGothic-OFL.txt` and beside the fonts as `app/tradingagents_web/assets/fonts/OFL.txt`

Bundled file SHA-256 checksums:

```text
76f45ef4a6bcff344c837c95a7dcc26e017e38b5846d5ae0cdcb5b86be2e2d31  NanumGothic-Regular.ttf
f96298f9fb18e364d2370f4c3ce948ac67a2b61af992d7234bc15c42b033c674  NanumGothic-Bold.ttf
eeacf16032901d0ed0456876ec77b8f0fda6b3fecec7d972f8543eb602e6c30f  OFL.txt
```
