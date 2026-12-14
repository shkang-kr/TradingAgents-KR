# 보안 정책

## 지원 범위

TradingAgents-KR Web v1.0.1은 Apple Silicon macOS(`darwin-arm64`), Python 3.11, 한 명의 사용자가 자신의 Mac에서 `127.0.0.1:8765`로 실행하는 구성만 지원합니다. 최신 GitHub Release와 기본 브랜치의 최신 커밋에 대한 보안 수정을 제공합니다. 오래된 Release에서 발견된 문제는 최신 버전에서도 재현되는지 먼저 확인합니다.

Windows, Linux, Intel Mac, 여러 사용자가 함께 쓰는 컴퓨터, port forwarding, reverse proxy와 원격 또는 인터넷 공개는 보안 지원 범위 밖입니다. 이 제품을 그런 구성으로 노출하지 마세요.

## 취약점 신고

API 키, 개인정보, 실제 계정 정보나 공개 전 공격 절차를 공개 GitHub Issue에 올리지 마세요. 저장소의 **Security → Report a vulnerability**에서 비공개 GitHub Security Advisory를 열어 주세요. 저장소가 제공하는 비공개 신고 경로는 이것뿐이며, 별도 이메일 주소를 가정하지 않습니다.

영향받는 버전, macOS 버전, 재현 절차, 예상 영향과 가능한 완화 방법을 포함하면 조사에 도움이 됩니다. 비밀값은 재현에 필요해도 제거하거나 가짜 값으로 바꾸세요. 접수 사실은 가능한 한 3영업일 안에 알리고, 영향과 수정 일정을 확인한 뒤 신고자와 공개 시점을 조율합니다. 수정 전에는 취약점 세부 정보를 공개하지 말아 주세요.

일반 오류와 기능 요청은 비밀정보를 제거한 뒤 [GitHub Issues](https://github.com/shkang-kr/TradingAgents-KR/issues)에 올릴 수 있습니다.

## 안전한 운영

- GitHub Release의 사용자 지정 `tradingagents-kr-web-1.0.1-darwin-arm64.zip`만 사용하고 GitHub 자동 생성 Source code 아카이브를 실행 패키지로 사용하지 마세요.
- 함께 제공되는 `SHA256SUMS`를 확인하세요.
- API 키를 로그, 이슈, 스크린샷, 백업 공유본이나 소스에 포함하지 마세요.
- 상태 폴더 `~/Library/Application Support/TradingAgents Web`과 백업은 사용자만 읽을 수 있게 보관하세요. `credentials.json`은 Keychain이 아닌 권한 `0600`의 평문 JSON입니다.
- 서버를 다른 컴퓨터에 공개하지 말고 기본 provider coordination 모드 `enforce`를 사용하세요.
- 의심스러운 분석, 메모리 또는 credential 상태가 생기면 `./start stop`으로 중지한 뒤 상태 폴더를 안전하게 백업하거나 삭제하세요.

패키지 실행기는 고정된 macOS 시스템 명령과 제한된 `PATH`를 사용하며 자식 프로세스 환경을 allowlist로 다시 만듭니다. 허용되는 운영 override인 `TRADINGAGENTS_PROVIDER_COORDINATION`은 `enforce`, `observe`, `off`만 받습니다. `observe`와 `off`는 요청 조정을 약화하며, `off`는 Tauric 429 응답과 사용량을 늘릴 수 있습니다. 테스트 전용 환경 변수는 정상 Release 실행에서 전달하거나 사용하지 않습니다. Bedrock 자격 증명은 문서화된 Runtime 또는 Mantle HTTPS endpoint의 정확한 host와 path를 통과한 뒤, 첫 화면의 GPT-5.x/6.x 지원 catalog에서 선택한 model에 작은 `/responses` 요청이 성공해야 저장됩니다. 실제 agent tool/reasoning도 OpenAI-compatible Responses API로 실행하며 Chat Completions `max_tokens` 경로를 사용하지 않습니다.

## 현재 알려진 잔여 위험과 미검증 범위

현재 검토에서 선언된 지원 범위를 막는 HIGH/MEDIUM 제품 취약점은 발견되지 않았습니다. 다음 LOW/INFO 항목은 남아 있습니다.

- 같은 macOS 사용자로 실행되는 다른 프로세스는 loopback 세션이나 소유자 전용 상태에 접근할 수 있습니다. 쿠키는 browser CSRF 통제이며 로컬 프로세스 인증이 아닙니다.
- 요청 byte 수, SSE 연결 수, 동시 분석 수, turn 전체 시간과 총 data call 수에는 별도 상한이 없습니다.
- 신뢰하지 않는 provider/model 텍스트가 제한된 persistent memory와 이후 분석에 영향을 줄 수 있습니다.
- 첫 실행은 정확한 Python 버전을 package index에서 받지만 wheel hash를 검증하지 않습니다. 이 다운로드는 ZIP 체크섬 범위 밖입니다.
- 독립 실행 엔진의 명시적 `--test-harness`는 소스 개발용입니다. 정상 `./start` 경로에서는 켤 수 없습니다.
- `observe`와 `off`는 의도적으로 제공되는 provider coordination 완화 해제 모드입니다.
- 실제 provider와 실제 키, 별도 Mac의 Gatekeeper 흐름, 광범위한 취약점 데이터베이스 검사, prompt-injection 성공률과 자원 고갈 stress는 최종 결정적 검증에서 시험하지 않았습니다.

Release 엔진은 ad-hoc 서명 상태이며 Apple Developer ID로 서명되지 않았고 notarization되지 않았습니다. Gatekeeper가 다운로드한 artifact 실행을 막으면 출처와 체크섬을 확인한 뒤 Finder에서 `start.command`를 Control-클릭하고 **열기(Open)**를 선택하세요. `spctl`을 전역으로 끄거나 모든 다운로드의 quarantine을 일괄 제거하지 마세요.
