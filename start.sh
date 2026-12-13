#!/bin/sh
# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
set -eu

PATH='/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'
export PATH
unset TRADINGAGENTS_WEB_ENGINE_SELF_TEST TRADINGAGENTS_WEB_TEST_ALLOW_ENDPOINT
ROOT_DIR=$(CDPATH='' cd -- "$(/usr/bin/dirname -- "$0")" && pwd)
cd "$ROOT_DIR"

case "$#" in
    0) ;;
    2)
        if [ "$1" != '--managed' ]; then
            printf '%s\n' '사용법: ./start.sh [--managed TOKEN]' >&2
            exit 2
        fi
        case "$2" in
            ''|*[!0123456789abcdef]*)
                printf '%s\n' '관리 실행 토큰이 올바르지 않습니다.' >&2
                exit 2
                ;;
        esac
        ;;
    *)
        printf '%s\n' '사용법: ./start.sh [--managed TOKEN]' >&2
        exit 2
        ;;
esac

OS=$(/usr/bin/uname -s)
ARCH=$(/usr/bin/uname -m)
if [ -e "$ROOT_DIR/.git" ]; then
    case "$OS-$ARCH" in
        Darwin-arm64|Darwin-x86_64|Linux-x86_64|Linux-aarch64) ;;
        *)
            printf '지원하지 않는 운영체제 또는 CPU입니다: %s %s\n' "$OS" "$ARCH" >&2
            exit 1
            ;;
    esac
elif [ "$OS-$ARCH" != 'Darwin-arm64' ]; then
    printf '이 배포 파일은 macOS Apple Silicon 전용입니다: %s %s\n' "$OS" "$ARCH" >&2
    printf '%s\n' 'darwin-arm64용 GitHub Release 압축 파일은 다른 플랫폼에서 실행할 수 없습니다.' >&2
    exit 1
fi

python_is_311() {
    /usr/bin/env -i \
        PATH="$PATH" \
        HOME="${HOME:-}" \
        TMPDIR="${TMPDIR:-/tmp}" \
        LANG="${LANG:-C}" \
        "$1" -c 'import sys; raise SystemExit(sys.version_info[:2] != (3, 11))'
}

find_python() {
    for candidate in python3.11 python3; do
        if command -v "$candidate" >/dev/null 2>&1 && python_is_311 "$(command -v "$candidate")"; then
            command -v "$candidate"
            return 0
        fi
    done
    return 1
}

clean_python() {
    /usr/bin/env -i \
        PATH="$PATH" \
        HOME="${HOME:-}" \
        TMPDIR="${TMPDIR:-/tmp}" \
        LANG="${LANG:-C}" \
        LC_ALL="${LC_ALL:-}" \
        LC_CTYPE="${LC_CTYPE:-}" \
        TZ="${TZ:-}" \
        PIP_CONFIG_FILE=/dev/null \
        PIP_DISABLE_PIP_VERSION_CHECK=1 \
        "$@"
}

if [ -x "$ROOT_DIR/.venv/bin/python" ]; then
    PYTHON="$ROOT_DIR/.venv/bin/python"
    if ! clean_python "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info[:2] != (3, 11))'; then
        printf '%s\n' '.venv의 Python 버전은 3.11이어야 합니다.' >&2
        printf '%s\n' '.venv를 직접 삭제한 뒤 지원 버전으로 다시 실행하세요.' >&2
        exit 1
    fi
else
    if ! PYTHON=$(find_python); then
        printf '%s\n' 'Python 3.11을 찾지 못했습니다.' >&2
        printf '%s\n' 'README의 Python 설치/업그레이드 안내를 따른 뒤 다시 실행하세요.' >&2
        exit 1
    fi
    clean_python "$PYTHON" -m venv "$ROOT_DIR/.venv"
    PYTHON="$ROOT_DIR/.venv/bin/python"
fi

clean_python "$PYTHON" -m pip install --disable-pip-version-check -r "$ROOT_DIR/requirements.lock"
"$ROOT_DIR/scripts/ensure_engine.sh"

SERVER_PID=''
cleanup() {
    if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
        kill "$SERVER_PID" 2>/dev/null || true
        wait "$SERVER_PID" 2>/dev/null || true
    fi
}
on_signal() {
    cleanup
    exit 130
}
trap cleanup EXIT
trap on_signal INT TERM HUP

/usr/bin/env -i \
    PATH="$PATH" \
    HOME="${HOME:-}" \
    TMPDIR="${TMPDIR:-/tmp}" \
    LANG="${LANG:-C}" \
    LC_ALL="${LC_ALL:-}" \
    LC_CTYPE="${LC_CTYPE:-}" \
    TZ="${TZ:-}" \
    TRADINGAGENTS_WEB_HOME="${TRADINGAGENTS_WEB_HOME:-}" \
    TRADINGAGENTS_PROVIDER_COORDINATION="${TRADINGAGENTS_PROVIDER_COORDINATION:-}" \
    PYTHONPATH="$ROOT_DIR/app" \
    "$PYTHON" -m tradingagents_web &
SERVER_PID=$!

READY=0
ATTEMPT=0
while [ "$ATTEMPT" -lt 100 ]; do
    if ! kill -0 "$SERVER_PID" 2>/dev/null; then
        wait "$SERVER_PID" || true
        printf '%s\n' 'TradingAgents-KR Web 서버를 시작하지 못했습니다.' >&2
        exit 1
    fi
    if clean_python "$PYTHON" -c \
        'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8765/health", timeout=0.2).read()' \
        >/dev/null 2>&1; then
        READY=1
        break
    fi
    ATTEMPT=$((ATTEMPT + 1))
    /bin/sleep 0.1
done

if [ "$READY" -ne 1 ]; then
    printf '%s\n' '서버 준비 시간이 초과되었습니다.' >&2
    exit 1
fi

URL='http://127.0.0.1:8765/'
printf 'TradingAgents-KR Web이 %s 에서 실행 중입니다.\n' "$URL"
printf '%s\n' '종료하려면 Ctrl+C를 누르세요.'
if [ "${TRADINGAGENTS_WEB_NO_BROWSER:-0}" != '1' ] && [ "${TRADINGAGENTS_WEB_OPEN_BROWSER:-1}" != '0' ]; then
    if [ "$OS" = 'Darwin' ]; then
        /usr/bin/open "$URL" >/dev/null 2>&1 || true
    elif command -v xdg-open >/dev/null 2>&1; then
        xdg-open "$URL" >/dev/null 2>&1 || true
    fi
fi

wait "$SERVER_PID"
SERVER_PID=''
