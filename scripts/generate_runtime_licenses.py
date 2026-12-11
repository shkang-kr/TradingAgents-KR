#!/usr/bin/env python3
# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
"""Generate the reviewed license inventory for modules bundled into the engine."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engine"
LICENSE_ROOT = ROOT / "THIRD_PARTY_LICENSES"
PACKAGE_LICENSES = LICENSE_ROOT / "npm"


def package_name(module_path: str) -> str | None:
    marker = "node_modules/"
    if marker not in module_path:
        return None
    parts = module_path.split(marker, 1)[1].split("/")
    return "/".join(parts[:2]) if parts[0].startswith("@") else parts[0]


def repository_url(value: Any) -> str | None:
    if isinstance(value, str):
        url = value
    elif isinstance(value, dict) and isinstance(value.get("url"), str):
        url = value["url"]
    else:
        return None
    url = url.removeprefix("git+").removesuffix(".git")
    if url.startswith("git@github.com:"):
        return "https://github.com/" + url.removeprefix("git@github.com:")
    if url.startswith("ssh://git@github.com/"):
        return "https://github.com/" + url.removeprefix("ssh://git@github.com/")
    if url.startswith("git://github.com/"):
        return "https://github.com/" + url.removeprefix("git://github.com/")
    if url.startswith("github:"):
        return "https://github.com/" + url.removeprefix("github:")
    if "://" not in url and url.count("/") == 1:
        return "https://github.com/" + url
    return url


def license_source(package: Path, expression: str) -> Path:
    candidates = sorted(
        path
        for path in package.iterdir()
        if path.is_file() and path.name.lower().startswith(("license", "copying", "notice"))
    )
    if candidates and (candidates[0].stat().st_size >= 500 or expression != "Apache-2.0"):
        return candidates[0]
    if expression == "Apache-2.0":
        return ROOT / "LICENSE"
    raise FileNotFoundError(f"no license text for {package.name} ({expression})")


def generate() -> list[dict[str, str]]:
    subprocess.run(["npm", "--prefix", "engine", "run", "build"], cwd=ROOT, check=True)
    bun = ENGINE / "node_modules" / ".bin" / "bun"
    with tempfile.TemporaryDirectory(prefix="tradingagents-license-") as temporary_name:
        temporary = Path(temporary_name)
        metafile = temporary / "metafile.json"
        subprocess.run(
            [
                str(bun),
                "build",
                "engine/dist/src/bridge.js",
                "--target=bun",
                f"--metafile={metafile}",
                f"--outfile={temporary / 'engine.js'}",
            ],
            cwd=ROOT,
            check=True,
        )
        metadata = json.loads(metafile.read_text(encoding="utf-8"))

    names = sorted(
        name
        for name in {package_name(path) for path in metadata["inputs"]}
        if name is not None
    )
    PACKAGE_LICENSES.mkdir(parents=True, exist_ok=True)
    inventory: list[dict[str, str]] = []
    for name in names:
        package = ENGINE / "node_modules" / name
        package_json = json.loads((package / "package.json").read_text(encoding="utf-8"))
        version = package_json["version"]
        expression = package_json["license"]
        filename = f"{name.replace('@', '').replace('/', '__')}-{version}-LICENSE.txt"
        source = license_source(package, expression)
        destination = PACKAGE_LICENSES / filename
        shutil.copyfile(source, destination)
        entry = {
            "name": name,
            "version": version,
            "license": expression,
            "license_file": f"npm/{filename}",
        }
        repository = repository_url(package_json.get("repository"))
        if repository:
            entry["source"] = repository
        inventory.append(entry)

    (LICENSE_ROOT / "runtime-packages.json").write_text(
        json.dumps({"bun": "1.4.5", "packages": inventory}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return inventory


if __name__ == "__main__":
    packages = generate()
    print(f"recorded {len(packages)} bundled npm packages")
