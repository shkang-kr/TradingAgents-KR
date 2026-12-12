#!/bin/sh
# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT_DIR"

if [ ! -x .venv/bin/python ]; then
    printf '%s\n' '먼저 Python 3.11 가상 환경을 .venv에 만드세요.' >&2
    exit 1
fi

npm --prefix engine run check
.venv/bin/python -m ruff check app tests scripts
.venv/bin/python -m pytest -q
if command -v shellcheck >/dev/null 2>&1; then
    shellcheck start start.sh start.command scripts/ensure_engine.sh scripts/verify.sh
else
    printf '%s\n' 'shellcheck is unavailable; shell syntax checks will still run.'
fi
sh -n start start.sh start.command scripts/ensure_engine.sh scripts/verify.sh
printf '%s\n' 'source verification: PASS'
