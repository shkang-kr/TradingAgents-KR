# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, SecretStr, field_validator

from .private_file import read_private_json, write_private_json

MASK = "••••••••"


class TauricCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate: SecretStr = Field(min_length=8, max_length=4096)

    @field_validator("candidate")
    @classmethod
    def one_line(cls, value: SecretStr) -> SecretStr:
        if "\n" in value.get_secret_value() or "\r" in value.get_secret_value():
            raise ValueError("키는 한 줄이어야 합니다")
        return value


class ModelCandidate(TauricCandidate):
    base_url: HttpUrl
    model: str = Field(min_length=1, max_length=200)

    @field_validator("base_url")
    @classmethod
    def bedrock_only(cls, value: HttpUrl) -> HttpUrl:
        host = value.host or ""
        if value.scheme != "https" or not host.startswith(
            ("bedrock-runtime.", "bedrock-mantle.")
        ) or not host.endswith(".amazonaws.com"):
            raise ValueError("Amazon Bedrock HTTPS 엔드포인트만 사용할 수 있습니다")
        return value


class PdfPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    include_cover: bool = True
    include_approved_scope: bool = True


def _credential_profiles(credentials: dict[str, Any]) -> list[dict[str, str]]:
    profiles: list[dict[str, str]] = []
    stored = credentials.get("modelProfiles")
    if isinstance(stored, list):
        for profile in stored:
            if not isinstance(profile, dict):
                continue
            api_key = profile.get("apiKey")
            endpoint = profile.get("endpoint")
            model = profile.get("model")
            if all(isinstance(value, str) and value for value in (api_key, endpoint, model)):
                profiles.append({"apiKey": api_key, "endpoint": endpoint, "model": model})
    legacy = (credentials.get("model"), credentials.get("modelEndpoint"), credentials.get("modelName"))
    if all(isinstance(value, str) and value for value in legacy):
        profiles.append({"apiKey": legacy[0], "endpoint": legacy[1], "model": legacy[2]})
    return profiles


def _settings_profiles(settings: dict[str, Any]) -> list[dict[str, str]]:
    profiles: list[dict[str, str]] = []
    stored = settings.get("model_profiles")
    if isinstance(stored, list):
        for profile in stored:
            if not isinstance(profile, dict):
                continue
            endpoint = profile.get("endpoint")
            model = profile.get("model")
            if isinstance(endpoint, str) and endpoint and isinstance(model, str) and model:
                profiles.append({"endpoint": endpoint, "model": model})
    endpoint = settings.get("model_endpoint")
    model = settings.get("model")
    if isinstance(endpoint, str) and endpoint and isinstance(model, str) and model:
        profiles.append({"endpoint": endpoint, "model": model})
    return profiles


class SettingsStore:
    def __init__(self, home: Path) -> None:
        self.home = home
        self.settings_path = home / "settings.json"
        self.credentials_path = home / "credentials.json"

    def public(self) -> dict[str, Any]:
        settings = read_private_json(self.settings_path) or {}
        credentials = read_private_json(self.credentials_path) or {}
        credential_profiles = _credential_profiles(credentials)
        models: list[str] = []
        for profile in _settings_profiles(settings):
            verified = any(
                credential["model"] == profile["model"]
                and credential["endpoint"] == profile["endpoint"]
                for credential in credential_profiles
            )
            if verified and profile["model"] not in models:
                models.append(profile["model"])
        return {
            "tauric": {
                "configured": isinstance(credentials.get("tauric"), str),
                "mask": MASK if isinstance(credentials.get("tauric"), str) else None,
            },
            "model": {
                "configured": bool(models),
                "mask": MASK if models else None,
                "models": models,
            },
            "pdf": self.pdf_preferences().model_dump(),
        }

    def pdf_preferences(self) -> PdfPreferences:
        settings = read_private_json(self.settings_path) or {}
        return PdfPreferences(
            include_cover=settings.get("pdf_include_cover", True),
            include_approved_scope=settings.get("pdf_include_approved_scope", True),
        )

    def save_pdf_preferences(self, preferences: PdfPreferences) -> None:
        settings = read_private_json(self.settings_path) or {}
        settings.update(
            pdf_include_cover=preferences.include_cover,
            pdf_include_approved_scope=preferences.include_approved_scope,
        )
        write_private_json(self.settings_path, settings)

    def research_model(self, selected_model: str) -> dict[str, Any] | None:
        settings = read_private_json(self.settings_path) or {}
        credentials = read_private_json(self.credentials_path) or {}
        metadata = next(
            (profile for profile in _settings_profiles(settings) if profile["model"] == selected_model),
            None,
        )
        if metadata is None:
            return None
        verified = any(
            profile["model"] == selected_model and profile["endpoint"] == metadata["endpoint"]
            for profile in _credential_profiles(credentials)
        )
        if not verified:
            return None
        return {"baseURL": metadata["endpoint"], "model": selected_model}

    def save_model_metadata(self, *, endpoint: str, model: str) -> None:
        settings = read_private_json(self.settings_path) or {}
        profiles = [profile for profile in _settings_profiles(settings) if profile["model"] != model]
        profiles.append({"endpoint": endpoint, "model": model})
        settings.pop("model_endpoint", None)
        settings.pop("model", None)
        settings["model_profiles"] = profiles
        write_private_json(self.settings_path, settings)
