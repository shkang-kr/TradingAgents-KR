# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

import os
import stat
from pathlib import Path

import pytest
from tradingagents_web.private_file import (
    UnsafeFileError,
    read_private_json,
    write_private_json,
)
from tradingagents_web.settings import SettingsStore


def test_private_json_uses_owner_only_modes(tmp_path: Path) -> None:
    home = tmp_path / "state"
    path = home / "settings.json"
    write_private_json(path, {"model": "openai.gpt-5"})
    assert stat.S_IMODE(home.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert read_private_json(path) == {"model": "openai.gpt-5"}


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode checks")
def test_wide_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "credentials.json"
    write_private_json(path, {"model": "secret-value"})
    path.chmod(0o644)
    with pytest.raises(UnsafeFileError):
        read_private_json(path)
    with pytest.raises(UnsafeFileError):
        write_private_json(path, {"model": "replacement"})


def test_symlink_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "target.json"
    target.write_text("{}", encoding="utf-8")
    link = tmp_path / "credentials.json"
    link.symlink_to(target)
    with pytest.raises(UnsafeFileError):
        read_private_json(link)
    with pytest.raises(UnsafeFileError):
        write_private_json(link, {"model": "replacement"})


def test_public_settings_never_return_credentials(tmp_path: Path) -> None:
    sentinel = "sentinel-secret-value"
    write_private_json(
        tmp_path / "credentials.json",
        {
            "tauric": sentinel,
            "model": sentinel,
            "modelEndpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
            "modelName": "openai.gpt-5",
        },
    )
    write_private_json(
        tmp_path / "settings.json",
        {
            "model_endpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
            "model": "openai.gpt-5",
        },
    )
    public = SettingsStore(tmp_path).public()
    assert sentinel not in repr(public)
    assert public["tauric"]["mask"] == "••••••••"
    assert public["model"]["mask"] == "••••••••"


def test_research_model_is_bound_to_verified_metadata(tmp_path: Path) -> None:
    write_private_json(
        tmp_path / "credentials.json",
        {
            "model": "sentinel-secret-value",
            "modelEndpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
            "modelName": "openai.gpt-5",
        },
    )
    write_private_json(
        tmp_path / "settings.json",
        {
            "model_endpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
            "model": "openai.gpt-5",
        },
    )
    store = SettingsStore(tmp_path)
    assert store.research_model("openai.gpt-5") == {
        "baseURL": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
        "model": "openai.gpt-5",
    }
    assert store.research_model("openai.gpt-5-mini") is None
