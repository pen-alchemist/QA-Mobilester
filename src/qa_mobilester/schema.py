from __future__ import annotations

from dataclasses import fields, is_dataclass
from enum import Enum
from typing import Any

from .model import Action, ApplicationTarget, Assertion, Locator, LocatorStrategy, Platform, Project, Step

CURRENT_SCHEMA_VERSION = 1


def project_to_dict(project: Project, *, include_screenshots: bool = True) -> dict[str, Any]:
    def convert(value: Any, key: str = "") -> Any:
        if isinstance(value, Enum):
            return value.value
        if is_dataclass(value):
            return {
                to_camel(field.name): convert(getattr(value, field.name), field.name)
                for field in fields(value)
                if getattr(value, field.name) is not None and (include_screenshots or field.name != "screenshot")
            }
        if isinstance(value, list):
            return [convert(item) for item in value]
        if isinstance(value, dict):
            return {name: convert(item) for name, item in value.items()}
        return value

    return convert(project)


def step_to_dict(step: Step, *, include_screenshots: bool = True) -> dict[str, Any]:
    return project_to_dict(step, include_screenshots=include_screenshots)  # type: ignore[arg-type]


def to_camel(value: str) -> str:
    head, *tail = value.split("_")
    return head + "".join(part.capitalize() for part in tail)


def to_snake(value: str) -> str:
    return "".join(f"_{character.lower()}" if character.isupper() else character for character in value)


def migrate_project(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("Project data must be an object")
    result = dict(data)
    version = result.get("schemaVersion", result.get("schema_version", 0))
    if not isinstance(version, int) or isinstance(version, bool):
        raise ValueError("Project schema version must be an integer")
    if version > CURRENT_SCHEMA_VERSION:
        raise ValueError(f"Project schema {version} is newer than supported schema {CURRENT_SCHEMA_VERSION}")
    if version == 0:
        result["schemaVersion"] = 1
        result.setdefault("variables", {})
        result.setdefault("secretRefs", [])
        steps = result.get("steps", [])
        if isinstance(steps, list):
            for step in steps:
                if not isinstance(step, dict):
                    continue
                if step.get("action") == "text":
                    step["action"] = "enterText"
                if step.get("action") == "navigationBack":
                    step["action"] = "back"
                step.setdefault("enabled", True)
    result["schemaVersion"] = CURRENT_SCHEMA_VERSION
    return result


def locator_from_dict(raw: dict[str, Any]) -> Locator:
    if not isinstance(raw, dict):
        raise ValueError("Locator must be an object")
    values = {to_snake(key): value for key, value in raw.items()}
    unknown = set(values) - {"strategy", "value", "confidence"}
    if unknown:
        raise ValueError(f"Unknown locator field(s): {', '.join(sorted(unknown))}")
    if "strategy" not in values or "value" not in values:
        raise ValueError("Locator requires strategy and value")
    values["strategy"] = LocatorStrategy(values["strategy"])
    return Locator(**values)


def step_from_dict(raw: dict[str, Any]) -> Step:
    if not isinstance(raw, dict):
        raise ValueError("Step must be an object")
    values = {to_snake(key): value for key, value in raw.items()}
    allowed = {
        "id", "action", "enabled", "name", "locator", "alternatives", "value",
        "secret_ref", "direction", "duration_ms", "timeout_ms", "distance",
        "assertion", "screenshot", "masked_regions", "metadata",
    }
    unknown = set(values) - allowed
    if unknown:
        raise ValueError(f"Unknown step field(s): {', '.join(sorted(unknown))}")
    if not isinstance(values.get("id"), str) or not values["id"]:
        raise ValueError("Step id must be a non-empty string")
    if "action" not in values:
        raise ValueError("Step action is required")
    values["action"] = Action(values["action"])
    if values.get("locator") is not None:
        values["locator"] = locator_from_dict(values["locator"])
    alternatives = values.get("alternatives", [])
    if not isinstance(alternatives, list):
        raise ValueError("Step alternatives must be a list")
    values["alternatives"] = [locator_from_dict(item) for item in alternatives]
    masked = values.get("masked_regions", [])
    if not isinstance(masked, list):
        raise ValueError("Step maskedRegions must be a list")
    values["masked_regions"] = [tuple(region) for region in masked]
    if values.get("assertion") is not None:
        assertion_raw = values["assertion"]
        if not isinstance(assertion_raw, dict):
            raise ValueError("Step assertion must be an object")
        assertion_values = {to_snake(key): value for key, value in assertion_raw.items()}
        if set(assertion_values) - {"type", "expected", "timeout_ms"} or "type" not in assertion_values:
            raise ValueError("Invalid assertion configuration")
        values["assertion"] = Assertion(**assertion_values)
    return Step(**values)


def project_from_dict(data: dict[str, Any]) -> Project:
    migrated = migrate_project(data)
    issues = validate_project(migrated)
    if issues:
        raise ValueError("Invalid project: " + "; ".join(f"{path}: {message}" for path, message in issues))
    steps = [step_from_dict(raw) for raw in migrated["steps"]]
    application = {to_snake(key): value for key, value in migrated["application"].items()}
    return Project(
        id=migrated["id"], name=migrated["name"], platform=Platform(migrated["platform"]),
        application=ApplicationTarget(**application), steps=steps, variables=migrated["variables"],
        secret_refs=migrated["secretRefs"], schema_version=CURRENT_SCHEMA_VERSION,
        created_at=migrated["createdAt"], updated_at=migrated["updatedAt"],
    )


def validate_project(data: dict[str, Any]) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    if data.get("schemaVersion") != CURRENT_SCHEMA_VERSION:
        issues.append(("schemaVersion", f"Expected {CURRENT_SCHEMA_VERSION}"))
    for key in ("id", "name", "createdAt", "updatedAt"):
        if not isinstance(data.get(key), str) or not data.get(key):
            issues.append((key, "Required string"))
    if data.get("platform") not in {item.value for item in Platform}:
        issues.append(("platform", "Expected android or ios"))
    application = data.get("application")
    if not isinstance(application, dict) or not application.get("name"):
        issues.append(("application", "An application target is required"))
    elif data.get("platform") == Platform.ANDROID.value and not application.get("packageName"):
        issues.append(("application.packageName", "Android package name is required"))
    elif data.get("platform") == Platform.IOS.value and not application.get("bundleId"):
        issues.append(("application.bundleId", "iOS bundle identifier is required"))
    if not isinstance(data.get("variables"), dict):
        issues.append(("variables", "Expected an object"))
    if not isinstance(data.get("secretRefs"), list):
        issues.append(("secretRefs", "Expected an array"))
    steps = data.get("steps")
    if not isinstance(steps, list):
        return [*issues, ("steps", "Expected an array")]
    identifiers: set[str] = set()
    for index, step in enumerate(steps):
        path = f"steps[{index}]"
        if not isinstance(step, dict):
            issues.append((path, "Expected an object"))
            continue
        identifier = step.get("id")
        if not isinstance(identifier, str) or not identifier:
            issues.append((f"{path}.id", "Required string"))
        elif identifier in identifiers:
            issues.append((f"{path}.id", "Step IDs must be unique"))
        else:
            identifiers.add(identifier)
        try:
            action = Action(step.get("action"))
        except ValueError:
            issues.append((f"{path}.action", "Unknown action"))
            continue
        if not isinstance(step.get("enabled"), bool):
            issues.append((f"{path}.enabled", "Required boolean"))
        if action in {Action.TAP, Action.ENTER_TEXT, Action.ASSERT} and not step.get("locator"):
            issues.append((f"{path}.locator", f"{action.value} requires a locator"))
        alternatives = step.get("alternatives", [])
        if not isinstance(alternatives, list):
            issues.append((f"{path}.alternatives", "Expected an array"))
            alternatives = []
        for locator_data in [step.get("locator"), *alternatives]:
            if not locator_data:
                continue
            try:
                strategy = LocatorStrategy(locator_data.get("strategy"))
            except (ValueError, AttributeError):
                issues.append((f"{path}.locator", "Unknown locator strategy"))
                continue
            if not locator_data.get("value"):
                issues.append((f"{path}.locator", "Locator value is required"))
            if strategy == LocatorStrategy.COORDINATES:
                parts = str(locator_data.get("value", "")).split(",")
                if len(parts) != 2 or not all(part.strip().isdigit() for part in parts):
                    issues.append((f"{path}.locator", "Coordinates must use x,y format"))
        if step.get("secretRef") and step.get("value"):
            issues.append((f"{path}.value", "Secret steps must not retain plaintext values"))
        if action == Action.ASSERT and not step.get("assertion"):
            issues.append((f"{path}.assertion", "Assertion configuration is required"))
    return issues
