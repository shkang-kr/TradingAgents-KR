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
