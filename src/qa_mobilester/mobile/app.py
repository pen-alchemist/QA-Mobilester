from __future__ import annotations

import asyncio
import base64
import contextlib
import io
import re
import threading
import zipfile
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

from kivy.app import App
from kivy.clock import Clock
from kivy.core.image import Image as CoreImage
from kivy.lang import Builder
from kivy.uix.image import Image
from kivy.uix.popup import Popup
from kivy.uix.screenmanager import Screen

from ..bridge.client import BridgeClient, BridgeError
from ..compatibility import ExportTarget
from ..editor import add_step, update_step
from ..exporters import export_project
from ..model import Project, Step
from ..privacy import mask_screenshot
from ..storage import EncryptedProjectStore
from . import screens  # noqa: F401


def safe_filename_stem(name: str, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", name.strip()).strip("._")
    return cleaned or fallback


class QAMobilesterApp(App):
    title = "QA Mobilester"

    def build(self) -> Any:
        root = Path(self.user_data_dir)
        self.store = EncryptedProjectStore(root)
        settings = self.store.load_secure_json("settings")
        self.bridge_url = settings.get("bridge_url", "http://127.0.0.1:8765")
        self.bridge_token = settings.get("bridge_token", "")
        self.appium_url = settings.get("appium_url", "http://127.0.0.1:4723")
        self.current_project: Project | None = None
        self.editing_step_id: str | None = None
        self.record_mode = False
        self.session_id: str | None = None
        self.export_result = None
        root = Builder.load_file(str(Path(__file__).with_name("qa_mobilester.kv")))
        for identifier, widget in root.ids.items():
            parent = widget.parent
            while parent is not None and not isinstance(parent, Screen):
                parent = parent.parent
            if parent is not None:
                parent.ids[identifier] = widget
        return root

    def on_start(self) -> None:
        self.root.get_screen("dashboard").refresh()

    def go(self, screen: str) -> None:
        self.root.current = screen
        self.root.get_screen(screen).on_enter()

    def notify(self, message: str) -> None:
        if self.root.has_screen("bridge"):
            self.root.get_screen("bridge").ids.bridge_status.text = message

    def run_task(self, operation: Coroutine[Any, Any, Any], success: Callable[[Any], None], error: Callable[[Exception], None] | None = None) -> None:
        def runner() -> None:
            try:
                result = asyncio.run(operation)
            except Exception as exception:
                Clock.schedule_once(lambda _dt, exception=exception: (error or self.show_error)(exception), 0)
            else:
                Clock.schedule_once(lambda _dt: success(result), 0)
        threading.Thread(target=runner, daemon=True).start()

    def bridge(self) -> BridgeClient:
        if not self.bridge_token:
            raise BridgeError("Enter the host bridge pairing token first")
        return BridgeClient(self.bridge_url, self.bridge_token)

    def save_bridge_settings(self, url: str, token: str, appium_url: str) -> None:
        self.bridge_url, self.bridge_token, self.appium_url = url.rstrip("/"), token.strip(), appium_url.rstrip("/")
        self.store.save_secure_json("settings", {"bridge_url": self.bridge_url, "bridge_token": self.bridge_token, "appium_url": self.appium_url})

    def select_project(self, project: Project) -> None:
        self.current_project = project
        self.session_id = None
        self.go("project")

    def save_project(self) -> None:
        if self.current_project:
            self.store.save(self.current_project)
            if self.root.has_screen("project"):
                self.root.get_screen("project").refresh()

    def delete_current_project(self) -> None:
        if not self.current_project:
            return
        self.store.delete(self.current_project.id)
        self.current_project = None
        self.go("dashboard")

    def edit_step(self, identifier: str | None = None, record: bool = False) -> None:
        self.editing_step_id = identifier
        self.record_mode = record
        self.go("editor")

    def commit_step(self, step: Step) -> None:
        if not self.current_project:
            return
        if self.editing_step_id:
            update_step(self.current_project, self.editing_step_id, **{
                field: getattr(step, field) for field in (
                    "action", "name", "locator", "alternatives", "value", "secret_ref", "direction",
                    "duration_ms", "timeout_ms", "distance", "assertion", "masked_regions", "metadata",
                )
            })
        else:
            add_step(self.current_project, step)
        if step.secret_ref and step.secret_ref not in self.current_project.secret_refs:
            self.current_project.secret_refs.append(step.secret_ref)
        self.save_project()
        self.go("recorder" if self.record_mode else "project")

    def record_step(self, step: Step) -> None:
        if not self.session_id:
            self.notify("Connect a device before capturing actions")
            self.go("bridge")
            return
        session = self.session_id
        project = self.current_project
        if not project:
            return

        def completed(result: dict[str, Any]) -> None:
            if result.get("status") != "passed":
                self.show_error(BridgeError(result.get("detail", "Action failed")))
                return
            step.screenshot = mask_screenshot(result["screenshot"], step.masked_regions) if result.get("screenshot") else None
            self.editing_step_id = None
            self.commit_step(step)
            self.root.get_screen("recorder").ids.recorder_status.text = result.get("detail", "Action captured")

        self.run_task(self.bridge().execute(session, step), completed)

    def replay(self, secrets: dict[str, str]) -> None:
        project = self.current_project
        if not project or not self.session_id:
            self.go("bridge")
            return
        screen = self.root.get_screen("replay")
        screen.reset()
        session = self.session_id

        async def perform() -> list[dict[str, Any]]:
            results = []
            for step in project.steps:
                if not step.enabled:
                    continue
                result = await self.bridge().execute(session, step, secrets)
                results.append(result)
                Clock.schedule_once(lambda _dt, value=result: screen.show_result(value), 0)
                if result.get("status") == "failed":
                    break
            return results

        def finished(results: list[dict[str, Any]]) -> None:
            for result in results:
                step = next((item for item in project.steps if item.id == result.get("stepId")), None)
                if step and result.get("screenshot"):
                    step.screenshot = mask_screenshot(result["screenshot"], step.masked_regions)
            self.save_project()
            screen.ids.replay_status.text = "Replay finished" if all(result.get("status") == "passed" for result in results) else "Replay stopped at the failing step"

        self.run_task(perform(), finished)

    def prepare_export(self, target: ExportTarget) -> None:
        if self.current_project:
            self.export_result = export_project(self.current_project, target)

    def export_zip(self) -> Path | None:
        if not self.current_project or not self.export_result:
            return None
        exports = Path(self.user_data_dir) / "exports"
        exports.mkdir(parents=True, exist_ok=True)
        stem = safe_filename_stem(self.current_project.name, self.current_project.id)
        destination = exports / f"{stem}-{self.export_result.target}.zip"
        with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
            for path, contents in self.export_result.files.items():
                archive.writestr(path, contents)
        return destination

    def show_screenshot(self, encoded: str | None) -> None:
        if not encoded:
            self.show_error(ValueError("No screenshot is attached to this step"))
            return
        try:
            texture = CoreImage(io.BytesIO(base64.b64decode(encoded)), ext="png").texture
            image = Image(texture=texture, allow_stretch=True, keep_ratio=True)
            Popup(title="Step screenshot", content=image, size_hint=(0.92, 0.88)).open()
        except Exception as error:
            self.show_error(error)

    def show_error(self, error: Exception) -> None:
        from kivy.uix.label import Label
        Popup(title="QA Mobilester", content=Label(text=str(error), text_size=(360, None)), size_hint=(0.9, 0.4)).open()

    def on_stop(self) -> None:
        if self.session_id:
            with contextlib.suppress(Exception):
                asyncio.run(self.bridge().close_session(self.session_id))


def main() -> None:
    QAMobilesterApp().run()
