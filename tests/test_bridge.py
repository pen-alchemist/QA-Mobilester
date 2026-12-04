
import httpx
import pytest
from fastapi.testclient import TestClient

from qa_mobilester.bridge.api import create_app
from qa_mobilester.bridge.appium import AppiumAdapter, Session
from qa_mobilester.model import Action, Locator, LocatorStrategy, Platform, Step
from qa_mobilester.schema import step_to_dict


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
    client = TestClient(create_app("a" * 32, adapter))
    assert client.get("/health").status_code == 200
    assert client.get("/v1/devices").status_code == 401
    headers = {"Authorization": "Bearer " + "a" * 32}
    assert client.get("/v1/devices", headers=headers).json()["appium"]["ready"] is True
    response = client.post("/v1/sessions", headers=headers, json={"platform": "android", "application": {"name": "Fixture", "packageName": "com.fixture"}})
    assert response.status_code == 201
    session = response.json()["id"]
    step = Step.create(Action.TAP, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "login"))
    result = client.post(f"/v1/sessions/{session}/actions", headers=headers, json={"step": step_to_dict(step)})
    assert result.status_code == 200
    assert result.json()["status"] == "passed"
    assert client.delete(f"/v1/sessions/{session}", headers=headers).status_code == 204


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
    from qa_mobilester.model import Assertion
    step = Step.create(Action.ASSERT, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "status"), assertion=Assertion("text", "Welcome"))
    result = await adapter.execute(session.id, step)
    assert result["status"] == "failed"
    assert result["stepId"] == step.id
    assert "Expected text" in result["detail"]
