from __future__ import annotations

from typing import Literal

from .locators import locator_issues
from .model import Platform, Step

ExportTarget = Literal[
    "maestro-yaml", "appium-python", "appium-typescript", "appium-javascript", "appium-java",
    "appium-csharp", "appium-go", "detox-typescript", "detox-javascript", "espresso-kotlin",
    "espresso-java", "xcuitest-swift",
]

EXPORT_TARGETS = {
    "maestro-yaml": ("maestro", "yaml", "Maestro · YAML", {Platform.ANDROID, Platform.IOS}),
    "appium-python": ("appium", "python", "Appium · Python", {Platform.ANDROID, Platform.IOS}),
    "appium-typescript": ("appium", "typescript", "Appium · TypeScript", {Platform.ANDROID, Platform.IOS}),
    "appium-javascript": ("appium", "javascript", "Appium · JavaScript", {Platform.ANDROID, Platform.IOS}),
    "appium-java": ("appium", "java", "Appium · Java", {Platform.ANDROID, Platform.IOS}),
    "appium-csharp": ("appium", "csharp", "Appium · C#", {Platform.ANDROID, Platform.IOS}),
    "appium-go": ("appium", "go", "Appium · Go", {Platform.ANDROID, Platform.IOS}),
    "detox-typescript": ("detox", "typescript", "Detox · TypeScript", {Platform.ANDROID, Platform.IOS}),
    "detox-javascript": ("detox", "javascript", "Detox · JavaScript", {Platform.ANDROID, Platform.IOS}),
    "espresso-kotlin": ("espresso", "kotlin", "Espresso · Kotlin", {Platform.ANDROID}),
    "espresso-java": ("espresso", "java", "Espresso · Java", {Platform.ANDROID}),
    "xcuitest-swift": ("xcuitest", "swift", "XCUITest · Swift", {Platform.IOS}),
}


def compatibility_for(platform: Platform, target: ExportTarget) -> list[dict[str, str | None]]:
    framework, _, label, platforms = EXPORT_TARGETS[target]
    issues: list[dict[str, str | None]] = []
    if platform not in platforms:
        issues.append({"severity": "error", "step_id": None, "message": f"{label} does not support {platform.value}"})
    if framework == "detox":
        issues.append({"severity": "info", "step_id": None, "message": "Detox requires a compatible React Native application configured with Detox"})
    return issues


def step_compatibility(target: ExportTarget, step: Step, platform: Platform | None = None) -> list[dict[str, str | None]]:
    issues = locator_issues(step)
    framework = EXPORT_TARGETS[target][0]
    if step.locator:
        strategy = step.locator.strategy.value
        if strategy == "coordinates" and framework == "detox":
            issues.append({"severity": "error", "step_id": step.id, "message": "Detox cannot perform absolute coordinate actions"})
        if strategy == "resourceId" and framework == "xcuitest":
            issues.append({"severity": "error", "step_id": step.id, "message": "Android resource IDs are not valid XCUITest locators"})
        if strategy == "xpath" and framework in {"espresso", "maestro", "detox"}:
            issues.append({"severity": "error", "step_id": step.id, "message": f"{framework} does not faithfully support XPath; choose a semantic locator"})
    if step.assertion and step.assertion.type in {"enabled", "selected"} and framework in {"maestro", "detox"}:
        issues.append({"severity": "error", "step_id": step.id, "message": f"{framework} has no portable {step.assertion.type} assertion"})
    step_platform = step.metadata.get("platform") or (platform.value if platform else None)
    if step.action == "back" and framework == "detox" and step_platform == "ios":
        issues.append({"severity": "error", "step_id": step.id, "message": "Detox pressBack is Android-only; use a navigation control on iOS"})
    return issues
