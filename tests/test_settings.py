# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

import os
import stat
from pathlib import Path

import pytest
from endpoint_cases import ACCEPTED_ENDPOINTS, REJECTED_ENDPOINTS
from tradingagents_web.private_file import (
    UnsafeFileError,
    read_private_json,
    write_private_json,
)
from tradingagents_web.settings import ModelCandidate, SettingsStore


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


def test_public_settings_never_return_credentials_or_endpoints(tmp_path: Path) -> None:
    sentinel = "sentinel-secret-value"
    second_secret = "second-sentinel-secret"
    write_private_json(
        tmp_path / "credentials.json",
        {
            "tauric": sentinel,
            "modelProfiles": [
                {
                    "apiKey": sentinel,
                    "endpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
                    "model": "openai.gpt-5",
                },
                {
                    "apiKey": second_secret,
                    "endpoint": "https://bedrock-runtime.us-west-2.amazonaws.com/openai/v1",
                    "model": "openai.gpt-5-mini",
                },
            ],
        },
    )
    write_private_json(
        tmp_path / "settings.json",
        {
            "model_profiles": [
                {
                    "endpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
                    "model": "openai.gpt-5",
                },
                {
                    "endpoint": "https://bedrock-runtime.us-west-2.amazonaws.com/openai/v1",
                    "model": "openai.gpt-5-mini",
                },
            ]
        },
    )
    public = SettingsStore(tmp_path).public()
    assert sentinel not in repr(public)
    assert second_secret not in repr(public)
    assert "amazonaws.com" not in repr(public)
    assert public["tauric"]["mask"] == "••••••••"
    assert public["model"] == {
        "configured": True,
        "mask": "••••••••",
        "models": ["openai.gpt-5", "openai.gpt-5-mini"],
    }


def test_existing_gpt_5_6_sol_profile_remains_usable(tmp_path: Path) -> None:
    endpoint = "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1"
    model = "global.openai.gpt-5.6-sol"
    write_private_json(
        tmp_path / "credentials.json",
        {
            "modelProfiles": [
                {"apiKey": "sentinel-secret-value", "endpoint": endpoint, "model": model}
            ]
        },
    )
    write_private_json(
        tmp_path / "settings.json",
        {"model_profiles": [{"endpoint": endpoint, "model": model}]},
    )
    store = SettingsStore(tmp_path)
    assert store.public()["model"]["models"] == [model]
    assert store.research_model(model) == {"baseURL": endpoint, "model": model}


def test_bedrock_endpoint_policy_accepts_only_documented_forms() -> None:
    for endpoint in ACCEPTED_ENDPOINTS:
        candidate = ModelCandidate(
            candidate="sentinel-secret-value",
            base_url=endpoint,
            model="openai.gpt-5",
        )
        assert str(candidate.base_url).rstrip("/") == endpoint.rstrip("/")
    for endpoint in REJECTED_ENDPOINTS:
        with pytest.raises(ValueError):
            ModelCandidate(
                candidate="sentinel-secret-value",
                base_url=endpoint,
                model="openai.gpt-5",
            )


def test_research_model_is_bound_to_each_verified_profile(tmp_path: Path) -> None:
    write_private_json(
        tmp_path / "credentials.json",
        {
            "modelProfiles": [
                {
                    "apiKey": "sentinel-secret-value",
                    "endpoint": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
                    "model": "openai.gpt-5",
                },
                {
                    "apiKey": "second-sentinel-secret",
                    "endpoint": "https://bedrock-runtime.us-west-2.amazonaws.com/openai/v1",
                    "model": "openai.gpt-5-mini",
                },
            ]
        },
    )
    store = SettingsStore(tmp_path)
    store.save_model_metadata(
        endpoint="https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
        model="openai.gpt-5",
    )
    store.save_model_metadata(
        endpoint="https://bedrock-runtime.us-west-2.amazonaws.com/openai/v1",
        model="openai.gpt-5-mini",
    )
    assert store.research_model("openai.gpt-5") == {
        "baseURL": "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
        "model": "openai.gpt-5",
    }
    assert store.research_model("openai.gpt-5-mini") == {
        "baseURL": "https://bedrock-runtime.us-west-2.amazonaws.com/openai/v1",
        "model": "openai.gpt-5-mini",
    }
    assert store.research_model("openai.gpt-5-nano") is None
