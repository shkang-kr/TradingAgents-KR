# 변경 이력

이 파일은 TradingAgents-KR Web 공개 Release의 사용자에게 보이는 변경을 기록합니다.

## fork에서 Web v1.0으로의 변화

- **실행 구조:** 한국 시장용 Python CLI와 subscription CLI runtime을 제거하고, `127.0.0.1:8765`에만 연결하는 FastAPI, browser UI, standalone TypeScript/Bun engine과 `start/status/stop` launcher로 바꿨습니다.
- **사용자 통제:** agent 실행 전에 조사 계획을 제안하고 수정·승인하도록 했으며, 조사 완료 후에도 사용자가 요청하기 전에는 보고서/PDF를 만들지 않습니다.
- **모델과 data:** 첫 화면에서 GPT-5.x/6.x 지원 catalog를 제공하고, API key와 exact Bedrock Runtime/Mantle HTTPS endpoint를 `/responses` 요청으로 검증합니다. 실제 agent tool/reasoning은 OpenAI-compatible Responses 흐름을 사용하며 Chat Completions `max_tokens` 경로는 사용하지 않습니다. Tauric data는 agent들이 공유하는 요청 조정 정책 아래 사용합니다.
- **결과 계약:** 형식 A 리서치와 형식 C 종합 분석을 schema로 고정하고, 계획 실행 및 채택·거부·확인되지 않음 판정 dashboard를 추가했습니다.
- **출력:** browser와 PDF가 같은 citation/finding payload를 사용하며 한국어 A4 PDF를 만듭니다.
- **로컬 상태:** credential, 설정, session, persistent memory, provider coordination과 launcher log를 owner-only macOS 상태 폴더로 모았습니다.
- **배포:** Apple Silicon macOS와 Python 3.11만 지원하는 재현 가능한 ZIP, checksum, archive manifest, standalone engine과 전체 license bundle을 제공합니다.
- **hardening:** loopback bind, Host/Origin/cookie/header, exact Bedrock endpoint, restricted child environment, safe process ownership, pinned dependency closure와 clean-source acceptance를 적용했습니다.
- **호환성:** 이전 KIS/DART/ECOS/Naver, Claude Code/Codex CLI, Notion export, `main.py`, `.env`와 한국 CLI 설정은 v1.0에서 지원하지 않습니다. 해당 구현과 설명은 Git history에만 남습니다.

## [1.0.2]

### 수정

- 형식 A/C의 필수 최상위 구조와 섹션 검증은 그대로 유지하면서, 한 줄 요약의 문법 검사를 전체 보고서 거부가 아닌 요약 단위 판정으로 옮겼습니다. 규칙을 벗어난 요약은 원문을 자르거나 다시 쓰지 않고 해당 요약만 `rejected` 또는 `unverified`로 표시하며, 나머지 섹션과 인용·근거 판정을 보존합니다.
- 같은 계획 단계에서 여러 도구 또는 에이전트가 실패하거나 제한될 때 종료 이벤트 도착 순서가 아니라 활동 시작 순서로 대표 결과를 선택합니다. TypeScript와 Python의 엄격한 `plan_execution` 일치 검사는 유지합니다.
- 복구할 수 없는 보고서 구성 오류를 시작, provider, framing 실패와 구분하도록 owner-only 로그에 stage와 schema issue path/code/count만 포함하는 `report_schema_mismatch` 진단을 추가했습니다. 브라우저 오류는 일반 문구를 유지합니다.

### 원인과 검증

- 재현된 사용자 작업은 265.976초 뒤 `turn.completed`로 끝났으며 top-level timeout, cancellation 또는 deadline이 아니었습니다. 완료 뒤 두 문장 종결 부호가 포함된 145자 요약이 전체 TypeScript 보고서 schema를 거부해 일반 브라우저 오류가 나타났습니다. 개별 data call timeout은 비종결 상태로 함께 존재할 수 있습니다.
- 두 문장 종결 부호를 가진 실제 형태의 형식 C, 역순 종료되는 실패·제한 활동, 완료 turn과 공존하는 `final_failure`/deadline 도구, 별도 SSE disconnect 문구를 결정적 fixture로 검증했습니다.
- 실제 provider, 모델 또는 credential을 사용한 분석은 이번 Release 검증에서 실행하지 않았습니다. `global.openai.gpt-5.6-sol`을 포함한 기존 검증 catalog와 OpenAI-compatible Responses 흐름을 유지합니다.
- 지원 범위는 Apple Silicon macOS, Python 3.11, 단일 사용자와 `127.0.0.1:8765` loopback이며 ad-hoc 서명과 notarization 미제공 조건도 그대로입니다.

## [1.0.1]

### 수정

- 동시에 활성화된 여러 계획 단계에서 시작한 도구·에이전트의 원래 단계 ID를 모두 보존하고, 지연된 실패·제한 이벤트를 단계별로 결정적으로 중복 제거합니다.
- TypeScript 보고서와 Python 연구 관리자의 엄격한 `plan_execution` 일치 검사를 유지하면서 병렬 계획 실행 의미를 일치시켰습니다.
- 내부 계약 불일치를 credential, provider, packaging 실패와 구분할 수 있도록 owner-only launcher 로그에 항목 수만 포함하는 `plan_execution_mismatch` 진단 코드를 추가했습니다. 브라우저 오류 문구는 일반 문구를 유지합니다.

### 모델과 호환성

- 기존 저장 profile `global.openai.gpt-5.6-sol`이 실제 Bedrock Responses 분석을 완료한 증거에 따라 이 정확한 ID를 설정 catalog에 추가했습니다.
- 기존 profile은 endpoint와 credential metadata가 일치하면 그대로 유지됩니다. 검증되지 않은 임의 모델은 catalog에 추가하지 않았습니다.

### 검증과 배포

- 세 개의 동시 활성 단계, 성공·실패·제한 활동, 계획 상태 변경 뒤 지연 종료, 중복 활동 증거를 포함한 TypeScript/Python 공용 회귀 fixture를 추가했습니다.
- Apple Silicon macOS와 Python 3.11 지원 범위, loopback-only 실행, ad-hoc 서명 및 notarization 미제공 조건은 v1.0.0과 같습니다.

## [1.0.0]

### 추가

- Apple Silicon macOS와 Python 3.11용 단일 사용자 Web 애플리케이션
- 미국 증권 질문, 조사 계획 수정·승인, 에이전트 실행과 판정 대시보드
- 사용자가 명시적으로 생성하는 형식 A 리서치 보고서와 형식 C 종합 분석
- 한국어 브라우저 결과와 A4 PDF 출력
- Tauric 및 Amazon Bedrock credential 검증과 여러 Bedrock 모델 profile
- `./start`, `./start status`, `./start stop`, `start.command` 실행 도구
- 최근 20개 분석의 실행 중 session 관리와 제한된 persistent memory
- Tauric 요청 조정, owner-only 상태 파일과 loopback-only server
- 재현 가능한 `darwin-arm64` ZIP, `SHA256SUMS`, license/notice 전체 묶음

### 보안 및 배포

- 지원 범위를 Apple Silicon macOS, Python 3.11, 단일 사용자와 `127.0.0.1:8765`로 제한
- Host, Origin, SameSite cookie와 mutation header 검사
- Bedrock Runtime/Mantle endpoint의 exact HTTPS host/path 검사
- API 키와 session 파일을 사용자 전용 상태 폴더에 저장
- ad-hoc 서명만 제공하며 Apple Developer ID 서명과 notarization은 제공하지 않음

### 계보

- `TauricResearch/TradingAgents`와 `malda231125/TradingAgents-KR`에서 이어진 계보를 `NOTICE`와 `THIRD_PARTY_LICENSES`에 보존
- 기존 한국 주식 CLI 구현과 문서는 현재 Web 제품 tree에서 제거하고 Git history에 보존
