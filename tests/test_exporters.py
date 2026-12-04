import json
from pathlib import Path

import yaml

from qa_mobilester.compatibility import EXPORT_TARGETS
from qa_mobilester.exporters import export_project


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
