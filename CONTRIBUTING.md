# 기여 안내

TradingAgents-KR Web은 [`shkang-kr/TradingAgents-KR`](https://github.com/shkang-kr/TradingAgents-KR) 저장소에서 개발합니다.

## 개발 환경

Apple Silicon macOS, Python 3.11, Node.js 22 이상, npm과 ShellCheck가 필요합니다. 저장소를 fork해 별도 브랜치에서 작업하고 README의 **소스에서 개발 및 재빌드** 절차로 환경을 준비하세요. 배포 ZIP 사용자는 Node.js가 필요하지 않지만, 소스 빌드는 TypeScript 엔진을 컴파일하므로 필요합니다.

## 변경 원칙

- 현재 제품은 미국 증권용 TradingAgents-KR Web v1.0입니다. 삭제된 한국 주식 CLI, KIS/DART/ECOS/Naver 설정, Claude Code/Codex CLI 실행법, Notion export와 다국어 legacy README를 되살리지 않습니다.
- 사용자에게 보이는 문구와 문서는 기본적으로 한국어로 작성합니다.
- 지원 범위는 Apple Silicon macOS와 Python 3.11뿐입니다. 다른 플랫폼 지원을 문서나 Release에 먼저 약속하지 않습니다.
- 서버 바인드는 `127.0.0.1:8765`로 고정합니다. 외부 공개 옵션을 추가하지 않습니다.
- API 키, 상태 파일, 세션, 보고서, `.venv`, 빌드 산출물을 커밋하지 않습니다.
- 브라우저 출력은 DOM `textContent` 같은 안전한 텍스트 sink를 사용합니다.
- 새 의존성은 꼭 필요한 경우에만 정확한 버전으로 lock 파일에 기록하고 라이선스를 확인합니다.
- TradingAgents 파생 파일을 수정하면 Apache-2.0 변경 고지와 NOTICE의 파일 목록을 갱신합니다.
- Release 문서를 바꾸면 `CHANGELOG.md`, 현재 `docs/releases/v1.0.1.md`와 `scripts/build_release.py`의 manifest가 일치하는지 확인합니다.

## 확인 명령

전체 소스 검증은 다음 명령 하나로 실행합니다.

```sh
./scripts/verify.sh
```

Release manifest를 바꿨다면 Apple Silicon Mac에서 엔진을 컴파일하고 archive 검증과 clean-source acceptance도 실행합니다.

```sh
npm --prefix engine run compile -- --target darwin-arm64
.venv/bin/python scripts/build_release.py --target darwin-arm64
.venv/bin/python scripts/verify_release.py dist/tradingagents-kr-web-1.0.1-darwin-arm64.zip
.venv/bin/python scripts/acceptance.py --source . --archive dist/tradingagents-kr-web-1.0.1-darwin-arm64.zip
(cd dist && shasum -a 256 -c SHA256SUMS)
```

실제 provider, 실제 credential, 배포와 공개는 일반 기여 검증에 포함하지 마세요. Pull Request에는 변경 이유, 사용자 영향, 실행한 검증 명령과 결과를 적어 주세요. 커밋 제목은 Conventional Commits 형식(`feat:`, `fix:`, `docs:` 등)을 사용합니다.

기여는 별도 표시가 없는 한 저장소의 Apache License 2.0 조건으로 제출됩니다. 행동 기준은 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)를 따릅니다. 취약점은 [SECURITY.md](SECURITY.md)의 비공개 절차를 사용하세요.
