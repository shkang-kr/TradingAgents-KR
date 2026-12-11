#!/bin/sh
# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
exec "$ROOT_DIR/start.sh"
