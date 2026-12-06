from __future__ import annotations

import json
from typing import cast

from ..compatibility import EXPORT_TARGETS, ExportTarget, compatibility_for, step_compatibility
from ..model import Project
from ..schema import project_to_dict
from .appium import export_appium_python, export_appium_webdriverio
from .appium_dotnet_java import export_appium_csharp, export_appium_java
from .appium_go import export_appium_go
from .common import ExportResult, readme, resolve_variables
from .detox import export_detox
from .espresso import export_espresso
from .maestro import export_maestro
from .xcuitest import export_xcuitest

COMMANDS = {
    "maestro-yaml": ("Install Maestro 1.39+ and start a device.", "maestro test -e QA_SECRET=value flow.yaml"),
    "appium-python": ("python -m pip install -r requirements.txt", "APPIUM_URL=http://127.0.0.1:4723 python -m unittest test_flow.py"),
    "appium-typescript": ("npm install", "APPIUM_URL=http://127.0.0.1:4723 npm test"),
    "appium-javascript": ("npm install", "APPIUM_URL=http://127.0.0.1:4723 npm test"),
    "appium-java": ("Install JDK 17 and Maven.", "APPIUM_URL=http://127.0.0.1:4723 mvn test"),
    "appium-csharp": ("Install the .NET 8 SDK.", "APPIUM_URL=http://127.0.0.1:4723 dotnet test"),
    "appium-go": ("Install Go 1.22+. This target uses a standard-library WebDriver client because no Appium-specific Go client met the maintenance requirement.", "APPIUM_URL=http://127.0.0.1:4723 go test ./..."),
    "detox-typescript": ("npm install; build and configure the target React Native application for Detox.", "detox build --configuration android && npm test"),
    "detox-javascript": ("npm install; build and configure the target React Native application for Detox.", "detox build --configuration android && npm test"),
    "espresso-kotlin": ("Open in Android Studio or install JDK 17 and the Android SDK; install the target app on the device.", "./gradlew connectedDebugAndroidTest"),
    "espresso-java": ("Open in Android Studio or install JDK 17 and the Android SDK; install the target app on the device.", "./gradlew connectedDebugAndroidTest"),
    "xcuitest-swift": ("On macOS, install Xcode and XcodeGen, then run: xcodegen generate. Add a test target for the signed host application.", "xcodebuild test -scheme QAMobilesterExport -destination 'platform=iOS Simulator,name=iPhone 15'"),
}


def export_project(project: Project, target: ExportTarget) -> ExportResult:
    if target not in EXPORT_TARGETS:
        raise ValueError(f"Unknown export target: {target}")
    warnings = compatibility_for(project.platform, target)
    for step in project.steps:
        if step.enabled:
            warnings.extend(step_compatibility(target, step, project.platform))
    project = resolve_variables(project)
    match target:
        case "maestro-yaml":
            files = export_maestro(project)
        case "appium-python":
            files = export_appium_python(project)
        case "appium-typescript":
            files = export_appium_webdriverio(project, True)
        case "appium-javascript":
            files = export_appium_webdriverio(project, False)
        case "appium-java":
            files = export_appium_java(project)
        case "appium-csharp":
            files = export_appium_csharp(project)
        case "appium-go":
            files = export_appium_go(project)
        case "detox-typescript":
            files = export_detox(project, True)
        case "detox-javascript":
            files = export_detox(project, False)
        case "espresso-kotlin":
            files = export_espresso(project, True)
        case "espresso-java":
            files = export_espresso(project, False)
        case "xcuitest-swift":
            files = export_xcuitest(project)
        case _:
            raise ValueError(f"Unknown export target: {target}")
    setup, run = COMMANDS[target]
    files["README.md"] = readme(project, target, setup, run, warnings)
    files["recording.json"] = json.dumps(project_to_dict(project, include_screenshots=False), indent=2, ensure_ascii=False) + "\n"
    return ExportResult(target=cast(ExportTarget, target), files=files, warnings=warnings)
