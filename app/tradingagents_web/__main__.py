# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

import uvicorn

from .app import HOST, PORT


def main() -> None:
    uvicorn.run(
        "tradingagents_web.app:create_app",
        factory=True,
        host=HOST,
        port=PORT,
        access_log=False,
    )


if __name__ == "__main__":
    main()
