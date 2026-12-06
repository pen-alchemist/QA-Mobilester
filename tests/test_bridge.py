import shutil

import httpx
import pytest
from fastapi.testclient import TestClient

from qa_mobilester.bridge.api import create_app
from qa_mobilester.bridge.appium import AppiumAdapter, AppiumError, Session
from qa_mobilester.bridge.client import BridgeClient
from qa_mobilester.model import Action, Assertion, Locator, LocatorStrategy, Platform, Step
from qa_mobilester.schema import step_to_dict

pytestmark = pytest.mark.integration


class FakeAdapter:
    def __init__(self):
        self.sessions = {}

    async def devices(self, appium_url):
        return {"devices": [{"id": "emulator-5554", "platform": "android"}], "appium": {"ready": True}}

    async def create_session(self, platform, application, **kwargs):
        session = Session("local-session", "appium-session", "http://appium", platform, {})
        self.sessions[session.id] = session
        return session

    async def close_session(self, identifier):
        self.sessions.pop(identifier, None)

    async def execute(self, identifier, step, secrets):
        return {"status": "passed", "stepId": step.id, "detail": "Element tapped", "screenshot": "ZmFrZQ=="}


def test_bridge_requires_authentication_and_runs_action():
    adapter = FakeAdapter()
    token = "a" * 32
    with TestClient(create_app(token, adapter)) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/v1/devices").status_code == 401
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get("/v1/devices", headers=headers).json()["appium"]["ready"] is True
        response = client.post("/v1/sessions", headers=headers, json={"platform": "android", "application": {"name": "Fixture", "packageName": "com.fixture"}})
        assert response.status_code == 201
        session = response.json()["id"]
        assert client.get("/v1/sessions", headers=headers).json() == [
            {"id": session, "platform": "android", "appiumSession": "appium-session"}
        ]
        step = Step.create(Action.TAP, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "login"))
        result = client.post(f"/v1/sessions/{session}/actions", headers=headers, json={"step": step_to_dict(step)})
        assert result.status_code == 200
        assert result.json()["status"] == "passed"
        assert client.delete(f"/v1/sessions/{session}", headers=headers).status_code == 204


def test_bridge_maps_appium_and_value_errors():
    class ErrorAdapter(FakeAdapter):
        async def create_session(self, platform, application, **kwargs):
            raise AppiumError("Appium server unreachable")

    token = "b" * 32
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(create_app(token, ErrorAdapter())) as client:
        err_502 = client.post(
            "/v1/sessions",
            headers=headers,
            json={"platform": "android", "application": {"name": "Fixture", "packageName": "com.fixture"}},
        )
        assert err_502.status_code == 502
        assert "unreachable" in err_502.json()["detail"]

        err_400 = client.post(
            "/v1/sessions/s1/actions",
            headers=headers,
            json={"step": {"id": "s1", "action": "unknownAction"}},
        )
        assert err_400.status_code == 400


@pytest.mark.asyncio
async def test_bridge_client_to_fastapi_to_appium_adapter_integration(monkeypatch, android_project):
    monkeypatch.setattr(shutil, "which", lambda _cmd: None)
    monkeypatch.delenv("ANDROID_HOME", raising=False)

    async def appium_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/status":
            return httpx.Response(200, json={"value": {"ready": True, "message": "Ready"}})
        if request.url.path == "/session":
            return httpx.Response(200, json={"value": {"sessionId": "remote-int-1"}})
        if request.url.path.endswith("/elements"):
            return httpx.Response(200, json={"value": [{"element-6066-11e4-a52e-4f735466cecf": "el-1"}]})
        if request.url.path.endswith("/click"):
            return httpx.Response(200, json={"value": None})
        if request.url.path.endswith("/screenshot"):
            return httpx.Response(200, json={"value": "cG5n"})
        return httpx.Response(200, json={"value": None})

    token = "integration-token-at-least-32-chars!"
    app = create_app(token, AppiumAdapter(transport=httpx.MockTransport(appium_handler)))
    transport = httpx.ASGITransport(app=app)
    real_async_client = httpx.AsyncClient

    def asgi_async_client(*args, **kwargs):
        if kwargs.get("transport") is None:
            kwargs["transport"] = transport
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", asgi_async_client)
    client = BridgeClient("http://bridge.local", token)
    assert (await client.health())["status"] == "ok"
    assert (await client.devices("http://appium.local"))["appium"]["ready"] is True
    session_id = await client.create_session(android_project, appium_url="http://appium.local")
    res = await client.execute(
        session_id,
        Step.create(Action.TAP, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "login_button")),
    )
    assert res["status"] == "passed"
    assert res["screenshot"] == "cG5n"
    await client.close_session(session_id)


@pytest.mark.asyncio
async def test_appium_adapter_executes_tap_and_captures_screenshot():
    requests = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.method, request.url.path))
        if request.url.path == "/session":
            return httpx.Response(200, json={"value": {"sessionId": "remote-1"}})
        if request.url.path.endswith("/elements"):
            return httpx.Response(200, json={"value": [{"element-6066-11e4-a52e-4f735466cecf": "element-1"}]})
        if request.url.path.endswith("/click"):
            return httpx.Response(200, json={"value": None})
        if request.url.path.endswith("/screenshot"):
            return httpx.Response(200, json={"value": "cG5n"})
        return httpx.Response(404, json={"value": {"error": "unknown command", "message": request.url.path}})

    adapter = AppiumAdapter(transport=httpx.MockTransport(handler))
    session = await adapter.create_session(Platform.ANDROID, {"packageName": "com.fixture"}, appium_url="http://appium")
    step = Step.create(Action.TAP, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "login"))
    result = await adapter.execute(session.id, step)
    assert result["status"] == "passed"
    assert result["screenshot"] == "cG5n"
    assert ("POST", "/session/remote-1/element/element-1/click") in requests


@pytest.mark.asyncio
async def test_appium_assertion_failure_identifies_step():
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json={"value": {"sessionId": "remote-1"}})
        if request.url.path.endswith("/elements"):
            return httpx.Response(200, json={"value": [{"element-6066-11e4-a52e-4f735466cecf": "element-1"}]})
        if request.url.path.endswith("/text"):
            return httpx.Response(200, json={"value": "Wrong"})
        if request.url.path.endswith("/screenshot"):
            return httpx.Response(200, json={"value": "cG5n"})
        return httpx.Response(404, json={"value": {"message": "unknown"}})

    adapter = AppiumAdapter(timeout=1, transport=httpx.MockTransport(handler))
    session = await adapter.create_session(Platform.IOS, {"bundleId": "com.fixture"}, appium_url="http://appium")
    step = Step.create(Action.ASSERT, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "status"), assertion=Assertion("text", "Welcome"))
    result = await adapter.execute(session.id, step)
    assert result["status"] == "failed"
    assert result["stepId"] == step.id
    assert "Expected text" in result["detail"]
