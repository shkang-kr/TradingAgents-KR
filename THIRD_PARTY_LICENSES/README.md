# Third-party notices

## TradingAgents

- Project: TradingAgents v1.0.2
- Copyright: 2026 Tauric Research
- Source: https://github.com/TauricResearch/TradingAgents
- License: Apache License 2.0, copied in `TradingAgents-LICENSE`
- Modifications: see the repository root `NOTICE`.

## Bun standalone runtime

- Project: Bun 1.4.5
- Source: https://github.com/oven-sh/bun/tree/bun-v1.4.5
- License and linked-library notices: `Bun-1.4.5-LICENSE.md`
- SHA-256: `362fe32c954ec829240bd7429c53d705eef08c6bfa45ffc2d02005f857cba4dd`

The release engine is compiled as a standalone Bun executable. The copied upstream Bun license file identifies Bun's MIT license, JavaScriptCore/WebKit obligations, statically linked libraries, polyfills, and their license families and source locations.

## Bundled npm production modules

`scripts/generate_runtime_licenses.py` builds the TypeScript bridge, asks Bun 1.4.5 for its exact bundle metafile, and records only npm modules present in that compiled module graph. `runtime-packages.json` is the machine-readable reviewed inventory, including source links. Every listed package has its complete license text under `npm/`; the published `@ai-sdk/provider-utils` package omits a license file and `@workflow/serde` ships only a pointer to its repository root, so both entries use the repository's complete Apache-2.0 text.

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
