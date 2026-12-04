from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class Platform(StrEnum):
    ANDROID = "android"
    IOS = "ios"


class Action(StrEnum):
    LAUNCH = "launch"
    TAP = "tap"
    ENTER_TEXT = "enterText"
    SCROLL = "scroll"
    SWIPE = "swipe"
    BACK = "back"
    WAIT = "wait"
    ASSERT = "assert"


class LocatorStrategy(StrEnum):
    ACCESSIBILITY_ID = "accessibilityId"
    RESOURCE_ID = "resourceId"
    SEMANTIC_ID = "semanticId"
    ROLE_TEXT = "roleText"
    XPATH = "xpath"
    COORDINATES = "coordinates"


@dataclass(slots=True)
class Locator:
    strategy: LocatorStrategy
    value: str
    confidence: float | None = None


@dataclass(slots=True)
class Assertion:
    type: str
    expected: str | bool | None = None
    timeout_ms: int | None = None


@dataclass(slots=True)
class Step:
    id: str
    action: Action
    enabled: bool = True
    name: str | None = None
    locator: Locator | None = None
    alternatives: list[Locator] = field(default_factory=list)
    value: str | None = None
    secret_ref: str | None = None
    direction: str | None = None
    duration_ms: int | None = None
    timeout_ms: int | None = None
    distance: float | None = None
    assertion: Assertion | None = None
    screenshot: str | None = None
    masked_regions: list[tuple[int, int, int, int]] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)

    @classmethod
    def create(cls, action: Action, **values: Any) -> Step:
        return cls(id=f"step_{uuid.uuid4()}", action=action, **values)


@dataclass(slots=True)
class ApplicationTarget:
    name: str
    package_name: str | None = None
    bundle_id: str | None = None
    activity: str | None = None


@dataclass(slots=True)
class Project:
    id: str
    name: str
    platform: Platform
    application: ApplicationTarget
    steps: list[Step] = field(default_factory=list)
    variables: dict[str, str] = field(default_factory=dict)
    secret_refs: list[str] = field(default_factory=list)
    schema_version: int = 1
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    @classmethod
    def create(cls, name: str, platform: Platform, application: ApplicationTarget) -> Project:
        return cls(id=f"project_{uuid.uuid4()}", name=name, platform=platform, application=application)

    def touch(self) -> None:
        self.updated_at = datetime.now(UTC).isoformat()

    @property
    def application_id(self) -> str:
        value = self.application.package_name if self.platform == Platform.ANDROID else self.application.bundle_id
        if not value:
            raise ValueError("The project has no application identifier")
        return value
