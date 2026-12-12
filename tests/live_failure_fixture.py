# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

_FIXTURE_PATH = Path(__file__).parent / "fixtures" / "live-format-c-empty-report.json"


def live_failure_fixture() -> dict[str, Any]:
    return json.loads(_FIXTURE_PATH.read_text(encoding="utf-8"))


def captured_report(fixture: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(fixture["normalized_report"])
