# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import os
import sys
from pathlib import Path


def state_home() -> Path:
    configured = os.environ.get("TRADINGAGENTS_WEB_HOME")
    if configured:
        return Path(configured).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "TradingAgents Web"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "TradingAgents Web"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "tradingagents-web"
