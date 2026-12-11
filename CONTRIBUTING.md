# 기여 안내

TradingAgents Web에 기여해 주셔서 감사합니다.

## 개발 환경

Python 3.11~3.13, Node.js 22 이상, npm, ShellCheck가 필요합니다. 저장소를 포크해 별도 브랜치에서 작업하고 README의 **소스에서 개발 및 재빌드** 절차로 환경을 준비하세요.

## 변경 원칙

- 사용자에게 보이는 문구와 문서는 기본적으로 한국어로 작성합니다.
- 서버 바인드는 `127.0.0.1:8765`로 고정합니다. 외부 공개 옵션을 추가하지 않습니다.
- API 키, 상태 파일, 세션, 보고서, `.venv`, 빌드 산출물을 커밋하지 않습니다.
- 브라우저 출력은 DOM `textContent` 같은 안전한 텍스트 sink를 사용합니다.
- 새 의존성은 꼭 필요한 경우에만 정확한 버전으로 lock 파일에 기록하고 라이선스를 확인합니다.
- TradingAgents 파생 파일을 수정하면 Apache-2.0 변경 고지와 NOTICE의 파일 목록을 갱신합니다.

## 확인 명령

```sh
.venv/bin/pytest -q
npm --prefix engine run check
shellcheck start.sh start.command scripts/ensure_engine.sh
.venv/bin/ruff check app tests scripts
```

Pull Request에는 변경 이유, 사용자 영향, 실행한 검증 명령과 결과를 적어 주세요. 커밋 제목은 Conventional Commits 형식(`feat:`, `fix:`, `docs:` 등)을 사용합니다.

기여는 별도 표시가 없는 한 저장소의 Apache License 2.0 조건으로 제출됩니다. 행동 기준은 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)를 따릅니다.
