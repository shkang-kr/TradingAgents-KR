# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
"""Minimal child-process environments for the packaged runtime."""

from __future__ import annotations

import os
from pathlib import Path

SAFE_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
COORDINATION_MODES = frozenset({"enforce", "observe", "off"})
PASSTHROUGH_NAMES = (
    "HOME",
    "TMPDIR",
    "TMP",
    "TEMP",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TZ",
)
BROWSER_NAMES = ("TRADINGAGENTS_WEB_NO_BROWSER", "TRADINGAGENTS_WEB_OPEN_BROWSER")


class RuntimeEnvironmentError(ValueError):
    """An intended operator setting is invalid."""


def child_environment(home: Path, *, include_browser: bool = False) -> dict[str, str]:
    environment = {"PATH": SAFE_PATH, "TRADINGAGENTS_WEB_HOME": str(home)}
    for name in PASSTHROUGH_NAMES:
        value = os.environ.get(name)
        if value:
            environment[name] = value
    if include_browser:
        for name in BROWSER_NAMES:
            value = os.environ.get(name)
            if value in {"0", "1"}:
                environment[name] = value
    coordination = os.environ.get("TRADINGAGENTS_PROVIDER_COORDINATION")
    if coordination:
        if coordination not in COORDINATION_MODES:
            raise RuntimeEnvironmentError(
                "TRADINGAGENTS_PROVIDER_COORDINATION must be enforce, observe, or off"
            )
        environment["TRADINGAGENTS_PROVIDER_COORDINATION"] = coordination
    return environment
