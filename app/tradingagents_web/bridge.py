# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any


class BridgeError(RuntimeError):
    pass


class EngineBridge:
    def __init__(self, home: Path, executable: Path | None = None) -> None:
        root = Path(__file__).resolve().parents[2]
        self.home = home
        self.executable = executable or root / "engine" / "dist-bin" / "tradingagents-web-engine"

    def _request(self, payload: dict[str, Any], secret: str) -> dict[str, Any]:
        environment = os.environ.copy()
        environment["TRADINGAGENTS_WEB_HOME"] = str(self.home)
        try:
            process = subprocess.run(
                [str(self.executable)],
                input=json.dumps(payload, ensure_ascii=False) + "\n",
                text=True,
                capture_output=True,
                timeout=25,
                check=False,
                env=environment,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise BridgeError("엔진 확인 요청을 완료하지 못했습니다") from error
        if secret in process.stdout or secret in process.stderr:
            raise BridgeError("엔진이 비밀 값을 출력했습니다")
        lines = [line for line in process.stdout.splitlines() if line.strip()]
        if process.returncode != 0 or len(lines) != 1:
            raise BridgeError("엔진 확인 요청이 실패했습니다")
        try:
            response = json.loads(lines[0])
        except json.JSONDecodeError as error:
            raise BridgeError("엔진 응답을 읽지 못했습니다") from error
        if not isinstance(response, dict) or response.get("ok") is not True:
            raise BridgeError("자격 증명을 확인하지 못했습니다")
        return response

    def verify_tauric(self, candidate: str) -> None:
        self._request({"command": "verify-tauric", "candidate": candidate}, candidate)

    def verify_model(self, candidate: str, base_url: str, model: str) -> None:
        self._request(
            {
                "command": "verify-model",
                "candidate": candidate,
                "baseURL": base_url,
                "model": model,
            },
            candidate,
        )
