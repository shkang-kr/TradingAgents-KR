# TradingAgents Web

한국어 웹 UI를 위한 로컬 전용 TradingAgents 애플리케이션입니다. 현재 저장소는 보안 설정과 엔진 브리지 기반을 포함합니다.

## 개발 환경

- Python 3.11~3.13
- Node.js 22 이상
- npm
- Bun은 `npm --prefix engine ci --ignore-scripts` 후 고정된 패키지에서 설치됩니다.

```sh
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.lock -r requirements-dev.lock
npm --prefix engine ci --ignore-scripts
node engine/node_modules/bun/install.js
npm --prefix engine run check
npm --prefix engine run compile -- --target current
PYTHONPATH=app .venv/bin/python -m tradingagents_web
```

서버는 `127.0.0.1:8765`에서만 실행됩니다. API 키는 인증 요청이 성공한 뒤 사용자 전용 상태 디렉터리에 0600 권한으로 저장됩니다.
