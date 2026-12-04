
import pytest

from qa_mobilester.editor import delete_step, duplicate_step, move_step, set_step_enabled
from qa_mobilester.model import Action
from qa_mobilester.schema import project_from_dict, project_to_dict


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


def test_disabled_steps_are_not_exported(android_project):
    result = __import__("qa_mobilester.exporters", fromlist=["export_project"]).export_project(android_project, "appium-python")
    assert "10, 20" not in result.files["test_flow.py"]
