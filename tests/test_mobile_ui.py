from __future__ import annotations

import asyncio
import base64
import importlib.util
import io
import os
import zipfile
from pathlib import Path

import pytest
from PIL import Image

if importlib.util.find_spec("kivy") is None:
    pytest.skip("kivy optional dependency is not installed", allow_module_level=True)

os.environ.setdefault("KIVY_NO_ARGS", "1")
os.environ.setdefault("KIVY_NO_CONSOLELOG", "1")

from kivy.clock import Clock  # noqa: E402
from kivy.config import Config  # noqa: E402
from kivy.lang import Builder  # noqa: E402

Config.set("graphics", "window_state", "hidden")

from qa_mobilester.mobile import screens as mobile_screens  # noqa: E402
from qa_mobilester.mobile.app import QAMobilesterApp  # noqa: E402
from qa_mobilester.model import (  # noqa: E402
    Action,
    ApplicationTarget,
    Assertion,
    Locator,
    LocatorStrategy,
    Platform,
    Project,
    Step,
)
from qa_mobilester.schema import project_to_dict  # noqa: E402

pytestmark = pytest.mark.integration


def _png_base64() -> str:
    img = Image.new("RGB", (20, 20), "white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


@pytest.fixture
def headless_app(tmp_path, monkeypatch):
    class _HeadlessApp(QAMobilesterApp):
        @property
        def user_data_dir(self) -> str:
            return str(tmp_path)

    app_instance = _HeadlessApp()
    root = app_instance.build()
    app_instance.root = root
    monkeypatch.setattr(mobile_screens, "app", lambda: app_instance)

    def run_sync(operation, success, error=None):
        try:
            result = asyncio.run(operation)
        except Exception as exc:  # pragma: no cover - defensive branch
            (error or app_instance.show_error)(exc)
        else:
            success(result)

    monkeypatch.setattr(app_instance, "run_task", run_sync)
    app_instance.on_start()
    yield app_instance
    app_instance.on_stop()
    Builder.unload_file(str(Path(mobile_screens.__file__).with_name("qa_mobilester.kv")))


def test_mobile_workspace_dashboard_project_and_editor_flow(headless_app, tmp_path):
    assert headless_app.root.screen_names == [
        "dashboard",
        "project",
        "editor",
        "bridge",
        "recorder",
        "replay",
        "export",
    ]

    # Save a valid project and a corrupted file, then refresh dashboard
    project = Project.create(
        "Mobile Flow",
        Platform.ANDROID,
        ApplicationTarget(name="Fixture", package_name="com.qamobilester.fixture"),
    )
    headless_app.store.save(project)
    (tmp_path / "projects" / "project_corrupted.qam").write_bytes(b"bad-ciphertext")

    dashboard = headless_app.root.get_screen("dashboard")
    dashboard.refresh()
    assert "project_corrupted.qam" in dashboard.ids.errors.text

    # Select project and add/edit/toggle/duplicate/delete steps via screens
    headless_app.select_project(project)
    assert headless_app.root.current == "project"

    headless_app.edit_step()
    editor = headless_app.root.get_screen("editor")
    editor.ids.action.text = "enterText"
    editor.ids.locator_strategy.text = "accessibilityId"
    editor.ids.locator_value.text = "password_input"
    editor.ids.fallback.text = "//*[@content-desc='password_input']"
    editor.ids.secret.active = True
    editor.ids.secret_ref.text = "QA_PASSWORD"
    editor.ids.mask.text = "0,0,5,5"
    editor.save_step()

    assert headless_app.root.current == "project"
    assert len(headless_app.current_project.steps) == 1
    assert headless_app.current_project.steps[0].secret_ref == "QA_PASSWORD"
    assert headless_app.current_project.secret_refs == ["QA_PASSWORD"]

    # Edit existing step and convert to assertion
    step_id = headless_app.current_project.steps[0].id
    headless_app.edit_step(step_id)
    editor.ids.action.text = "assert"
    editor.ids.assertion.text = "text"
    editor.ids.expected.text = "Welcome"
    editor.ids.secret.active = False
    editor.ids.mask.text = ""
    editor.save_step()
    assert headless_app.current_project.steps[0].assertion == Assertion("text", "Welcome")

    # Editing a boolean False assertion preserves False instead of flipping to True
    headless_app.edit_step(step_id)
    editor.ids.assertion.text = "enabled"
    editor.ids.expected.text = "False"
    editor.save_step()
    assert headless_app.current_project.steps[0].assertion == Assertion("enabled", False)
    headless_app.edit_step(step_id)
    assert editor.ids.expected.text == "False"
    editor.save_step()
    assert headless_app.current_project.steps[0].assertion == Assertion("enabled", False)

    # Backup from both project and dashboard screens, then delete project
    headless_app.current_project.name = "../../Mobile Flow"
    headless_app.root.get_screen("project").backup_project()
    dashboard.backup_project()
    backup_file = Path(headless_app.user_data_dir) / "exports" / "Mobile_Flow-backup.json"
    assert backup_file.exists()
    assert backup_file.resolve().parent == (Path(headless_app.user_data_dir) / "exports").resolve()
    headless_app.delete_current_project()
    assert headless_app.current_project is None
    assert headless_app.root.current == "dashboard"


def test_step_editor_validates_secret_ref_and_coordinates(headless_app, monkeypatch):
    project = Project.create(
        "Editor Validation",
        Platform.ANDROID,
        ApplicationTarget(name="Fixture", package_name="com.qamobilester.fixture"),
    )
    headless_app.select_project(project)

    errors: list[Exception] = []
    monkeypatch.setattr(headless_app, "show_error", errors.append)

    headless_app.edit_step()
    editor = headless_app.root.get_screen("editor")
    editor.ids.action.text = "enterText"
    editor.ids.locator_strategy.text = "accessibilityId"
    editor.ids.locator_value.text = "password_input"
    editor.ids.secret.active = True
    editor.ids.secret_ref.text = "   "
    editor.ids.value.text = "should-not-save"
    editor.save_step()
    assert errors and "Secret reference" in str(errors[-1])

    editor.ids.secret.active = False
    editor.ids.action.text = "tap"
    editor.ids.locator_strategy.text = "coordinates"
    editor.ids.locator_value.text = "10,bad"
    editor.save_step()
    assert "Coordinates" in str(errors[-1])


def test_mobile_workspace_bridge_record_replay_and_export(headless_app, monkeypatch):
    project = Project.create(
        "Bridge Flow",
        Platform.ANDROID,
        ApplicationTarget(name="Fixture", package_name="com.qamobilester.fixture"),
    )
    existing_step = Step.create(
        Action.ENTER_TEXT,
        locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "password_input"),
        secret_ref="PASSWORD",
        masked_regions=[(0, 0, 5, 5)],
    )
    disabled_step = Step.create(Action.BACK, enabled=False)
    project.steps = [existing_step, disabled_step]
    project.secret_refs = ["PASSWORD"]
    headless_app.select_project(project)

    class FakeBridgeClient:
        def __init__(self):
            self.closed = []
            self.calls = 0

        async def devices(self, _appium_url):
            return {"devices": [{"id": "emulator-5554"}], "appium": {"ready": True}}

        async def create_session(self, _project, _appium_url):
            return "bridge-session-1"

        async def execute(self, _session, step, secrets=None):
            self.calls += 1
            return {
                "status": "passed",
                "stepId": step.id,
                "detail": "OK",
                "screenshot": _png_base64(),
            }

        async def close_session(self, session_id):
            self.closed.append(session_id)

    fake_bridge = FakeBridgeClient()
    headless_app.save_bridge_settings("http://127.0.0.1:8765", "a" * 32, "http://127.0.0.1:4723")
    monkeypatch.setattr(headless_app, "bridge", lambda: fake_bridge)

    bridge_screen = headless_app.root.get_screen("bridge")
    headless_app.go("bridge")
    bridge_screen.connect()
    assert headless_app.session_id == "bridge-session-1"
    assert "emulator-5554" in bridge_screen.ids.bridge_status.text

    # Record a step with masked screenshot region
    headless_app.record_mode = True
    captured = Step.create(
        Action.TAP,
        locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "login_button"),
        masked_regions=[(0, 0, 5, 5)],
    )
    headless_app.record_step(captured)
    assert captured.screenshot is not None
    decoded_shot = Image.open(io.BytesIO(base64.b64decode(captured.screenshot))).convert("RGB")
    assert decoded_shot.getpixel((1, 1)) == (0, 0, 0)
    assert decoded_shot.getpixel((15, 15)) == (255, 255, 255)

    # Replay steps
    headless_app.go("replay")
    replay_screen = headless_app.root.get_screen("replay")
    replay_screen.secret_inputs["PASSWORD"].text = "runtime-secret"
    replay_screen.start()
    Clock.tick()
    assert replay_screen.ids.replay_status.text == "Replay finished"
    assert len(replay_screen.ids.results.children) == 2
    assert existing_step.screenshot is not None
    replayed_shot = Image.open(io.BytesIO(base64.b64decode(existing_step.screenshot))).convert("RGB")
    assert replayed_shot.getpixel((1, 1)) == (0, 0, 0)
    assert replayed_shot.getpixel((15, 15)) == (255, 255, 255)

    # Export ZIP without screenshots
    headless_app.go("export")
    export_screen = headless_app.root.get_screen("export")
    export_screen.ids.target.text = "appium-python"
    export_screen.select_target()
    export_screen.export()
    archive_path = Path(headless_app.user_data_dir) / "exports" / "Bridge_Flow-appium-python.zip"
    assert archive_path.exists()
    with zipfile.ZipFile(archive_path) as archive:
        names = set(archive.namelist())
        assert {"test_flow.py", "requirements.txt", "README.md", "recording.json"} <= names
        recording = archive.read("recording.json").decode("utf-8")
        assert "runtime-secret" not in recording
        assert "screenshot" not in project_to_dict(project, include_screenshots=False)

    headless_app.on_stop()
    assert fake_bridge.closed == ["bridge-session-1"]
