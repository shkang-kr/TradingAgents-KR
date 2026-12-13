#!/bin/sh
# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
set -eu

PATH='/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'
export PATH
ROOT_DIR=$(CDPATH='' cd -- "$(/usr/bin/dirname -- "$0")/.." && pwd)
ENGINE="$ROOT_DIR/engine/dist-bin/tradingagents-web-engine"

if [ -x "$ENGINE" ]; then
    exit 0
fi

if [ ! -d "$ROOT_DIR/.git" ]; then
    printf '%s\n' '이 배포 파일에 현재 플랫폼용 분석 엔진이 없습니다.' >&2
    printf '%s\n' '운영체제와 CPU에 맞는 GitHub Release 압축 파일을 다시 받으세요.' >&2
    exit 1
fi

if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
    printf '%s\n' '소스에서 분석 엔진을 만들려면 Node.js 22 이상과 npm이 필요합니다.' >&2
    exit 1
fi

NODE_MAJOR=$(node -p 'Number(process.versions.node.split(".")[0])')
case "$NODE_MAJOR" in
    ''|*[!0-9]*) NODE_MAJOR=0 ;;
esac
if [ "$NODE_MAJOR" -lt 22 ]; then
    printf '%s\n' '소스에서 분석 엔진을 만들려면 Node.js 22 이상이 필요합니다.' >&2
    exit 1
fi

printf '%s\n' '분석 엔진을 처음 한 번 빌드합니다.'
npm --prefix "$ROOT_DIR/engine" ci --ignore-scripts
node "$ROOT_DIR/engine/node_modules/bun/install.js"
npm --prefix "$ROOT_DIR/engine" run compile -- --target current

if [ ! -x "$ENGINE" ]; then
    printf '%s\n' '분석 엔진 빌드가 완료되지 않았습니다.' >&2
    exit 1
fi
