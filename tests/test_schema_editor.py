from types import SimpleNamespace

import pytest

from qa_mobilester.compatibility import compatibility_for, step_compatibility
from qa_mobilester.describe import describe_step
from qa_mobilester.editor import (
    add_step,
    delete_step,
    duplicate_step,
    move_step,
    set_step_enabled,
    update_step,
)
from qa_mobilester.exporters import export_project
from qa_mobilester.locators import locator_issues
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
from qa_mobilester.schema import migrate_project, project_from_dict, project_to_dict, validate_project

pytestmark = pytest.mark.unit


def test_round_trip_preserves_steps_and_alternatives(android_project):
    restored = project_from_dict(project_to_dict(android_project))
    assert project_to_dict(restored) == project_to_dict(android_project)
    assert restored.steps[1].alternatives[0].value == "Log in"


def test_v0_migration_renames_actions(android_project):
    raw = project_to_dict(android_project)
    raw["schemaVersion"] = 0
    raw["steps"][2]["action"] = "text"
    raw["steps"][6]["action"] = "navigationBack"
    del raw["variables"]
    del raw["secretRefs"]
    migrated = project_from_dict(raw)
    assert migrated.schema_version == 1
    assert migrated.steps[2].action == Action.ENTER_TEXT
    assert migrated.steps[6].action == Action.BACK


def test_newer_schema_is_rejected(android_project):
    raw = project_to_dict(android_project)
    raw["schemaVersion"] = 99
    with pytest.raises(ValueError, match="newer"):
        project_from_dict(raw)


def test_secret_cannot_retain_plaintext(android_project):
    raw = project_to_dict(android_project)
    raw["steps"][3]["value"] = "not-safe"
    with pytest.raises(ValueError, match="must not retain plaintext"):
        project_from_dict(raw)


def test_editor_operations(android_project):
    original = android_project.steps[1].id
    updated = move_step(android_project, original, 4)
    assert updated.steps[4].id == original
    duplicate_step(updated, original)
    assert updated.steps[5].id != original
    assert updated.steps[5].screenshot is None
    set_step_enabled(updated, original, False)
    assert updated.steps[4].enabled is False
    delete_step(updated, original)
    assert all(step.id != original for step in updated.steps)


def test_editor_edge_cases(android_project):
    named_step = Step.create(Action.BACK, name="Go back")
    add_step(android_project, named_step, index=0)
    assert android_project.steps[0].id == named_step.id

    tail_step = Step.create(Action.WAIT, duration_ms=50)
    add_step(android_project, tail_step)
    assert android_project.steps[-1].id == tail_step.id

    update_step(android_project, named_step.id, id="ignored", missing_attr="ignored", name="Renamed back")
    assert android_project.steps[0].id == named_step.id
    assert android_project.steps[0].name == "Renamed back"

    # Non-matching IDs are safe no-ops
    count_before = len(android_project.steps)
    update_step(android_project, "missing-step-id", name="Nope")
    duplicate_step(android_project, "missing-step-id")
    move_step(android_project, "missing-step-id", 0)
    assert len(android_project.steps) == count_before

    duplicate_step(android_project, named_step.id)
    assert android_project.steps[1].name == "Renamed back copy"


def test_disabled_steps_are_not_exported(android_project):
    result = export_project(android_project, "appium-python")
    assert "10, 20" not in result.files["test_flow.py"]


def test_application_id_requires_platform_identifier():
    android_missing = Project.create("Missing", Platform.ANDROID, ApplicationTarget(name="Fixture"))
    ios_missing = Project.create("Missing", Platform.IOS, ApplicationTarget(name="Fixture"))
    with pytest.raises(ValueError, match="no application identifier"):
        _ = android_missing.application_id
    with pytest.raises(ValueError, match="no application identifier"):
        _ = ios_missing.application_id


@pytest.mark.parametrize(
    ("step", "expected"),
    [
        (Step.create(Action.LAUNCH, value="com.fixture"), "Launch com.fixture"),
        (Step.create(Action.LAUNCH), "Launch application"),
        (Step.create(Action.TAP, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "btn")), "Tap accessibilityId: btn"),
        (Step.create(Action.ENTER_TEXT, locator=Locator(LocatorStrategy.RESOURCE_ID, "user"), value="qa"), "Enter “qa” into resourceId: user"),
        (Step.create(Action.ENTER_TEXT, locator=Locator(LocatorStrategy.RESOURCE_ID, "pwd"), secret_ref="PASSWORD"), "Enter secret PASSWORD into resourceId: pwd"),
        (Step.create(Action.SCROLL), "Scroll down"),
        (Step.create(Action.SCROLL, direction="up", locator=Locator(LocatorStrategy.RESOURCE_ID, "list")), "Scroll up in resourceId: list"),
        (Step.create(Action.SWIPE), "Swipe up for 500 ms"),
        (Step.create(Action.SWIPE, direction="left", duration_ms=250), "Swipe left for 250 ms"),
        (Step.create(Action.BACK), "Navigate back"),
        (Step.create(Action.WAIT, duration_ms=250), "Wait 250 ms"),
        (Step.create(Action.WAIT, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "spinner")), "Wait for accessibilityId: spinner"),
        (Step.create(Action.ASSERT, locator=Locator(LocatorStrategy.ROLE_TEXT, "Welcome"), assertion=Assertion("text", "Welcome")), "Assert text on roleText: Welcome"),
        (Step.create(Action.ASSERT, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "ok")), "Assert visible on accessibilityId: ok"),
    ],
)
def test_describe_step_covers_all_actions(step, expected):
    assert describe_step(step) == expected


def test_describe_step_fallback_for_unknown_action():
    synthetic = SimpleNamespace(action=SimpleNamespace(value="customAction"), locator=None)
    assert describe_step(synthetic) == "customAction"


def test_migrate_project_rejects_invalid_structures():
    with pytest.raises(ValueError, match="object"):
        migrate_project(["not", "a", "dict"])  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="integer"):
        migrate_project({"schemaVersion": "1"})
    with pytest.raises(ValueError, match="integer"):
        migrate_project({"schemaVersion": True})


def test_validate_project_reports_all_structural_errors(android_project):
    invalid = {
        "schemaVersion": 2,
        "id": "",
        "name": 123,
        "createdAt": None,
        "updatedAt": "",
        "platform": "windows",
        "application": {},
        "variables": [],
        "secretRefs": {},
        "steps": "not-a-list",
    }
    issues = dict(validate_project(invalid))
    assert "schemaVersion" in issues
    assert "id" in issues
    assert "name" in issues
    assert "createdAt" in issues
    assert "updatedAt" in issues
    assert "platform" in issues
    assert "application" in issues
    assert "variables" in issues
    assert "secretRefs" in issues
    assert "steps" in issues

    android_missing_pkg = project_to_dict(android_project)
    del android_missing_pkg["application"]["packageName"]
    assert ("application.packageName", "Android package name is required") in validate_project(android_missing_pkg)

    ios_missing_bundle = project_to_dict(android_project)
    ios_missing_bundle["platform"] = "ios"
    assert ("application.bundleId", "iOS bundle identifier is required") in validate_project(ios_missing_bundle)

    bad_steps_payload = project_to_dict(android_project)
    bad_steps_payload["steps"] = [
        "not-an-object",
        {"id": "", "action": "unknown", "enabled": True},
        {"id": "dup", "action": "tap", "enabled": "yes"},
        {"id": "dup", "action": "assert", "enabled": True, "locator": {"strategy": "bad", "value": ""}},
        {
            "id": "bad_coords",
            "action": "tap",
            "enabled": True,
            "locator": {"strategy": "coordinates", "value": "10,abc"},
            "alternatives": [{"strategy": "xpath", "value": ""}],
        },
    ]
    step_issues = validate_project(bad_steps_payload)
    paths = {path for path, _ in step_issues}
    messages = {message for _, message in step_issues}
    assert "steps[0]" in paths
    assert "steps[1].id" in paths
    assert "steps[1].action" in paths
    assert "steps[2].enabled" in paths
    assert "steps[2].locator" in paths
    assert "steps[3].id" in paths
    assert "steps[3].assertion" in paths
    assert "Unknown locator strategy" in messages
    assert "Locator value is required" in messages
    assert "Coordinates must use x,y format" in messages


def test_locator_issues_and_compatibility_warnings():
    assert locator_issues(Step.create(Action.BACK)) == []
    assert locator_issues(Step.create(Action.TAP, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "ok"))) == []
    xpath_issues = locator_issues(Step.create(Action.TAP, locator=Locator(LocatorStrategy.XPATH, "//button")))
    assert len(xpath_issues) == 1
    assert "fragile" in xpath_issues[0]["message"]

    low_conf = Step.create(
        Action.TAP,
        locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "ok", confidence=0.5),
    )
    assert "50%" in (locator_issues(low_conf)[0]["message"] or "")

    detox_info = compatibility_for(Platform.ANDROID, "detox-typescript")
    assert any(issue["severity"] == "info" for issue in detox_info)

    coord_step = Step.create(Action.TAP, locator=Locator(LocatorStrategy.COORDINATES, "10,20"))
    assert any("coordinate" in (i["message"] or "").lower() for i in step_compatibility("detox-typescript", coord_step))

    res_step = Step.create(Action.TAP, locator=Locator(LocatorStrategy.RESOURCE_ID, "btn"))
    assert any("resource ID" in (i["message"] or "") for i in step_compatibility("xcuitest-swift", res_step))

    xpath_step = Step.create(Action.TAP, locator=Locator(LocatorStrategy.XPATH, "//btn"))
    for target in ("espresso-kotlin", "maestro-yaml", "detox-javascript"):
        assert any("XPath" in (i["message"] or "") for i in step_compatibility(target, xpath_step))

    state_step = Step.create(
        Action.ASSERT,
        locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "btn"),
        assertion=Assertion("enabled", True),
    )
    for target in ("maestro-yaml", "detox-typescript"):
        assert any("portable" in (i["message"] or "") for i in step_compatibility(target, state_step))

    ios_back = Step.create(Action.BACK, metadata={"platform": "ios"})
    assert any("Android-only" in (i["message"] or "") for i in step_compatibility("detox-javascript", ios_back))

    ios_back_no_meta = Step.create(Action.BACK)
    assert any("Android-only" in (i["message"] or "") for i in step_compatibility("detox-javascript", ios_back_no_meta, Platform.IOS))


def test_schema_handles_malformed_step_and_locator_structures():
    from qa_mobilester.schema import step_from_dict

    for bad_step in (
        "not-a-dict",
        {"id": "s1"},
        {"action": "back"},
        {"id": "s1", "action": "back", "extra": 1},
        {"id": "s1", "action": "tap", "locator": "bad"},
        {"id": "s1", "action": "tap", "locator": {"strategy": "accessibilityId"}},
        {"id": "s1", "action": "tap", "locator": {"strategy": "accessibilityId", "value": "x", "extra": 1}},
        {"id": "s1", "action": "back", "alternatives": "bad"},
        {"id": "s1", "action": "back", "maskedRegions": "bad"},
        {"id": "s1", "action": "assert", "assertion": "bad"},
        {"id": "s1", "action": "assert", "assertion": {"expected": "x"}},
    ):
        with pytest.raises(ValueError):
            step_from_dict(bad_step)  # type: ignore[arg-type]

    v0_with_bad_step = {
        "schemaVersion": 0,
        "id": "p1",
        "name": "Bad",
        "platform": "android",
        "application": {"name": "App", "packageName": "com.x"},
        "steps": ["not-a-dict", {"id": ["unhashable"], "action": "back", "enabled": True, "alternatives": "bad"}],
        "createdAt": "2026-01-01T00:00:00+00:00",
        "updatedAt": "2026-01-01T00:00:00+00:00",
    }
    migrated = migrate_project(v0_with_bad_step)
    issues = dict(validate_project(migrated))
    assert "steps[0]" in issues
    assert "steps[1].id" in issues
    assert "steps[1].alternatives" in issues

