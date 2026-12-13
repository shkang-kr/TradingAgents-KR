# TradingAgents-KR Web v1.0

미국 증권을 심층 분석합니다. 종목 또는 자연어 질문과 결과 유형(리포트 또는 종합 분석)을 고르면 TradingAgents가 조사 계획을 먼저 제안합니다. 범위를 수정하고 승인하면 원래 TradingAgents의 에이전트·도구 구조로 분석합니다. 분석이 끝나면 계획 실행과 조사 결과 판정을 대시보드에서 확인하고, 사용자가 보고서 생성 버튼을 누른 뒤 결과와 인용 자료를 한국어 PDF로 받을 수 있습니다.

> 투자 판단을 대신하는 서비스가 아닙니다. 결과와 출처를 직접 확인하세요.

## 가장 쉬운 설치: GitHub Release 압축 파일

v1.0.0의 공식 지원 환경은 **macOS Apple Silicon(`darwin-arm64`)**입니다. Intel Mac(`darwin-x64`)과 Linux x64/ARM64는 향후 지원 계획이며, 현재 Release 산출물이나 지원 대상으로 제공하지 않습니다.

1. GitHub의 **Releases** 페이지에서 `tradingagents-kr-web-<버전>-darwin-arm64.zip`과 `SHA256SUMS`를 받습니다.
2. 아래 [체크섬 확인](#체크섬-확인)을 수행합니다.
3. 원하는 폴더에 압축을 풉니다. 프로그램은 압축을 푼 그 자리에서 실행됩니다.
4. 터미널에서 그 폴더로 이동해 실행합니다.

```sh
./start
```

`./start`는 준비가 끝날 때까지만 기다린 뒤 애플리케이션을 백그라운드에서 계속 실행합니다. 실행 PID와 로그는 사용자 전용 상태 폴더의 `launcher` 아래에서 관리합니다. macOS Finder에서는 `start.command`를 더블 클릭해도 같은 방식으로 시작합니다. 처음 실행할 때 해당 폴더의 `.venv`에 필요한 Python 라이브러리를 자동으로 설치합니다. `sudo`, 전역 설치, Docker는 필요하지 않습니다. 터미널에 연결한 채 진단해야 할 때만 `./start.sh`를 사용하며, 이 경우 `Ctrl+C`로 종료합니다.

## 사전 준비: Python 설치 또는 업그레이드

Python **3.11**이 필요합니다. 먼저 확인하세요.

```sh
python3 --version
```

macOS에서는 [python.org](https://www.python.org/downloads/macos/) 설치 프로그램이나 Homebrew를 사용할 수 있습니다.

```sh
brew install python@3.11
```

`start`와 내부의 `start.sh`는 `sudo`를 사용하지 않습니다. Python을 업그레이드한 뒤 기존 `.venv`가 이전 버전을 사용하면 애플리케이션을 `./start stop`으로 중지하고 폴더의 `.venv`만 삭제한 뒤 다시 실행하세요.

## 처음 실행과 API 키

실행하면 `http://127.0.0.1:8765/`가 브라우저에서 열리고 설정 창이 표시됩니다.

- **Tauric API Key**: Tauric 계정/개발자 페이지에서 발급받습니다. 재무제표, 공시, 뉴스와 시장 데이터 조회에 사용됩니다.
- **Amazon Bedrock API Key**: 사용할 AWS 계정의 Amazon Bedrock 콘솔에서 OpenAI 호환 API 키를 발급받습니다. 선택한 모델과 리전의 Bedrock 사용 권한이 필요합니다.
- Bedrock Runtime Endpoint는 `https://bedrock-runtime.<리전>.amazonaws.com/openai/v1` 형식을 사용합니다.
- Bedrock Mantle Endpoint는 `https://bedrock-mantle.<리전>.api.aws/v1` 형식을 사용합니다.
- 두 형식 모두 HTTPS, 단일 리전 레이블, 고정 경로만 허용합니다. 사용자 정보, query, fragment, 명시적 port, 다른 AWS 서비스나 추가 host 레이블은 거부합니다.

키는 실제 인증 요청이 성공한 뒤에만 저장됩니다. Bedrock 모델은 여러 개를 차례로 확인해 저장할 수 있으며, 랜딩 페이지에는 키나 Endpoint 없이 확인된 모델 ID 목록만 표시됩니다. 화면에는 저장된 키 전체를 다시 표시하지 않습니다. 키를 소스, 이슈, 로그에 붙여 넣지 마세요.

## 사용 방법

1. 랜딩 페이지에서 설정에서 확인한 모델 목록 중 사용할 모델을 선택합니다.
2. 필요한 결과 유형으로 **리포트 만들기** 또는 **종합 분석**을 선택합니다.
3. 미국 증권 티커나 질문을 한국어로 입력합니다.
4. 제안된 조사 범위를 검토합니다. 필요한 내용을 자유롭게 적어 계획을 다시 만들 수 있습니다.
5. **이 계획으로 분석**을 눌러 승인합니다.
6. 분석이 끝나면 `리서치 검토가 완료되었습니다` 대시보드에서 승인된 계획, 조사 완료·실패·제한·건너뜀, 평가 채택·거부·확인되지 않음의 개수를 확인합니다. 각 카드를 누르면 원문, 상태와 사유, 연결된 계획 단계, 평가 주체·단계와 출처를 볼 수 있습니다.
7. 리포트 만들기는 **리서치 보고서 생성**, 종합 분석은 **종합 보고서 생성**을 누릅니다. 이 버튼을 누르기 전에는 보고서 본문과 PDF가 열리지 않습니다.
8. 생성된 한국어 결과와 번호가 붙은 인용 자료를 확인합니다. 평가에서 거부된 결과는 원래 섹션에 취소선으로 남고, 확인되지 않은 결과는 보고서 아래 `확인되지 않은 항목`에 모입니다.
9. **PDF 출력**을 눌러 A4 결과물을 받습니다. 설정에서 표지와 승인된 조사 범위 포함 여부를 고를 수 있습니다.
10. 후속 질문도 새 계획을 확인하고 승인한 뒤 같은 검토와 생성 절차를 거칩니다.

### 고정 보고서 형식

- **리포트 만들기**는 형식 A 증권사 리서치 보고서로 만듭니다. 기업·티커·기준일·검증 모델, 핵심 지표, 투자 의견, 상승 요인, 핵심 위험, 출처 순서를 고정합니다.
- **종합 분석**은 형식 C 기업 심층 분석으로 만듭니다. 요약, 기업 및 비즈니스 모델, 산업 및 경쟁, 실적 및 재무 상태, 가치 평가, 주가 및 기술적 분석, 촉매 및 위험, 모니터링 지표, 출처 순서를 고정합니다.

현재 보고서는 schema version 2로 검증합니다. 과거 작업 기록의 semantic `APPROVED`는 코드 변경에 대한 독립 검토 승인이며, 조사 finding이 모두 채택되었다는 뜻이 아닙니다. 계획 실행 상태는 실제 이벤트에서 승인·완료·실패·제한·건너뜀으로 파생하고, 조사 결과는 근거·인용·계획 연결을 검사해 `accepted`(평가 채택), `rejected`(평가 거부), `unverified`(확인되지 않음)로 분류합니다. 모델은 자신의 주장을 채택으로 선언할 수 없습니다. 승인 순간 계획 단계에는 고정 ID를 부여하며, 실행 중 문구나 범위가 달라지면 기존 단계로 자동 치환하지 않고 수정된 계획을 다시 승인하도록 안내합니다. 화면 역할명은 기업 분석, 가격·정량 분석, 거시환경 분석, 위험 분석, 시나리오·논지 검증, 보고서 구성으로 통일합니다. 사용자가 표현한 “조사자에 의해 거부된 계획”은 제품에서 계획 실패와 구분해 **조사된 결과 중 평가 단계에서 거부된 항목**으로 표시하며, 거부한 평가 주체·단계와 사유를 함께 보여 줍니다.

평가 채택 항목은 형식 A/C의 고정 섹션에 정상 표시합니다. 평가 거부 항목은 원문을 삭제하지 않고 원래 섹션에 취소선으로 남기며, 화면에서는 hover·키보드 focus·touch click으로 전체 원문, 거부 사유, 평가 주체·단계와 출처를 확인할 수 있습니다. PDF에는 취소선과 사유·단계를 함께 적습니다. 확인되지 않은 항목은 일반 섹션에서 빼고 보고서 맨 아래 `확인되지 않은 항목`에 사유, 출처, 계획 단계와 함께 한 번만 모읍니다. 브라우저와 PDF는 같은 최종 판정 payload와 citation mapping을 사용합니다.

승인한 분석이 성공적으로 끝나도 보고서를 바로 공개하지 않습니다. 먼저 대시보드를 표시하고, 사용자가 보고서 생성 버튼을 눌러야 보고서와 PDF를 사용할 수 있습니다. 취소되거나 실패한 실행은 대시보드나 보고서를 만들지 않습니다. 모든 회사명·모델 응답·판정 사유·출처 텍스트는 일반 텍스트로만 처리하고, 출처 값을 링크로 열지 않습니다. 형식 B는 제공하지 않습니다. 현재 필드, 순서, 판정 규칙과 상태 전이는 [리서치 판정 및 구조화 보고서 계약 v2](docs/report-contract-v2.md)에 정리되어 있습니다. 과거 schema v1의 의미는 [구조화 보고서 계약 v1](docs/report-contract-v1.md)에 보존되어 있습니다.

완료된 리서치는 현재 실행 프로세스에서 최근 20개까지 유지됩니다. 이 범위 안에서 후속 질문과 PDF 출력을 사용할 수 있으며, 오래된 항목은 메모리와 상태 폴더의 엔진 세션에서 함께 제거됩니다. 후속 질문의 문맥을 유지하기 위해 질문·답변·도구 결과가 포함된 세션 원문을 실행 중 상태 폴더의 `sessions`에 소유자 전용 파일로 임시 저장합니다. 정상 종료할 때 현재 세션을 삭제하고, 비정상 종료로 남은 세션은 다음 실행을 시작할 때 삭제합니다.

PDF는 메모리에서 만들어져 브라우저로 전송됩니다. 애플리케이션 폴더나 상태 폴더에 보고서 파일을 저장하지 않습니다.

## 중지, 다시 시작, 업데이트, 제거

- **실행 상태 확인**: 같은 폴더에서 `./start status`를 실행합니다.
- **중지**: 같은 폴더에서 `./start stop`을 실행합니다. 이 명령은 해당 `start`가 기록한 PID와 소유 토큰을 확인한 프로세스만 종료합니다.
- **다시 시작**: `./start stop`이 끝난 뒤 `./start`를 실행합니다. 기존 `.venv`를 재사용합니다.
- **업데이트**: 새 Release 압축을 새 폴더에 풀고 실행합니다. 필요한 설정을 유지하려면 아래 상태 폴더를 그대로 둡니다.
- **프로그램 제거**: 압축을 푼 애플리케이션 폴더를 삭제합니다.
- **키·설정·남은 세션 기록까지 제거**: 프로그램을 중지한 뒤 상태 폴더도 삭제합니다.

상태 위치: `~/Library/Application Support/TradingAgents Web`

v1.0은 기존 설치의 상태와 실행 도구를 그대로 사용하기 위해 내부 호환 식별자를 유지합니다. macOS 상태 폴더 `~/Library/Application Support/TradingAgents Web`, 다른 Unix 계열의 XDG 하위 폴더 `tradingagents-web`, 로그 `tradingagents-web.log`, 엔진 실행 파일 `tradingagents-web-engine`, 요청 헤더 `X-TradingAgents-Web-Request`는 제품 표시 이름과 Release 압축 파일 이름이 바뀌어도 변경되지 않습니다.

## 보안과 개인정보 보호

서버는 고정 주소 **`127.0.0.1:8765`에만** 연결됩니다. 다른 컴퓨터에서 접근하도록 공개하는 옵션은 없습니다. 요청 본문과 API 키를 로그에 기록하지 않으며, 브라우저의 `localStorage`나 `sessionStorage`에도 저장하지 않습니다. 키 파일과 실행 중 필요한 세션 파일은 사용자 전용 상태 폴더에 소유자 전용 권한으로 저장됩니다. 세션 파일에는 질문, 답변, 에이전트 이벤트와 도구 결과가 포함될 수 있으며, 위의 최근 20개 수명 주기에 따라 삭제됩니다. 즉시 지우려면 프로그램을 중지한 뒤 상태 폴더를 삭제하세요.

`./start`와 `./start.sh`는 패키지 실행 시 `PATH`를 `/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin`으로 고정하고, 자식 프로세스에는 홈·임시 폴더·locale, 브라우저 제어, 상태 폴더와 검증된 `TRADINGAGENTS_PROVIDER_COORDINATION=enforce|observe|off`만 전달합니다. proxy, package-manager, 동적 로더와 테스트 전용 환경 변수는 전달하지 않습니다. `TRADINGAGENTS_WEB_ENGINE_SELF_TEST`와 `TRADINGAGENTS_WEB_TEST_ALLOW_ENDPOINT`는 Release 실행 동작을 바꾸지 않습니다. 결정적 테스트는 소스의 명시적 테스트 harness만 사용합니다.

질문과 필요한 시장 요청은 선택한 Tauric 및 Amazon Bedrock 서비스로 전송될 수 있습니다. 각 서비스의 개인정보 처리 및 데이터 사용 조건을 확인하세요. 공용 또는 함께 쓰는 컴퓨터에서는 사용하지 마세요.

### Tauric 요청 조정

엔진은 기본적으로 실제 Tauric HTTP 요청을 정확한 60초 구간당 최대 48회, 요청 사이 최소 1,250ms로 조정합니다. 같은 프로세스의 main, Equity, Macro, Quant, Risk 에이전트가 하나의 조정기를 공유하며, 같은 컴퓨터에서 같은 상태 폴더를 쓰는 엔진 프로세스는 소유자 전용 파일로 요청 구간과 429 대기 시간을 공유합니다. 파일에는 API 키, 계정 ID 원문, 질문, 요청 인자, URL 또는 출처 내용이 저장되지 않습니다.

이 로컬 조정은 다른 컴퓨터나 다른 Tauric 클라이언트를 제어하지 못합니다. 여러 컴퓨터가 같은 계정을 쓰면 각 컴퓨터의 목표치를 더 낮춰야 합니다. 터미널 CLI에서는 `config.json`의 `dataCoordination`에서 검증된 범위 안의 목표치와 대기 설정을 조정할 수 있습니다. 목표치는 분당 1~50회, 구간은 1,000~300,000ms, 요청 간격은 0ms부터 해당 구간까지, 재시도는 0~3회로 제한되며 이 범위를 벗어난 값은 적용하지 않습니다. Web 앱은 안전한 기본 목표치와 대기 설정을 사용합니다. 두 실행 방식 모두 긴급 운영 모드 `TRADINGAGENTS_PROVIDER_COORDINATION=enforce|observe|off`를 사용할 수 있습니다. 기본값은 `enforce`입니다. `observe`는 대기하지 않고 관측만 하며, 목적이 분명한 kill switch인 `off`는 기존의 조정되지 않은 동작을 유지하므로 Tauric 429가 다시 늘 수 있습니다.

**GitHub Pages는 이 애플리케이션의 런타임이 아닙니다.** GitHub Pages는 FastAPI 백엔드와 로컬 엔진을 실행할 수 없습니다. 이 프로젝트를 외부 네트워크에 그대로 배포하거나 포트를 공개하지 마세요.

보안 문제는 공개 이슈 대신 [SECURITY.md](SECURITY.md)의 절차로 알려 주세요.

## 체크섬 확인

Release 파일과 같은 위치에서 실행합니다.

```sh
shasum -a 256 -c SHA256SUMS
```

다운로드한 zip의 결과가 `OK`가 아니면 실행하지 말고 다시 받으세요.

## 문제 해결

### Python 3.11을 찾지 못했습니다

`python3 --version`을 확인하고 위의 설치/업그레이드 절차를 따릅니다. 오래된 `.venv`가 있으면 애플리케이션 폴더 안의 `.venv`만 삭제한 뒤 다시 실행합니다.

### 포트 8765를 사용할 수 없습니다

이미 백그라운드로 실행 중이면 `./start status`로 확인하고 `./start stop`으로 종료합니다. PID 파일이 오래되었으면 `status` 또는 다음 `start`가 안전하게 정리합니다. 다른 프로그램이 포트를 사용하면 `start`는 그 프로세스를 종료하지 않고 실패합니다. 포트 변경은 지원하지 않습니다. macOS에서 다음 명령으로 확인할 수 있습니다.

```sh
lsof -nP -iTCP:8765 -sTCP:LISTEN
```

### 키 연결 확인이 실패합니다

키 앞뒤 공백, Bedrock 리전과 Endpoint, 모델 사용 권한, 네트워크 연결을 확인합니다. 실패한 후보 키는 저장하지 않습니다.

### macOS가 `start.command` 실행을 막습니다

Release 엔진은 **ad-hoc 서명**만 되어 있고 **Apple Developer ID 서명과 notarization이 없습니다**. 따라서 체크섬이 맞아도 다른 Mac에서 내려받은 파일은 Gatekeeper가 실행을 막을 수 있습니다. 다운로드 출처와 체크섬을 먼저 확인한 뒤 Finder의 **개인정보 보호 및 보안** 안내를 따르거나 터미널에서 `./start`를 실행하세요. 보안 기능을 전역으로 끄지 마세요. 이 제한은 현재 배포 방식의 알려진 한계입니다.

### 분석 엔진이 없다고 표시됩니다

macOS Apple Silicon용 Release가 맞는지 확인하세요. v1.0.0은 Intel Mac이나 Linux용 실행 파일을 제공하지 않습니다. Release는 외부 `tradingagents` 명령을 검색하거나 사용하지 않습니다.

## 소스에서 개발 및 재빌드

처음 실행의 Python 설치는 `requirements.lock`의 exact version만 사용하며 `charset-normalizer==3.5.3`도 직접 고정합니다. 이 설치는 ZIP을 만든 뒤 package index에서 내려받으므로 ZIP 체크섬 경계 밖에 있습니다. 소스 엔진 lock은 `yahoo-finance2@4.0.6` → `@modelcontextprotocol/sdk@1.32.2` → `cross-spawn@7.1.1`을 사용합니다.

소스 체크아웃에서만 **Node.js 22 이상**과 npm이 필요합니다. Release 사용자는 Node.js가 필요하지 않습니다.

```sh
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.lock -r requirements-dev.lock
npm --prefix engine ci --ignore-scripts --no-audit
node engine/node_modules/bun/install.js
npm --prefix engine run check
npm --prefix engine run compile -- --target current
./start
```

전체 테스트는 다음처럼 실행합니다.

```sh
.venv/bin/pytest -q
shellcheck start start.sh start.command scripts/ensure_engine.sh
.venv/bin/ruff check app tests scripts
```

Release 아카이브를 현재 플랫폼용으로 재빌드하려면 엔진 컴파일 뒤 다음 명령을 사용합니다.

```sh
.venv/bin/python scripts/build_release.py --target current
```

엔진 실행 파일은 현재 플랫폼용으로 소스에서 만들며, Release 아카이브에서는 빌드하지 않습니다.

## 저장소 계보와 출처

이 프로젝트는 새 저장소로 분리하지 않고 [`shkang-kr/TradingAgents-KR`](https://github.com/shkang-kr/TradingAgents-KR) 저장소에서 계속 발전합니다. 확인된 계보는 다음과 같습니다.

1. [`TauricResearch/TradingAgents`](https://github.com/TauricResearch/TradingAgents) v1.0.2, commit `647ae8b7dde9571767a466cae08fe4290ef58f22`. 현재 vendored 소스의 OpenAI Responses API 작업은 후속 commit `f151375bc429f185b7a0015346174935c895df95`로 확인했습니다.
2. [`malda231125/TradingAgents-KR`](https://github.com/malda231125/TradingAgents-KR)의 한국 시장 적응 revision `ce0aa456419800c29325516f984fc55a9a8f14dd`
3. `shkang-kr/TradingAgents-KR`에서 같은 revision으로 이어진 한국 저장소 단계
4. 같은 `shkang-kr/TradingAgents-KR` 저장소에서 진행한 Web 재개발. Merge commit `b8e903b34b70bf39ed1dcb1cbdfd804b906da43d`의 두 번째 부모가 위 한국 revision입니다.

현재 Web 런타임은 Tauric TypeScript 소스를 별도로 vendoring하고 수정합니다. 확인된 자료만으로는 한국 부모 revision의 Python 런타임 파일이 현재 Web 런타임에 포함되었다고 말할 수 없습니다. 또한 한국 revision은 Git root commit이므로 Tauric 저장소와 공유하는 Git ancestry가 없고, 한국 적응에 사용한 정확한 Tauric commit도 기록하지 않습니다. 두 한국 공개 저장소에서 같은 revision ID가 확인되어 내용이 같다는 점은 확인할 수 있지만, GitHub의 fork 계정 메타데이터까지 독립적으로 증명하지는 않습니다. 고정 revision, 변경 파일 구분, 원문 보존 자료는 [NOTICE](NOTICE)와 [THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES)에 적었습니다.

## 라이선스

이 저장소는 [Apache License 2.0](LICENSE)으로 배포됩니다. Tauric TradingAgents 파생 소스, 한국 시장 적응 저장소 단계, 새 Web 재개발의 구분과 변경 내역은 [NOTICE](NOTICE)에 있습니다. 한국 부모 revision의 `LICENSE`, `NOTICE.md`, `CREDITS.md` 원문과 Tauric 라이선스, Nanum Gothic, Bun 1.4.5 런타임, 독립 실행 엔진에 실제로 번들된 npm 패키지의 버전·출처·라이선스 원문은 [THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES)에 포함됩니다.
