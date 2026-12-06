from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from ..locators import locator_candidates
from ..model import Action, Platform, Step


class AppiumError(RuntimeError):
    pass


class InvalidSessionError(AppiumError):
    pass


@dataclass(slots=True)
class Session:
    id: str
    appium_session: str
    appium_url: str
    platform: Platform
    capabilities: dict[str, Any]


class AppiumAdapter:
    def __init__(self, timeout: float = 60, transport: httpx.AsyncBaseTransport | None = None):
        self.timeout = timeout
        self.transport = transport
        self.sessions: dict[str, Session] = {}

    async def _send(self, base_url: str, method: str, path: str, payload: dict[str, Any] | None = None, session: Session | None = None) -> Any:
        prefix = f"/session/{session.appium_session}" if session and session.appium_session else ""
        url = f"{base_url.rstrip('/')}{prefix}{path}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                response = await client.request(method, url, json=payload)
        except httpx.HTTPError as error:
            raise AppiumError(f"Cannot reach Appium at {base_url}: {error}") from error
        try:
            body = response.json()
        except ValueError as error:
            raise AppiumError(f"Appium returned a non-JSON response ({response.status_code})") from error
        value = body.get("value", body)
        if response.status_code >= 400:
            message = value.get("message", str(value)) if isinstance(value, dict) else str(value)
            if response.status_code == 404 and isinstance(value, dict) and value.get("error") == "invalid session id":
                raise InvalidSessionError(message)
            raise AppiumError(f"Appium {response.status_code}: {message}")
        return value

    async def create_session(self, platform: Platform, application: dict[str, Any], *, appium_url: str, device_name: str = "QA Mobilester", udid: str | None = None) -> Session:
        capabilities: dict[str, Any] = {
            "platformName": platform.value,
            "appium:automationName": "UiAutomator2" if platform == Platform.ANDROID else "XCUITest",
            "appium:deviceName": device_name, "appium:noReset": True, "appium:newCommandTimeout": 300,
        }
        if udid:
            capabilities["appium:udid"] = udid
        if platform == Platform.ANDROID:
            if not application.get("packageName"):
                raise AppiumError("Android packageName is required")
            capabilities["appium:appPackage"] = application["packageName"]
            if application.get("activity"):
                capabilities["appium:appActivity"] = application["activity"]
        else:
            if not application.get("bundleId"):
                raise AppiumError("iOS bundleId is required")
            capabilities["appium:bundleId"] = application["bundleId"]
        value = await self._send(appium_url, "POST", "/session", {"capabilities": {"alwaysMatch": capabilities}, "desiredCapabilities": capabilities})
        appium_session = value.get("sessionId") if isinstance(value, dict) else None
        if not appium_session:
            raise AppiumError("Appium did not return a session ID")
        session = Session(str(uuid.uuid4()), appium_session, appium_url.rstrip("/"), platform, capabilities)
        self.sessions[session.id] = session
        return session

    async def close_session(self, identifier: str) -> None:
        session = self.sessions.pop(identifier, None)
        if not session:
            raise AppiumError("Session not found")
        await self._send(session.appium_url, "DELETE", "", session=session)

    async def _request(self, session: Session, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        return await self._send(session.appium_url, method, path, payload, session)

    async def _recover(self, session: Session) -> None:
        value = await self._send(session.appium_url, "POST", "/session", {"capabilities": {"alwaysMatch": session.capabilities}, "desiredCapabilities": session.capabilities})
        replacement = value.get("sessionId") if isinstance(value, dict) else None
        if not replacement:
            raise AppiumError("Appium session recovery failed")
        session.appium_session = replacement

    async def execute(self, identifier: str, step: Step, secrets: dict[str, str] | None = None) -> dict[str, Any]:
        session = self.sessions.get(identifier)
        if not session:
            raise AppiumError("Session not found; reconnect before replay")
        started = time.monotonic()
        try:
            detail = await self._execute(session, step, secrets or {})
            return {"status": "passed", "stepId": step.id, "detail": detail, "elapsedMs": round((time.monotonic() - started) * 1000), "screenshot": await self._screenshot(session)}
        except InvalidSessionError:
            await self._recover(session)
            try:
                detail = await self._execute(session, step, secrets or {})
                return {"status": "passed", "stepId": step.id, "detail": "Recovered session; " + detail, "elapsedMs": round((time.monotonic() - started) * 1000), "screenshot": await self._screenshot(session)}
            except Exception as error:
                return await self._failure(session, step, error, started)
        except Exception as error:
            return await self._failure(session, step, error, started)

    async def _failure(self, session: Session, step: Step, error: Exception, started: float) -> dict[str, Any]:
        return {"status": "failed", "stepId": step.id, "detail": str(error), "elapsedMs": round((time.monotonic() - started) * 1000), "screenshot": await self._screenshot(session)}

    async def _execute(self, session: Session, step: Step, secrets: dict[str, str]) -> str:
        match step.action:
            case Action.LAUNCH:
                app_id = step.value or session.capabilities.get("appium:appPackage") or session.capabilities.get("appium:bundleId")
                await self._request(session, "POST", "/appium/device/activate_app", {"appId": app_id})
                return f"Launched {app_id}"
            case Action.TAP:
                if step.locator and step.locator.strategy.value == "coordinates":
                    x, y = [int(part.strip()) for part in step.locator.value.split(",")]
                    await self._pointer(session, x, y, x, y, 0)
                    return f"Tapped {x},{y}"
                element = await self._find(session, step)
                await self._request(session, "POST", f"/element/{element}/click", {})
                return "Element tapped"
            case Action.ENTER_TEXT:
                element = await self._find(session, step)
                if step.secret_ref:
                    if step.secret_ref not in secrets:
                        raise AppiumError(f"Secret {step.secret_ref} was not supplied for this replay")
                    value = secrets[step.secret_ref]
                else:
                    value = step.value or ""
                await self._request(session, "POST", f"/element/{element}/clear", {})
                await self._request(session, "POST", f"/element/{element}/value", {"text": value, "value": list(value)})
                return "Text entered"
            case Action.SCROLL | Action.SWIPE:
                await self._swipe(session, step.direction or "up", step.duration_ms or 500)
                return f"{step.action.value} {step.direction or 'up'} completed"
            case Action.BACK:
                await self._request(session, "POST", "/back", {})
                return "Back navigation completed"
            case Action.WAIT:
                if step.locator:
                    await self._find(session, step)
                    return "Condition satisfied"
                await asyncio.sleep((step.duration_ms or 1000) / 1000)
                return "Wait completed"
            case Action.ASSERT:
                element = await self._find(session, step)
                assertion = step.assertion
                if assertion and assertion.type == "text":
                    actual = await self._request(session, "GET", f"/element/{element}/text")
                    expected = str(assertion.expected if assertion.expected is not None else step.value or "")
                    if actual != expected:
                        raise AppiumError(f"Expected text {expected!r}, got {actual!r}")
                else:
                    property_name = {"enabled": "enabled", "selected": "selected"}.get(assertion.type if assertion else "visible", "displayed")
                    actual = await self._request(session, "GET", f"/element/{element}/{property_name}")
                    expected = assertion.expected if assertion and assertion.expected is not None else True
                    if bool(actual) != bool(expected):
                        raise AppiumError(f"Expected {property_name}={expected}, got {actual}")
                return "Assertion passed"
        raise AppiumError(f"Unsupported action {step.action}")

    async def _find(self, session: Session, step: Step) -> str:
        timeout = (step.timeout_ms or (step.assertion.timeout_ms if step.assertion else None)) or 10000
        deadline = time.monotonic() + timeout / 1000
        last_error = "not found"
        while time.monotonic() < deadline:
            for locator in locator_candidates(step):
                using, value = self._webdriver_locator(locator.strategy.value, locator.value)
                try:
                    elements = await self._request(session, "POST", "/elements", {"using": using, "value": value})
                except InvalidSessionError:
                    raise
                except AppiumError as error:
                    last_error = str(error)
                    continue
                if elements:
                    identifier = elements[0].get("element-6066-11e4-a52e-4f735466cecf") or elements[0].get("ELEMENT")
                    if identifier:
                        return identifier
            await asyncio.sleep(0.1)
        raise AppiumError(f"Element {last_error} after {timeout}ms; tried {len(locator_candidates(step))} locator(s)")

    @staticmethod
    def _xpath_literal(value: str) -> str:
        if '"' not in value:
            return f'"{value}"'
        if "'" not in value:
            return f"'{value}'"
        return "concat(" + ", \"'\", ".join(f"'{part}'" for part in value.split("'")) + ")"

    @staticmethod
    def _webdriver_locator(strategy: str, value: str) -> tuple[str, str]:
        if strategy in {"accessibilityId", "semanticId"}:
            return "accessibility id", value
        if strategy == "resourceId":
            return "id", value
        if strategy in {"xpath", "roleText"}:
            if strategy == "roleText":
                literal = AppiumAdapter._xpath_literal(value)
                value = f"//*[@text={literal} or @label={literal} or @content-desc={literal}]"
            return "xpath", value
        raise AppiumError("Coordinates do not support element lookup")

    async def _window(self, session: Session) -> dict[str, int]:
        return await self._request(session, "GET", "/window/rect")

    async def _swipe(self, session: Session, direction: str, duration: int) -> None:
        window = await self._window(session)
        cx, cy = window["width"] // 2, window["height"] // 2
        ox, oy = window["width"] // 3, window["height"] // 3
        points = {"up": (cx, cy + oy, cx, cy - oy), "down": (cx, cy - oy, cx, cy + oy), "left": (cx + ox, cy, cx - ox, cy), "right": (cx - ox, cy, cx + ox, cy)}
        if direction not in points:
            raise AppiumError(f"Unknown swipe direction {direction}")
        await self._pointer(session, *points[direction], duration)

    async def _pointer(self, session: Session, sx: int, sy: int, ex: int, ey: int, duration: int) -> None:
        actions: list[dict[str, Any]] = [{"type": "pointerMove", "duration": 0, "x": sx, "y": sy}, {"type": "pointerDown", "button": 0}]
        if duration:
            actions.extend([{"type": "pause", "duration": duration}, {"type": "pointerMove", "duration": duration, "x": ex, "y": ey}])
        actions.append({"type": "pointerUp", "button": 0})
        await self._request(session, "POST", "/actions", {"actions": [{"type": "pointer", "id": "finger", "parameters": {"pointerType": "touch"}, "actions": actions}]})

    async def _screenshot(self, session: Session) -> str | None:
        try:
            return await self._request(session, "GET", "/screenshot")
        except AppiumError:
            return None

    async def devices(self, appium_url: str) -> dict[str, Any]:
        devices: list[dict[str, str]] = []
        adb = shutil.which("adb")
        sdk_root = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
        if not adb and sdk_root:
            candidate = Path(sdk_root) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
            adb = str(candidate) if candidate.exists() else None
        if adb:
            process = None
            try:
                process = await asyncio.create_subprocess_exec(str(adb), "devices", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
                stdout, _ = await asyncio.wait_for(process.communicate(), timeout=5)
                if process.returncode == 0:
                    for line in stdout.decode("utf-8", errors="replace").splitlines()[1:]:
                        parts = line.split()
                        if len(parts) == 2 and parts[1] == "device":
                            devices.append({"id": parts[0], "platform": "android", "status": "available"})
            except TimeoutError:
                if process is not None:
                    with contextlib.suppress(OSError, ProcessLookupError):
                        process.kill()
                        await process.wait()
            except OSError:
                pass
        try:
            status = await self._send(appium_url, "GET", "/status")
        except AppiumError as error:
            return {"devices": devices, "appium": {"ready": False, "detail": str(error)}}
        return {"devices": devices, "appium": {"ready": bool(status.get("ready", True)), "detail": status.get("message", "Connected")}}
