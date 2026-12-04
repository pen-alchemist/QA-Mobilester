from __future__ import annotations

import hmac
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ..model import Platform
from ..schema import step_from_dict
from .appium import AppiumAdapter, AppiumError
from .security import pairing_token


class ApplicationPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    name: str
    package_name: str | None = Field(default=None, alias="packageName")
    bundle_id: str | None = Field(default=None, alias="bundleId")
    activity: str | None = None


class SessionPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    platform: Platform
    application: ApplicationPayload
    appium_url: str = Field(default="http://127.0.0.1:4723", alias="appiumUrl")
    device_name: str = Field(default="QA Mobilester", alias="deviceName")
    udid: str | None = None


class ActionPayload(BaseModel):
    step: dict[str, Any]
    secrets: dict[str, str] = Field(default_factory=dict)


def create_app(token: str | None = None, adapter: AppiumAdapter | None = None) -> FastAPI:
    expected_token = token or pairing_token()[0]
    appium = adapter or AppiumAdapter()
    app = FastAPI(title="QA Mobilester Host Bridge", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.appium = appium

    @app.middleware("http")
    async def authenticate(request: Request, call_next):
        if request.url.path != "/health":
            authorization = request.headers.get("Authorization", "")
            supplied = authorization.removeprefix("Bearer ") if authorization.startswith("Bearer ") else ""
            if not supplied or not hmac.compare_digest(supplied, expected_token):
                return JSONResponse(status_code=401, content={"detail": "Valid bearer pairing token required"})
        return await call_next(request)

    @app.exception_handler(AppiumError)
    async def appium_error(_request: Request, error: AppiumError):
        return JSONResponse(status_code=502, content={"detail": str(error)})

    @app.exception_handler(ValueError)
    async def value_error(_request: Request, error: ValueError):
        return JSONResponse(status_code=400, content={"detail": str(error)})

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": "1.0.0"}

    @app.get("/v1/devices")
    async def devices(appium_url: str = Query(default="http://127.0.0.1:4723", alias="appiumUrl")) -> dict[str, Any]:
        return await appium.devices(appium_url)

    @app.get("/v1/sessions")
    async def sessions() -> list[dict[str, str]]:
        return [{"id": session.id, "platform": session.platform.value, "appiumSession": session.appium_session} for session in appium.sessions.values()]

    @app.post("/v1/sessions", status_code=201)
    async def create_session(payload: SessionPayload) -> dict[str, str]:
        session = await appium.create_session(payload.platform, payload.application.model_dump(by_alias=True, exclude_none=True), appium_url=payload.appium_url, device_name=payload.device_name, udid=payload.udid)
        return {"id": session.id, "platform": session.platform.value, "appiumSession": session.appium_session}

    @app.delete("/v1/sessions/{identifier}", status_code=204)
    async def close_session(identifier: str) -> None:
        await appium.close_session(identifier)

    @app.post("/v1/sessions/{identifier}/actions")
    async def execute_action(identifier: str, payload: ActionPayload) -> dict[str, Any]:
        step = step_from_dict(payload.step)
        return await appium.execute(identifier, step, payload.secrets)

    return app
