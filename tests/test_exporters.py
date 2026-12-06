import json
from pathlib import Path

import pytest
import yaml

from qa_mobilester.compatibility import EXPORT_TARGETS
from qa_mobilester.exporters import export_project
from qa_mobilester.exporters.appium import webdriver_locator, xpath_literal
from qa_mobilester.exporters.common import resolve_variables, secret_text
from qa_mobilester.exporters.maestro import command as maestro_command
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

pytestmark = pytest.mark.unit


def target_project(target, android_project, ios_project):
    return ios_project if target == "xcuitest-swift" else android_project


def test_golden_export(target, android_project, ios_project, request):
    project = target_project(target, android_project, ios_project)
    result = export_project(project, target)
    actual = {"files": result.files, "warnings": result.warnings, "templateVersion": result.template_version}
    golden = Path(request.path.parent / "golden" / f"{target}.json")
    assert golden.exists(), f"Missing reviewed golden file: {golden}"
    assert actual == json.loads(golden.read_text(encoding="utf-8"))


def pytest_generate_tests(metafunc):
    if "target" in metafunc.fixturenames:
        metafunc.parametrize("target", list(EXPORT_TARGETS))


def test_generated_python_and_yaml_parse(android_project):
    python_result = export_project(android_project, "appium-python")
    compile(python_result.files["test_flow.py"], "test_flow.py", "exec")
    assert "qa@example.test" in python_result.files["test_flow.py"]
    assert "{{USERNAME}}" not in python_result.files["test_flow.py"]
    maestro = export_project(android_project, "maestro-yaml")
    documents = list(yaml.safe_load_all(maestro.files["flow.yaml"]))
    assert documents[0]["appId"] == "com.qamobilester.fixture"
    assert isinstance(documents[1], list)


def test_all_exports_exclude_secrets_and_screenshots(android_project, ios_project):
    for target in EXPORT_TARGETS:
        project = target_project(target, android_project, ios_project)
        result = export_project(project, target)
        for path, contents in result.files.items():
            assert "super-secret-password" not in contents, path
            recording = json.loads(result.files["recording.json"])
            assert all("screenshot" not in step for step in recording["steps"])
        password_source = "\n".join(result.files.values())
        assert "QA_PASSWORD" in password_source


def test_platform_mismatch_is_visible(android_project):
    result = export_project(android_project, "xcuitest-swift")
    assert any(issue["severity"] == "error" for issue in result.warnings)


def test_exporter_error_handling_and_variable_resolution(android_project):
    with pytest.raises(ValueError, match="Unknown export target"):
        export_project(android_project, "unknown-target")  # type: ignore[arg-type]

    missing_var_project = Project.create(
        "Missing var",
        Platform.ANDROID,
        ApplicationTarget(name="Fixture", package_name="com.fixture"),
    )
    missing_var_project.steps.append(
        Step.create(Action.ENTER_TEXT, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "user"), value="{{UNDEFINED}}")
    )
    with pytest.raises(ValueError, match="Undefined project variable"):
        resolve_variables(missing_var_project)

    secret_step = Step.create(Action.ENTER_TEXT, secret_ref="API_KEY")
    for language in ("python", "javascript", "java", "csharp", "go", "swift", "kotlin"):
        assert "QA_API_KEY" in secret_text(secret_step, language)


def test_xpath_literal_and_webdriver_locator_branches():
    assert xpath_literal("plain") == "'plain'"
    assert xpath_literal("it's") == '"it\'s"'
    assert xpath_literal("can't \"quote\"") == "concat('can', \"'\", 't \"quote\"')"
    assert webdriver_locator(Locator(LocatorStrategy.SEMANTIC_ID, "sem")) == ("accessibility id", "sem")
    assert webdriver_locator(Locator(LocatorStrategy.XPATH, "//btn")) == ("xpath", "//btn")
    with pytest.raises(ValueError, match="Coordinates"):
        webdriver_locator(Locator(LocatorStrategy.COORDINATES, "10,20"))


def test_all_exporters_handle_edge_steps_and_ios_projects(ios_project):
    edge_steps = [
        Step.create(Action.LAUNCH, value="com.fixture"),
        Step.create(Action.TAP, locator=Locator(LocatorStrategy.COORDINATES, "10,20")),
        Step.create(Action.TAP, locator=Locator(LocatorStrategy.SEMANTIC_ID, "sem_btn")),
        Step.create(Action.TAP, locator=Locator(LocatorStrategy.XPATH, "//button[@text='Save']")),
        Step.create(Action.TAP, locator=Locator(LocatorStrategy.ROLE_TEXT, "Bob's \"Menu\"")),
        Step.create(Action.TAP, locator=None),
        Step.create(Action.SCROLL, direction="up", locator=None),
        Step.create(Action.WAIT, duration_ms=500),
        Step.create(Action.ASSERT, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "chk"), assertion=Assertion("selected", False)),
        Step.create(Action.ASSERT, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "btn"), assertion=Assertion("enabled", True)),
        Step.create(Action.ASSERT, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "lbl"), assertion=Assertion("visible", True)),
    ]

    for platform, package_or_bundle in ((Platform.ANDROID, {"package_name": "com.fixture"}), (Platform.IOS, {"bundle_id": "com.fixture"})):
        project = Project.create("Edge flow", platform, ApplicationTarget(name="Edge", **package_or_bundle))
        project.steps = list(edge_steps)
        for target in EXPORT_TARGETS:
            result = export_project(project, target)
            assert "README.md" in result.files
            assert "recording.json" in result.files

    assert maestro_command(Step.create(Action.LAUNCH, value="com.fixture")) == ['- launchApp: "com.fixture"']
    ios_result = export_project(ios_project, "appium-typescript")
    assert "~login_button" in ios_result.files["test-flow.ts"]
    espresso_kt = export_project(
        Project.create("XPath", Platform.ANDROID, ApplicationTarget(name="X", package_name="com.x")),
        "espresso-kotlin",
    )
    assert espresso_kt.files["gradle.properties"]
    assert "XPath requires an Appium export" in export_project(
        Project(
            id="project_xpath",
            name="XPath",
            platform=Platform.ANDROID,
            application=ApplicationTarget(name="X", package_name="com.x"),
            steps=[Step.create(Action.TAP, locator=Locator(LocatorStrategy.XPATH, "//btn"))],
        ),
        "espresso-kotlin",
    ).files["app/src/androidTest/java/com/qamobilester/exported/RecordedFlowTest.kt"]


def test_boolean_false_assertions_export_as_negated_checks():
    false_step = Step.create(
        Action.ASSERT,
        locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "submit_button"),
        assertion=Assertion("enabled", False),
    )
    android = Project.create("Negated", Platform.ANDROID, ApplicationTarget(name="App", package_name="com.x"))
    android.steps = [false_step]
    ios = Project.create("Negated iOS", Platform.IOS, ApplicationTarget(name="App", bundle_id="com.x"))
    ios.steps = [false_step]

    assert "assert not element.is_enabled()" in export_project(android, "appium-python").files["test_flow.py"]
    assert "!(await element" in export_project(android, "appium-typescript").files["test-flow.ts"]
    assert "!(await element" in export_project(android, "appium-javascript").files["test-flow.js"]
    assert "Assertions.assertFalse(" in export_project(android, "appium-java").files["src/test/java/NegatedTest.java"]
    assert "Is.False" in export_project(android, "appium-csharp").files["NegatedTest.cs"]
    assert "if actual0 {" in export_project(android, "appium-go").files["flow_test.go"]
    assert "org.hamcrest.CoreMatchers.not(isEnabled())" in export_project(android, "espresso-kotlin").files["app/src/androidTest/java/com/qamobilester/exported/RecordedFlowTest.kt"]
    assert "XCTAssertFalse(" in export_project(ios, "xcuitest-swift").files["RecordedFlowTests.swift"]


def test_exporters_handle_none_assertion_default_launch_and_empty_expected_text():
    ios_assert_none = Project.create("Assert None", Platform.IOS, ApplicationTarget(name="X", bundle_id="com.ios.app"))
    ios_assert_none.steps.append(
        Step.create(Action.ASSERT, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "status"), assertion=None)
    )
    swift_source = export_project(ios_assert_none, "xcuitest-swift").files["RecordedFlowTests.swift"]
    assert "XCTAssertTrue(element0.exists)" in swift_source

    launch_default = Project.create("Launch Default", Platform.ANDROID, ApplicationTarget(name="X", package_name="com.default.app"))
    launch_default.steps.extend([
        Step.create(Action.LAUNCH),
        Step.create(
            Action.ASSERT,
            locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "lbl"),
            value="ignored-fallback",
            assertion=Assertion("text", ""),
        ),
    ])
    for target, filename in (
        ("appium-java", "src/test/java/LaunchDefaultTest.java"),
        ("appium-csharp", "LaunchDefaultTest.cs"),
        ("appium-go", "flow_test.go"),
    ):
        source = export_project(launch_default, target).files[filename]
        assert "com.default.app" in source
        assert '"application"' not in source
        assert "ignored-fallback" not in source

    bad_coord = Project.create("Bad Coord", Platform.ANDROID, ApplicationTarget(name="X", package_name="com.x"))
    bad_coord.steps.append(Step.create(Action.TAP, locator=Locator(LocatorStrategy.COORDINATES, "10,bad")))
    with pytest.raises(ValueError):
        export_project(bad_coord, "espresso-kotlin")

