from __future__ import annotations

from typing import Any

import httpx

from ..schema import project_to_dict, step_to_dict


class BridgeError(RuntimeError):
    pass


class BridgeClient:
    def __init__(self, base_url: str, token: str, timeout: float = 90):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        headers = {"Authorization": f"Bearer {self.token}"}
        try:
            async with httpx.AsyncClient(timeout=self.timeout, headers=headers) as client:
                response = await client.request(method, self.base_url + path, **kwargs)
        except httpx.HTTPError as error:
            raise BridgeError(f"Bridge connection failed: {error}") from error
        if response.status_code == 204:
            return None
        try:
            data = response.json()
        except ValueError as error:
            raise BridgeError(f"Bridge returned an invalid response ({response.status_code})") from error
        if response.is_error:
            raise BridgeError(data.get("detail", f"Bridge error {response.status_code}"))
        return data

    async def health(self) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(self.base_url + "/health")
            response.raise_for_status()
            return response.json()

    async def devices(self, appium_url: str = "http://127.0.0.1:4723") -> dict[str, Any]:
        return await self._request("GET", "/v1/devices", params={"appiumUrl": appium_url})

    async def create_session(self, project: Any, appium_url: str = "http://127.0.0.1:4723", udid: str | None = None) -> str:
        data = project_to_dict(project)
        result = await self._request("POST", "/v1/sessions", json={"platform": project.platform.value, "application": data["application"], "appiumUrl": appium_url, "udid": udid})
        return result["id"]

    async def execute(self, session: str, step: Any, secrets: dict[str, str] | None = None) -> dict[str, Any]:
        return await self._request("POST", f"/v1/sessions/{session}/actions", json={"step": step_to_dict(step), "secrets": secrets or {}})

    async def close_session(self, session: str) -> None:
        await self._request("DELETE", f"/v1/sessions/{session}")
