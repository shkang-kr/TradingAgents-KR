# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
"""Source-only deterministic server harness for release acceptance."""

from __future__ import annotations

import os
import sys
from pathlib import Path

release = Path(os.environ["TRADINGAGENTS_RELEASE_ROOT"]).resolve()
sys.path.insert(0, str(release / "app"))

import uvicorn
from tradingagents_web.app import HOST, PORT, create_app
from tradingagents_web.bridge import EngineBridge
from tradingagents_web.paths import state_home

bridge = EngineBridge(
    state_home(),
    executable=release / "engine" / "dist-bin" / "tradingagents-web-engine",
    test_harness=True,
)
app = create_app(verifier=bridge, research_engine=bridge)

if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT, access_log=False)
