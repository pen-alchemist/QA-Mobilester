from __future__ import annotations

from .model import Action, ApplicationTarget, Assertion, Locator, LocatorStrategy, Platform, Project, Step


def representative_project(platform: Platform = Platform.ANDROID) -> Project:
    android = platform == Platform.ANDROID
    application = ApplicationTarget(
        name="QA Fixture", package_name="com.qamobilester.fixture" if android else None,
        bundle_id="com.qamobilester.fixture" if not android else None,
        activity=".MainActivity" if android else None,
    )
    project = Project.create("Checkout regression", platform, application)
    project.id = f"project_{platform.value}_fixture"
    project.created_at = project.updated_at = "2026-01-01T00:00:00+00:00"
    project.variables = {"USERNAME": "qa@example.test"}
    project.secret_refs = ["PASSWORD"]
    semantic = LocatorStrategy.RESOURCE_ID if android else LocatorStrategy.ACCESSIBILITY_ID

    def locator(value: str) -> Locator:
        return Locator(semantic, value)

    project.steps = [
        Step(id="step_launch", action=Action.LAUNCH, value=project.application_id),
        Step(id="step_login", action=Action.TAP, locator=locator("login_button"), alternatives=[Locator(LocatorStrategy.ROLE_TEXT, "Log in")], timeout_ms=5000),
        Step(id="step_username", action=Action.ENTER_TEXT, locator=locator("username_input"), value="{{USERNAME}}"),
        Step(id="step_password", action=Action.ENTER_TEXT, locator=locator("password_input"), secret_ref="PASSWORD"),  # noqa: S106
        Step(id="step_scroll", action=Action.SCROLL, locator=locator("form"), direction="down", distance=300),
        Step(id="step_swipe", action=Action.SWIPE, direction="left", duration_ms=400),
        Step(id="step_back", action=Action.BACK),
        Step(id="step_wait", action=Action.WAIT, locator=locator("status_label"), timeout_ms=7000),
        Step(id="step_visible", action=Action.ASSERT, locator=locator("status_label"), assertion=Assertion("visible")),
        Step(id="step_text", action=Action.ASSERT, locator=Locator(LocatorStrategy.ROLE_TEXT, "Welcome"), assertion=Assertion("text", "Welcome")),
        Step(id="step_enabled", action=Action.ASSERT, locator=locator("submit_button"), assertion=Assertion("enabled", True)),
        Step(id="step_disabled", action=Action.TAP, locator=Locator(LocatorStrategy.COORDINATES, "10,20"), enabled=False),
    ]
    return project


REGRESSION_SCENARIOS = [
    "short-form", "long-form", "empty-form", "invalid-login", "secret-login", "dynamic-list", "list-pagination",
    "dialog-confirm", "dialog-cancel", "vertical-scroll", "horizontal-swipe", "back-navigation", "explicit-delay",
    "delayed-content", "missing-element", "disabled-submit", "text-assertion", "state-assertion", "locator-fallback",
    "interrupted-session",
]
