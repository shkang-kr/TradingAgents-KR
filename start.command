#!/bin/sh
# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
set -eu

PATH='/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'
export PATH
ROOT_DIR=$(CDPATH='' cd -- "$(/usr/bin/dirname -- "$0")" && pwd)
exec "$ROOT_DIR/start"
