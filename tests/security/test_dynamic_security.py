from __future__ import annotations

import ast
import base64
import io
import json
import re

import httpx
import pytest
import yaml
from cryptography.exceptions import InvalidTag
from fastapi.testclient import TestClient
from PIL import Image

from qa_mobilester.bridge.api import create_app
from qa_mobilester.bridge.appium import AppiumAdapter, Session
from qa_mobilester.compatibility import EXPORT_TARGETS
from qa_mobilester.exporters import export_project
from qa_mobilester.exporters.common import environment_name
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

pytestmark = [pytest.mark.security, pytest.mark.dynamic_security]


class _SecurityDummyAdapter:
    def __init__(self):
        self.sessions = {"s1": Session("s1", "appium-s1", "http://appium", Platform.ANDROID, {})}

    async def devices(self, appium_url):
        return {"devices": [], "appium": {"ready": True}}

    async def create_session(self, platform, application, **kwargs):
        return self.sessions["s1"]

    async def close_session(self, identifier):
        self.sessions.pop(identifier, None)

    async def execute(self, identifier, step, secrets):
        return {"status": "passed", "stepId": step.id, "detail": "ok", "screenshot": None}


def test_bridge_auth_rejects_malformed_and_tampered_tokens():
    valid_token = "S3cure-Pairing-Token-Long-Enough-32!"
    with TestClient(create_app(valid_token, _SecurityDummyAdapter())) as client:
        protected = [
            ("GET", "/v1/devices", None),
            ("GET", "/v1/sessions", None),
            ("POST", "/v1/sessions", {"platform": "android", "application": {"name": "App", "packageName": "com.x"}}),
            ("DELETE", "/v1/sessions/s1", None),
            ("POST", "/v1/sessions/s1/actions", {"step": {"id": "s1", "action": "back"}}),
        ]
        bad_headers = [
            {},
            {"Authorization": ""},
            {"Authorization": "Bearer"},
            {"Authorization": "Bearer "},
            {"Authorization": f"Basic {valid_token}"},
            {"Authorization": f"Token {valid_token}"},
            {"Authorization": f"bearer {valid_token}"},
            {"Authorization": f"Bearer {valid_token[:-1]}"},
            {"Authorization": f"Bearer {valid_token}x"},
            {"Authorization": f"Bearer  {valid_token}"},
            {"Authorization": f"Bearer\t{valid_token}"},
            {"Authorization": f"Bearer {valid_token.swapcase()}"},
            {"Authorization": f"Bearer {'x' * 16384}"},
        ]

        for method, path, payload in protected:
            for headers in bad_headers:
                response = client.request(method, path, headers=headers, json=payload)
                assert response.status_code == 401, f"{method} {path} with {headers!r} -> {response.status_code}"
                assert valid_token not in response.text

        # OpenAPI / interactive docs must remain disabled
        auth_headers = {"Authorization": f"Bearer {valid_token}"}
        for doc_path in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(doc_path).status_code == 401
            assert client.get(doc_path, headers=auth_headers).status_code == 404

        health = client.get("/health")
        assert health.status_code == 200
        assert valid_token not in health.text


def test_bridge_rejects_malformed_and_abusive_action_payloads():
    valid_token = "A" * 32
    headers = {"Authorization": f"Bearer {valid_token}"}

    def appium_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json={"value": {"sessionId": "r1"}})
        return httpx.Response(200, json={"value": None})

    adapter = AppiumAdapter(transport=httpx.MockTransport(appium_handler))
    with TestClient(create_app(valid_token, adapter)) as client:
        created = client.post(
            "/v1/sessions",
            headers=headers,
            json={"platform": "android", "application": {"name": "App", "packageName": "com.fixture"}},
        )
        assert created.status_code == 201
        session_id = created.json()["id"]

        bad_400_payloads = [
            {"step": {"id": "s1", "action": "eval(__import__('os').system('id'))"}},
            {"step": {"id": "s2", "action": "tap", "locator": {"strategy": "sqlInjection", "value": "1' OR '1'='1"}}},
            {"step": {"id": "s3"}},
            {"step": {"action": "back"}},
            {"step": {"id": "s4", "action": "tap", "locator": "not-an-object"}},
            {"step": {"id": "s5", "action": "back", "unexpected": True}},
        ]
        for payload in bad_400_payloads:
            resp = client.post(f"/v1/sessions/{session_id}/actions", headers=headers, json=payload)
            assert resp.status_code == 400
            assert "Traceback" not in resp.text

        missing_step = client.post(f"/v1/sessions/{session_id}/actions", headers=headers, json={})
        assert missing_step.status_code == 422

        # Malformed coordinate input fails safely inside AppiumAdapter without executing shell text
        bad_coord = client.post(
            f"/v1/sessions/{session_id}/actions",
            headers=headers,
            json={
                "step": {
                    "id": "s3",
                    "action": "tap",
                    "locator": {"strategy": "coordinates", "value": "10;rm -rf /"},
                }
            },
        )
        assert bad_coord.status_code == 200
        assert bad_coord.json()["status"] == "failed"


def test_encrypted_storage_tampering_aad_binding_and_path_traversal(tmp_path, android_project):
    store = EncryptedProjectStore(tmp_path)
    store.save(android_project)
    qam_path = tmp_path / "projects" / f"{android_project.id}.qam"
    first_blob = qam_path.read_bytes()

    # Nonce uniqueness on repeated saves & confidentiality of plaintext fields
    store.save(android_project)
    second_blob = qam_path.read_bytes()
    assert first_blob[:12] != second_blob[:12]
    assert first_blob[12:] != second_blob[12:]
    assert b"Checkout regression" not in second_blob
    assert b"qa@example.test" not in second_blob
    assert b"com.qamobilester.fixture" not in second_blob

    # Bit-flip tampering detection across nonce, ciphertext body, and GCM tag
    for offset in (0, len(second_blob) // 2, len(second_blob) - 1):
        tampered = bytearray(second_blob)
        tampered[offset] ^= 0xFF
        qam_path.write_bytes(bytes(tampered))
        with pytest.raises(InvalidTag):
            store.load(android_project.id)
        loaded, errors = store.load_all()
        assert loaded == []
        assert errors

    # Restore valid blob, then test AAD substitution attack across project IDs and settings store
    qam_path.write_bytes(second_blob)
    other = Project.create(
        "Other project",
        Platform.ANDROID,
        ApplicationTarget(name="Other", package_name="com.other"),
    )
    store.save(other)
    other_path = tmp_path / "projects" / f"{other.id}.qam"
    other_path.write_bytes(second_blob)  # Swap ciphertext from android_project into other
    with pytest.raises(InvalidTag):
        store.load(other.id)

    store.save_secure_json("settings", {"bridge_token": "secret-token"})
    settings_blob = (tmp_path / "settings.qam").read_bytes()
    (tmp_path / "projects" / "project_settings.qam").write_bytes(settings_blob)
    with pytest.raises(InvalidTag):
        store.load("project_settings")

    # Path traversal payloads cannot escape project/settings directories
    key_before = (tmp_path / "storage.key").read_bytes()
    for bad_id in (
        "../storage.key",
        "project_../storage",
        "project_a/b",
        "project_a\\b",
        "..\\settings",
        "project_bad\x00id",
    ):
        with pytest.raises(ValueError, match=r"Invalid project identifier|embedded null character"):
            store.load(bad_id)
        with pytest.raises(ValueError, match=r"Invalid project identifier|embedded null character"):
            store.delete(bad_id)

    for bad_store in ("../storage", "settings/../x", "..\\storage"):
        with pytest.raises(ValueError, match="Unknown settings store"):
            store.save_secure_json(bad_store, {"a": "b"})
        with pytest.raises(ValueError, match="Unknown settings store"):
            store.load_secure_json(bad_store)

    assert (tmp_path / "storage.key").read_bytes() == key_before


def test_exporters_neutralize_code_injection_payloads():
    payloads = [
        "\"; __import__('os').system('id') #",
        "'; process.exit(1); //",
        '" + System.exit(1) + "',
        "Both 'single' and \"double\" quotes\nand\r\nnewlines",
        "${IFS}whoami",
    ]
    project = Project.create(
        "Injection \"; rm -rf #",
        Platform.ANDROID,
        ApplicationTarget(name="App", package_name="com.qamobilester.fixture"),
    )
    for index, payload in enumerate(payloads):
        project.steps.append(
            Step.create(
                Action.ENTER_TEXT,
                locator=Locator(LocatorStrategy.ROLE_TEXT, payload),
                value=payload,
            )
        )
        project.steps.append(
            Step.create(
                Action.ASSERT,
                locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, f"lbl_{index}"),
                assertion=Assertion("text", payload),
            )
        )
    project.steps.append(
        Step.create(
            Action.ENTER_TEXT,
            locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "pwd"),
            secret_ref="bad; secret-name && rm",
        )
    )
    project.steps.append(
        Step(
            id="bad; process.exit(1); //",
            action=Action.ASSERT,
            locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "status"),
            assertion=Assertion("visible"),
        )
    )

    assert re.fullmatch(r"^QA_[A-Z0-9_]+$", environment_name("bad; secret-name && rm"))
    assert re.fullmatch(r"^QA_[A-Z0-9_]+$", environment_name(";;;"))

    for target in EXPORT_TARGETS:
        result = export_project(project, target)
        for filename, content in result.files.items():
            if filename.endswith(".json"):
                json.loads(content)

        if target == "appium-python":
            tree = ast.parse(result.files["test_flow.py"])
            dangerous_calls = {"system", "eval", "exec", "__import__", "popen"}
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name):
                        assert node.func.id not in dangerous_calls
                    elif isinstance(node.func, ast.Attribute):
                        assert node.func.attr not in dangerous_calls

        if target in {"appium-typescript", "appium-javascript"}:
            ext = "ts" if target.endswith("typescript") else "js"
            assert "const elementbad;" not in result.files[f"test-flow.{ext}"]
            assert "elementbad__process_exit_1____" in result.files[f"test-flow.{ext}"]

        if target == "maestro-yaml":
            docs = list(yaml.safe_load_all(result.files["flow.yaml"]))
            assert len(docs) == 2
            assert isinstance(docs[0], dict)
            assert isinstance(docs[1], list)
            # 1 launchApp + 10 enterText (2 commands each = 10) + 5 assert + 1 secret enterText (2 commands) + 1 id-injection assert
            assert len(docs[1]) == 19


@pytest.mark.asyncio
async def test_runtime_secrets_never_leak_and_masking_is_irreversible(android_project):
    runtime_secret = "SuperSecretValue!99"
    captured_payloads: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json={"value": {"sessionId": "sec-1"}})
        if request.url.path.endswith("/elements"):
            return httpx.Response(200, json={"value": [{"ELEMENT": "el-1"}]})
        if request.url.path.endswith("/value"):
            captured_payloads.append(request.read().decode("utf-8"))
            return httpx.Response(500, json={"value": {"message": "input rejected"}})
        if request.url.path.endswith("/screenshot"):
            return httpx.Response(200, json={"value": "cG5n"})
        return httpx.Response(200, json={"value": None})

    adapter = AppiumAdapter(transport=httpx.MockTransport(handler))
    session = await adapter.create_session(
        Platform.ANDROID,
        {"packageName": "com.fixture"},
        appium_url="http://appium",
    )
    step = Step.create(
        Action.ENTER_TEXT,
        locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "password_input"),
        secret_ref="TOP_SECRET",
    )
    failure_result = await adapter.execute(session.id, step, {"TOP_SECRET": runtime_secret})
    assert failure_result["status"] == "failed"
    assert runtime_secret not in json.dumps(failure_result)

    missing_result = await adapter.execute(session.id, step, {})
    assert missing_result["status"] == "failed"
    assert runtime_secret not in json.dumps(missing_result)

    for target in EXPORT_TARGETS:
        res = export_project(android_project, target)
        for content in res.files.values():
            assert runtime_secret not in content
            assert "super-secret-password" not in content

    # Verify screenshot region masking overwrites red pixels irreversibly with black
    img = Image.new("RGB", (12, 12), "white")
    for x in range(2, 8):
        for y in range(2, 8):
            img.putpixel((x, y), (255, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")

    masked_b64 = mask_screenshot(encoded, [(2, 2, 6, 6)])
    masked = Image.open(io.BytesIO(base64.b64decode(masked_b64))).convert("RGB")
    for x in range(2, 8):
        for y in range(2, 8):
            assert masked.getpixel((x, y)) == (0, 0, 0)
    assert masked.getpixel((0, 0)) == (255, 255, 255)
    assert masked.getpixel((11, 11)) == (255, 255, 255)
