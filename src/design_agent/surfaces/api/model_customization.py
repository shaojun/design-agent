"""Validate and persist the lead model without returning its credential over HTTP."""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable, Coroutine
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from dotenv import dotenv_values, set_key, unset_key
from fastapi import HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, SecretStr, field_validator

from design_agent.config import Settings
from design_agent.models.factory import resolve_model

MODEL = "DESIGN_AGENT_MODEL"
BASE_URL = "DESIGN_AGENT_MODEL_BASE_URL"
API_KEY = "DESIGN_AGENT_MODEL_API_KEY"


class ModelConfig(BaseModel):
    model: str
    base_url: str | None


class ModelUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=256)
    base_url: HttpUrl | None = None
    api_key: SecretStr = Field(min_length=1, max_length=4096)

    @field_validator("base_url")
    @classmethod
    def validate_endpoint(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value and (value.username or value.password or value.query or value.fragment):
            raise ValueError("Base URL must be an HTTP(S) endpoint without credentials or query")
        return value

    @field_validator("api_key")
    @classmethod
    def validate_key(cls, value: SecretStr) -> SecretStr:
        key = value.get_secret_value()
        if not key.isascii() or not key.isprintable() or " " in key or "${" in key:
            raise ValueError("API key must be a single token")
        return value


class ModelUpdateRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError:
                # Default validation errors include raw input, even for a malformed SecretStr.
                raise HTTPException(
                    422, "Expected model, optional HTTP(S) base_url and api_key"
                ) from None

        return handle


def read_model(path: Path, settings: Settings) -> ModelConfig:
    saved = {name.upper(): value for name, value in dotenv_values(path, interpolate=False).items()}
    return ModelConfig(
        model=saved.get(MODEL) or settings.model,
        base_url=(saved.get(BASE_URL) or None) if BASE_URL in saved else settings.model_base_url,
    )


def update_model(path: Path, settings: Settings, body: ModelUpdate) -> None:
    base_url = str(body.base_url).rstrip("/") if body.base_url is not None else None
    candidate = settings.model_copy(update={"model": body.model, "model_base_url": base_url})
    try:
        model = resolve_model(candidate).spec
    except ValueError:
        raise HTTPException(
            422, "Choose a registered vision model and an endpoint and effort it supports"
        ) from None
    if model.provider == "scripted" or (base_url and model.provider not in {"openai", "anthropic"}):
        raise HTTPException(422, "This model does not support the supplied endpoint configuration")
    updates = {
        MODEL: str(model),
        BASE_URL: base_url or "",
        API_KEY: body.api_key.get_secret_value(),
    }
    exported = {name.upper(): value for name, value in os.environ.items()}
    if any(name in exported and exported[name] != value for name, value in updates.items()):
        raise HTTPException(409, "Update the model variables supplied by the process manager")
    path = path.resolve()
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        draft = Path(temporary.name)
    try:
        if path.is_file():
            shutil.copyfile(path, draft)
        # Settings treats keys case-insensitively, while python-dotenv edits exact spellings.
        for name in dotenv_values(draft, interpolate=False):
            if name not in updates and name.upper() in updates:
                unset_key(draft, name)
        for name, value in updates.items():
            set_key(draft, name, value)
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)
