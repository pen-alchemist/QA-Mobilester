from __future__ import annotations

import base64
import io
import json
import re

import allure
import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from qa_mobilester.bridge.api import create_app
from qa_mobilester.bridge.appium import AppiumAdapter
from qa_mobilester.exporters import export_project
from qa_mobilester.model import (
    Action,
    ApplicationTarget,
    Assertion,
    Locator,
    LocatorStrategy,
    Platform,
    Project,
    Step,
)
from qa_mobilester.privacy import mask_screenshot
from qa_mobilester.storage import EncryptedProjectStore
from tests.framework.bridge_flow import BridgeFlow

pytestmark = pytest.mark.e2e


def _sample_screenshot_b64() -> str:
    img = Image.new("RGB", (32, 32), "white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class StatefulFixtureAppium:
    def __init__(self, *, expire_once: bool = False):
        self.sessions = 0
        self.expired_triggered = False
        self.expire_once = expire_once
        self.elements = {
            "el-user": "username_input",
            "el-pass": "password_input",
            "el-login": "login_button",
            "el-submit": "submit_button",
            "el-status": "status_label",
            "el-delayed": "Load delayed content",
            "el-alert-msg": "android:id/message",
            "el-alert-ok": "android:id/button1",
        }
        self.name_to_id = {v: k for k, v in self.elements.items()}
        self.state = {
            "username_input": "",
            "password_input": "",
            "status_label": "Ready",
            "android:id/message": "",
        }
        self.screenshot = _sample_screenshot_b64()

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/session":
            self.sessions += 1
            return httpx.Response(200, json={"value": {"sessionId": f"appium-s-{self.sessions}"}})
        if request.method == "DELETE" and path.startswith("/session/"):
            return httpx.Response(200, json={"value": None})

        if self.expire_once and not self.expired_triggered and path.endswith("/elements"):
            self.expired_triggered = True
            return httpx.Response(
                404,
                json={"value": {"error": "invalid session id", "message": "session expired"}},
            )

        if path.endswith("/elements"):
            payload = json.loads(request.read().decode("utf-8"))
            target = payload.get("value", "")
            for key, elem_id in self.name_to_id.items():
                if key == target or f'"{key}"' in target:
                    return httpx.Response(200, json={"value": [{"element-6066-11e4-a52e-4f735466cecf": elem_id}]})
            return httpx.Response(200, json={"value": []})

        match = re.search(r"/element/([^/]+)/(clear|value|click|text|enabled|selected|displayed)$", path)
        if match:
            elem_id, op = match.groups()
            name = self.elements[elem_id]
            if op == "clear":
                if name in self.state:
                    self.state[name] = ""
                return httpx.Response(200, json={"value": None})
            if op == "value":
                text = json.loads(request.read().decode("utf-8")).get("text", "")
                self.state[name] = text
                return httpx.Response(200, json={"value": None})
            if op == "click":
                if name == "login_button":
                    valid = bool(self.state["username_input"] and self.state["password_input"])
                    msg = "Welcome" if valid else "Enter credentials"
                    self.state["status_label"] = msg
                    self.state["android:id/message"] = msg
                elif name == "android:id/button1":
                    self.state["android:id/message"] = ""
                elif name == "submit_button":
                    self.state["status_label"] = "Submitted"
                elif name == "Load delayed content":
                    self.state["status_label"] = "Delayed content ready"
                return httpx.Response(200, json={"value": None})
            if op == "text":
                return httpx.Response(200, json={"value": self.state.get(name, "")})
            return httpx.Response(200, json={"value": True})

        if path.endswith(("/window/rect",)):
            return httpx.Response(200, json={"value": {"width": 1080, "height": 1920}})
        if path.endswith("/screenshot"):
            return httpx.Response(200, json={"value": self.screenshot})
        return httpx.Response(200, json={"value": None})


@allure.title("Local E2E record, encrypt, mask, and multi-target export workflow")
def test_local_e2e_login_save_reload_and_export_workflow(
    tmp_path,
    test_credentials,
    bridge_auth_token,
):
    backend = StatefulFixtureAppium()
    adapter = AppiumAdapter(transport=httpx.MockTransport(backend.handle))

    with TestClient(create_app(bridge_auth_token, adapter)) as client:
        flow = BridgeFlow(client, bridge_auth_token)
        try:
            flow.start_android_session("http://appium.local", "Pixel", "emulator-5554")
            steps = [
                Step.create(
                    Action.ENTER_TEXT,
                    locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "username_input"),
                    value=test_credentials["username"],
                ),
                Step.create(
                    Action.ENTER_TEXT,
                    locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "password_input"),
                    secret_ref="PASSWORD",
                ),
                Step.create(
                    Action.TAP,
                    locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "login_button"),
                ),
                Step.create(
                    Action.ASSERT,
                    locator=Locator(LocatorStrategy.RESOURCE_ID, "android:id/message"),
                    assertion=Assertion("text", "Welcome", timeout_ms=2000),
                ),
                Step.create(
                    Action.TAP,
                    locator=Locator(LocatorStrategy.RESOURCE_ID, "android:id/button1"),
                ),
                Step.create(
                    Action.TAP,
                    locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "submit_button"),
                ),
                Step.create(
                    Action.ASSERT,
                    locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "status_label"),
                    assertion=Assertion("text", "Submitted"),
                ),
            ]

            for step in steps:
                secrets = {"PASSWORD": test_credentials["password"]} if step.secret_ref else None
                res = flow.execute(step, secrets)
                assert res["status"] == "passed"
                if step.secret_ref and res.get("screenshot"):
                    step.screenshot = mask_screenshot(res["screenshot"], [(0, 0, 8, 8)])
                else:
                    step.screenshot = res.get("screenshot")
        finally:
            flow.close()

    project = Project.create(
        "Local E2E Flow",
        Platform.ANDROID,
        ApplicationTarget(
            name="Fixture",
            package_name="com.qamobilester.fixture",
            activity=".MainActivity",
        ),
    )
    project.steps = steps
    project.secret_refs = ["PASSWORD"]

    store = EncryptedProjectStore(tmp_path)
    store.save(project)
    raw_bytes = (tmp_path / "projects" / f"{project.id}.qam").read_bytes()
    assert test_credentials["password"].encode() not in raw_bytes
    assert test_credentials["username"].encode() not in raw_bytes

    restored = store.load(project.id)
    assert restored.steps[1].secret_ref == "PASSWORD"
    assert restored.steps[1].value is None
    masked = Image.open(io.BytesIO(base64.b64decode(restored.steps[1].screenshot or ""))).convert("RGB")
    assert masked.getpixel((2, 2)) == (0, 0, 0)

    for target in ("appium-python", "maestro-yaml", "espresso-kotlin"):
        exported = export_project(restored, target)
        joined = "\n".join(exported.files.values())
        assert test_credentials["password"] not in joined
        assert "QA_PASSWORD" in joined


@allure.title("Local E2E session expiration triggers recovery and continues workflow")
def test_local_e2e_session_recovery_and_invalid_login_flow(bridge_auth_token):
    backend = StatefulFixtureAppium(expire_once=True)
    adapter = AppiumAdapter(transport=httpx.MockTransport(backend.handle))

    with TestClient(create_app(bridge_auth_token, adapter)) as client:
        flow = BridgeFlow(client, bridge_auth_token)
        try:
            flow.start_android_session("http://appium.local", "Pixel")
            recovered = flow.execute(
                Step.create(Action.TAP, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "login_button"))
            )
            assert recovered["detail"].startswith("Recovered session")
            assert backend.sessions == 2

            flow.execute(
                Step.create(
                    Action.ASSERT,
                    locator=Locator(LocatorStrategy.RESOURCE_ID, "android:id/message"),
                    assertion=Assertion("text", "Enter credentials"),
                )
            )
            flow.execute(
                Step.create(Action.TAP, locator=Locator(LocatorStrategy.RESOURCE_ID, "android:id/button1"))
            )
            flow.execute(
                Step.create(
                    Action.TAP,
                    locator=Locator(LocatorStrategy.ROLE_TEXT, "Load delayed content"),
                )
            )
            flow.execute(
                Step.create(
                    Action.ASSERT,
                    locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "status_label"),
                    assertion=Assertion("text", "Delayed content ready"),
                )
            )
        finally:
            flow.close()
