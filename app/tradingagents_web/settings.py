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


class SettingsStore:
    def __init__(self, home: Path) -> None:
        self.home = home
        self.settings_path = home / "settings.json"
        self.credentials_path = home / "credentials.json"

    def public(self) -> dict[str, Any]:
        settings = read_private_json(self.settings_path) or {}
        credentials = read_private_json(self.credentials_path) or {}
        model_configured = (
            isinstance(credentials.get("model"), str)
            and isinstance(settings.get("model"), str)
            and credentials.get("modelName") == settings.get("model")
            and credentials.get("modelEndpoint") == settings.get("model_endpoint")
        )
        return {
            "tauric": {
                "configured": isinstance(credentials.get("tauric"), str),
                "mask": MASK if isinstance(credentials.get("tauric"), str) else None,
            },
            "model": {
                "configured": model_configured,
                "mask": MASK if model_configured else None,
                "endpoint": settings.get("model_endpoint"),
                "model": settings.get("model"),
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
        endpoint = settings.get("model_endpoint")
        verified_model = settings.get("model")
        if (
            not isinstance(credentials.get("model"), str)
            or not isinstance(endpoint, str)
            or not isinstance(verified_model, str)
            or selected_model != verified_model
            or credentials.get("modelName") != verified_model
            or credentials.get("modelEndpoint") != endpoint
        ):
            return None
        return {"baseURL": endpoint, "model": verified_model}

    def save_model_metadata(self, *, endpoint: str, model: str) -> None:
        settings = read_private_json(self.settings_path) or {}
        settings.update(model_endpoint=endpoint, model=model)
        write_private_json(self.settings_path, settings)
