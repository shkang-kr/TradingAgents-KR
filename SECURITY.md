# 보안 정책

## 지원 범위

최신 GitHub Release와 기본 브랜치의 최신 커밋에 대한 보안 수정을 제공합니다. 오래된 Release에서 발견된 문제는 최신 버전에서 재현되는지 먼저 확인합니다.

## 취약점 신고

API 키, 개인정보, 재현 가능한 공격 절차를 공개 GitHub Issue에 올리지 마세요. 저장소의 **Security → Report a vulnerability**에서 비공개 GitHub Security Advisory를 열어 주세요. 영향받는 버전, 운영체제, 재현 절차, 예상 영향과 가능한 완화 방법을 포함하면 조사에 도움이 됩니다.

접수 사실은 가능한 한 3영업일 안에 알리고, 영향과 수정 일정을 확인한 뒤 신고자와 공개 시점을 조율합니다. 수정 전에는 취약점 세부 정보를 공개하지 말아 주세요.

## 안전한 운영

TradingAgents-KR Web은 `127.0.0.1:8765`에만 연결하는 개인용 로컬 애플리케이션입니다. 인터넷이나 공유 네트워크에 포트를 공개하지 마세요. Release의 `SHA256SUMS`를 확인하고, 키를 로그·이슈·스크린샷에 포함하지 마세요.

패키지 실행기는 고정된 macOS 시스템 명령과 제한된 `PATH`를 사용하며 자식 프로세스 환경을 allowlist로 다시 만듭니다. 허용되는 운영 override인 `TRADINGAGENTS_PROVIDER_COORDINATION`은 `enforce`, `observe`, `off`만 받습니다. 테스트 전용 환경 변수는 정상 Release 실행에서 전달하거나 사용하지 않습니다. Bedrock 자격 증명은 문서화된 Runtime 또는 Mantle HTTPS endpoint의 정확한 host와 path를 통과한 뒤에만 검증 요청에 사용합니다.

Release 엔진은 ad-hoc 서명 상태이며 Apple Developer ID로 서명되지 않았고 notarization되지 않았습니다. 따라서 다른 Mac에서 Gatekeeper가 다운로드한 artifact의 실행을 막을 수 있습니다. 이 배포 한계를 보안 기능을 전역으로 끄는 방식으로 우회하지 마세요.
