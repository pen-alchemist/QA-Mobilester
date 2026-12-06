from __future__ import annotations

import json
from pathlib import Path

from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.screenmanager import Screen
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput

from ..compatibility import EXPORT_TARGETS
from ..describe import describe_step
from ..editor import delete_step, duplicate_step, move_step, set_step_enabled
from ..model import Action, ApplicationTarget, Assertion, Locator, LocatorStrategy, Platform, Project, Step


def app() -> App:
    return App.get_running_app()


def field(hint: str, text: str = "", *, password: bool = False) -> TextInput:
    return TextInput(hint_text=hint, text=text, multiline=False, password=password, size_hint_y=None, height=46)


class DashboardScreen(Screen):
    def on_enter(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        if "projects" not in self.ids:
            return
        container = self.ids.projects
        container.clear_widgets()
        projects, errors = app().store.load_all()
        self.ids.errors.text = "\n".join(errors)
        if not projects:
            container.add_widget(Label(text="No projects yet. Create a recording to begin.", size_hint_y=None, height=80))
        for project in projects:
            card = BoxLayout(orientation="vertical", size_hint_y=None, height=112, spacing=4)
            title = Label(text=f"[b]{project.name}[/b]\n{project.platform.value.title()} · {project.application_id}", markup=True, halign="left", valign="middle")
            title.bind(width=lambda instance, value: setattr(instance, "text_size", (value, None)))
            actions = BoxLayout(size_hint_y=None, height=42, spacing=8)
            open_button = Button(text="Open flow")
            open_button.bind(on_release=lambda _button, value=project: app().select_project(value))
            actions.add_widget(open_button)
            delete_button = Button(text="Delete", background_color=(0.65, 0.16, 0.18, 1))
            delete_button.bind(on_release=lambda _button, value=project: self.confirm_delete(value))
            actions.add_widget(delete_button)
            card.add_widget(title)
            card.add_widget(actions)
            container.add_widget(card)

    def confirm_delete(self, project: Project) -> None:
        layout = BoxLayout(orientation="vertical", spacing=10, padding=12)
        layout.add_widget(Label(text=f"Delete {project.name} and all encrypted screenshots? This cannot be undone."))
        button = Button(text="Delete permanently", background_color=(0.65, 0.16, 0.18, 1), size_hint_y=None, height=48)
        layout.add_widget(button)
        popup = Popup(title="Confirm project deletion", content=layout, size_hint=(0.9, 0.42))
        def delete(_button: Button) -> None:
            app().store.delete(project.id)
            popup.dismiss()
            self.refresh()
        button.bind(on_release=delete)
        popup.open()

    def import_dialog(self) -> None:
        layout = BoxLayout(orientation="vertical", spacing=10, padding=12)
        source = field("Path to recording.json backup")
        button = Button(text="Import project", size_hint_y=None, height=48)
        layout.add_widget(source)
        layout.add_widget(button)
        popup = Popup(title="Import project backup", content=layout, size_hint=(0.92, 0.4))
        def import_project(_button: Button) -> None:
            try:
                from ..schema import project_from_dict
                project = project_from_dict(json.loads(Path(source.text).read_text(encoding="utf-8")))
                app().store.save(project)
                popup.dismiss()
                self.refresh()
            except Exception as error:
                app().show_error(error)
        button.bind(on_release=import_project)
        popup.open()

    def backup_project(self) -> None:
        from .app import safe_filename_stem

        project = app().current_project
        if not project:
            return
        stem = safe_filename_stem(project.name, project.id)
        destination = Path(app().user_data_dir) / "exports" / f"{stem}-backup.json"
        result = app().store.export_recording(project, destination)
        Popup(title="Project backup", content=Label(text=f"Saved without screenshots:\n{result}"), size_hint=(0.9, 0.35)).open()

    def create_dialog(self) -> None:
        layout = BoxLayout(orientation="vertical", spacing=10, padding=12)
        name = field("Project name")
        platform = Spinner(text="android", values=["android", "ios"], size_hint_y=None, height=46)
        app_name = field("Target application display name", "Fixture")
        identifier = field("Android package or iOS bundle ID")
        activity = field("Android activity (optional)")
        for widget in (name, platform, app_name, identifier, activity):
            layout.add_widget(widget)
        create = Button(text="Create project", size_hint_y=None, height=48)
        layout.add_widget(create)
        popup = Popup(title="New project", content=layout, size_hint=(0.94, 0.78))

        def create_project(_button: Button) -> None:
            try:
                target = ApplicationTarget(name=app_name.text.strip(), package_name=identifier.text.strip() if platform.text == "android" else None, bundle_id=identifier.text.strip() if platform.text == "ios" else None, activity=activity.text.strip() or None)
                project = Project.create(name.text.strip(), Platform(platform.text), target)
                from ..schema import project_to_dict, validate_project
                issues = validate_project(project_to_dict(project))
                if issues:
                    raise ValueError("; ".join(message for _, message in issues))
                app().store.save(project)
                popup.dismiss()
                app().select_project(project)
            except Exception as error:
                app().show_error(error)
        create.bind(on_release=create_project)
        popup.open()


class ProjectScreen(Screen):
    def on_enter(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        project = app().current_project
        if not project:
            return
        self.ids.title.text = project.name
        self.ids.subtitle.text = f"{project.platform.value.title()} · {project.application_id} · {len(project.steps)} steps"
        container = self.ids.steps
        container.clear_widgets()
        for index, step in enumerate(project.steps):
            row = BoxLayout(orientation="vertical", size_hint_y=None, height=116, spacing=3)
            description = Label(text=f"[b]{index + 1}. {describe_step(step)}[/b]" + ("  [disabled]" if not step.enabled else ""), markup=True, size_hint_y=None, height=48, halign="left")
            description.bind(width=lambda instance, value: setattr(instance, "text_size", (value, None)))
            row.add_widget(description)
            controls = GridLayout(cols=7, size_hint_y=None, height=44, spacing=3)
            for text, callback in (
                ("↑", lambda _b, i=index, s=step: self.change(move_step(app().current_project, s.id, i - 1))),
                ("↓", lambda _b, i=index, s=step: self.change(move_step(app().current_project, s.id, i + 1))),
                ("Edit", lambda _b, s=step: app().edit_step(s.id)),
                ("On/Off", lambda _b, s=step: self.change(set_step_enabled(app().current_project, s.id, not s.enabled))),
                ("Copy", lambda _b, s=step: self.change(duplicate_step(app().current_project, s.id))),
                ("Shot", lambda _b, s=step: app().show_screenshot(s.screenshot)),
                ("Delete", lambda _b, s=step: self.change(delete_step(app().current_project, s.id))),
            ):
                button = Button(text=text)
                button.bind(on_release=callback)
                controls.add_widget(button)
            row.add_widget(controls)
            container.add_widget(row)

    def change(self, _result: Project) -> None:
        app().save_project()

    def backup_project(self) -> None:
        app().root.get_screen("dashboard").backup_project()


class StepEditorScreen(Screen):
    def on_enter(self) -> None:
        step = next((item for item in app().current_project.steps if item.id == app().editing_step_id), None) if app().current_project and app().editing_step_id else None
        self.ids.heading.text = "Capture action through Appium" if app().record_mode else "Edit step" if step else "Add step"
        self.ids.save.text = "Execute && capture" if app().record_mode else "Save step"
        self.ids.action.text = step.action.value if step else "tap"
        self.ids.locator_strategy.text = step.locator.strategy.value if step and step.locator else "accessibilityId"
        self.ids.locator_value.text = step.locator.value if step and step.locator else ""
        self.ids.fallback.text = step.alternatives[0].value if step and step.alternatives else ""
        self.ids.value.text = step.value or "" if step else ""
        self.ids.secret_ref.text = step.secret_ref or "" if step else ""
        self.ids.secret.active = bool(step and step.secret_ref)
        self.ids.direction.text = step.direction or "up" if step else "up"
        self.ids.duration.text = str(step.duration_ms or 1000) if step else "1000"
        self.ids.assertion.text = step.assertion.type if step and step.assertion else "visible"
        self.ids.expected.text = str(step.assertion.expected) if step and step.assertion and step.assertion.expected is not None else ""
        self.ids.mask.text = ";".join(",".join(str(value) for value in region) for region in step.masked_regions) if step else ""

    def save_step(self) -> None:
        try:
            action = Action(self.ids.action.text)
            locator_value = self.ids.locator_value.text.strip()
            locator = Locator(LocatorStrategy(self.ids.locator_strategy.text), locator_value) if locator_value else None
            if locator and locator.strategy == LocatorStrategy.COORDINATES:
                parts = locator.value.split(",")
                if len(parts) != 2 or not all(part.strip().isdigit() for part in parts):
                    raise ValueError("Coordinates must use x,y format")
            alternatives = [Locator(LocatorStrategy.XPATH, self.ids.fallback.text.strip())] if self.ids.fallback.text.strip() else []
            secret_ref = self.ids.secret_ref.text.strip() if self.ids.secret.active else None
            if self.ids.secret.active and not secret_ref:
                raise ValueError("Secret reference name is required")
            value = None if secret_ref else self.ids.value.text
            assertion = None
            if action == Action.ASSERT:
                expected = self.ids.expected.text if self.ids.assertion.text == "text" else self.ids.expected.text.strip().lower() != "false"
                assertion = Assertion(self.ids.assertion.text, expected)
            regions = []
            if self.ids.mask.text.strip():
                regions = [tuple(int(value.strip()) for value in region.split(",")) for region in self.ids.mask.text.split(";")]
                if any(len(region) != 4 for region in regions):
                    raise ValueError("Each mask region must use x,y,width,height")
            metadata = {"platform": app().current_project.platform.value} if app().current_project else {}
            step = Step.create(action, locator=locator, alternatives=alternatives, value=value, secret_ref=secret_ref, direction=self.ids.direction.text, duration_ms=int(self.ids.duration.text or 1000), assertion=assertion, masked_regions=regions, metadata=metadata)
            if action in {Action.TAP, Action.ENTER_TEXT, Action.ASSERT} and not locator:
                raise ValueError("This action requires an element locator")
            if app().record_mode:
                app().record_step(step)
            else:
                app().commit_step(step)
        except Exception as error:
            app().show_error(error)


class BridgeScreen(Screen):
    def on_enter(self) -> None:
        self.ids.url.text = app().bridge_url
        self.ids.token.text = app().bridge_token
        self.ids.appium_url.text = app().appium_url
        self.ids.bridge_status.text = "Pair with the Python host bridge. No device credentials are stored."

    def connect(self) -> None:
        try:
            app().save_bridge_settings(self.ids.url.text, self.ids.token.text, self.ids.appium_url.text)
            self.ids.bridge_status.text = "Connecting…"
            project = app().current_project

            async def connect_bridge():
                client = app().bridge()
                devices = await client.devices(app().appium_url)
                session = await client.create_session(project, app().appium_url) if project else None
                return devices, session

            def connected(result) -> None:
                devices, session = result
                app().session_id = session
                names = ", ".join(device["id"] for device in devices["devices"]) or "No adb devices reported"
                self.ids.bridge_status.text = f"Connected. {names}. Appium ready: {devices['appium']['ready']}" + (f"\nSession: {session}" if session else "")
            self.run_or_error(connect_bridge(), connected)
        except Exception as error:
            app().show_error(error)

    def run_or_error(self, operation, success) -> None:
        app().run_task(operation, success, lambda error: setattr(self.ids.bridge_status, "text", str(error)))


class RecorderScreen(Screen):
    def on_enter(self) -> None:
        self.ids.project.text = app().current_project.name if app().current_project else "No project"
        self.ids.recorder_status.text = "Actions execute through Appium and are saved only after success. iOS requires a signed XCUITest session on a macOS host."


class ReplayScreen(Screen):
    def on_enter(self) -> None:
        self.ids.secrets.clear_widgets()
        project = app().current_project
        self.secret_inputs: dict[str, TextInput] = {}
        if project:
            for reference in project.secret_refs:
                row = field(f"Secret for {reference} (never saved)", password=True)
                self.secret_inputs[reference] = row
                self.ids.secrets.add_widget(row)
        self.reset()

    def reset(self) -> None:
        self.ids.results.clear_widgets()
        self.ids.replay_status.text = "Replay runs each enabled step and stops on the first failure."

    def start(self) -> None:
        self.ids.replay_status.text = "Replaying…"
        app().replay({key: value.text for key, value in self.secret_inputs.items()})

    def show_result(self, result: dict) -> None:
        label = Label(text=f"{result['status'].upper()} · {result['stepId']}\n{result.get('detail', '')}", size_hint_y=None, height=74, halign="left")
        label.bind(width=lambda instance, value: setattr(instance, "text_size", (value, None)))
        self.ids.results.add_widget(label)


class ExportScreen(Screen):
    def on_enter(self) -> None:
        project = app().current_project
        if not project:
            return
        compatible = [key for key, definition in EXPORT_TARGETS.items() if project.platform in definition[3]]
        self.ids.target.values = compatible
        self.ids.target.text = compatible[0]
        self.select_target()

    def select_target(self) -> None:
        try:
            app().prepare_export(self.ids.target.text)
            result = app().export_result
            self.ids.file.values = list(result.files)
            self.ids.file.text = next(iter(result.files))
            self.ids.warnings.text = "\n".join(f"{item['severity'].upper()}: {item['message']}" for item in result.warnings) or "No compatibility warnings."
            self.show_file()
        except Exception as error:
            app().show_error(error)

    def show_file(self) -> None:
        if app().export_result:
            self.ids.preview.text = app().export_result.files.get(self.ids.file.text, "Select a file")

    def export(self) -> None:
        try:
            destination = app().export_zip()
            self.ids.warnings.text += f"\n\nExported: {destination}"
        except Exception as error:
            app().show_error(error)
