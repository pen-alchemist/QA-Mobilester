from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess  # noqa: S404
import sys
import tomllib
import xml.etree.ElementTree as ET  # noqa: S405
from pathlib import Path
from types import SimpleNamespace

import pytest

from qa_mobilester.exporters import export_project
from qa_mobilester.model import Action, ApplicationTarget, Locator, LocatorStrategy, Platform, Project, Step

pytestmark = [pytest.mark.security, pytest.mark.static_security]

ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = ROOT / "src" / "qa_mobilester"
SCRIPTS_DIR = ROOT / "scripts"


def _python_files(*directories: Path) -> list[Path]:
    files: list[Path] = []
    for directory in directories:
        files.extend(sorted(directory.rglob("*.py")))
    return files


def _call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        parts = [func.attr]
        current = func.value
        while isinstance(current, ast.Attribute):
            parts.append(current.attr)
            current = current.value
        if isinstance(current, ast.Name):
            parts.append(current.id)
        return ".".join(reversed(parts))
    return ""


def run_local_security_tool(
    tool_name: str,
    args: list[str],
    *,
    root: Path = ROOT,
) -> tuple[bool, int, str]:
    """Run a local security CLI tool if installed; degrade gracefully when absent."""
    executable = shutil.which(tool_name)
    if not executable:
        return False, 0, f"{tool_name} not installed; covered by built-in AST and Ruff SAST checks"
    completed = subprocess.run(  # noqa: S603
        [executable, *args],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return True, completed.returncode, (completed.stdout + completed.stderr).strip()


def test_ast_no_dangerous_primitives_or_weak_crypto():
    forbidden_names = {"eval", "exec", "compile", "__import__"}
    forbidden_attrs = {
        "pickle.load",
        "pickle.loads",
        "marshal.load",
        "marshal.loads",
        "yaml.load",
        "yaml.unsafe_load",
        "os.system",
        "os.popen",
        "tempfile.mktemp",
        "hashlib.md5",
        "hashlib.sha1",
        "asyncio.create_subprocess_shell",
    }

    for path in _python_files(SRC_DIR, SCRIPTS_DIR):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        relative = path.relative_to(ROOT).as_posix()

        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = _call_name(node)
                assert name not in forbidden_names, f"{relative}: forbidden call {name}"
                assert name not in forbidden_attrs, f"{relative}: forbidden call {name}"
                if name.startswith("subprocess.") or name == "Popen":
                    shell_true = any(
                        kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                        for kw in node.keywords
                    )
                    assert not shell_true, f"{relative}: subprocess called with shell=True"

            if relative in {
                "src/qa_mobilester/storage.py",
                "src/qa_mobilester/bridge/security.py",
            }:
                if isinstance(node, ast.Import):
                    imported = {alias.name for alias in node.names}
                    assert "random" not in imported, f"{relative}: insecure random module imported"
                if isinstance(node, ast.ImportFrom):
                    assert node.module != "random", f"{relative}: insecure random module imported"
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    assert node.value.upper() not in {"ECB", "DES", "ARC4", "RC4"}, (
                        f"{relative}: weak cipher primitive {node.value}"
                    )

    api_source = (SRC_DIR / "bridge" / "api.py").read_text(encoding="utf-8")
    api_tree = ast.parse(api_source, filename="api.py")
    calls = {_call_name(node) for node in ast.walk(api_tree) if isinstance(node, ast.Call)}
    assert "hmac.compare_digest" in calls

    from qa_mobilester.bridge.api import create_app

    app = create_app("s" * 32)
    assert app.docs_url is None
    assert app.redoc_url is None
    assert app.openapi_url is None


def test_no_hardcoded_secrets_or_screenshots_in_repo_artifacts():
    secret_patterns = [
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----"),
        re.compile(r"AKIA[0-9A-Z]{16}"),
        re.compile(r"Authorization:\s*Bearer\s+[A-Za-z0-9._-]{20,}"),
    ]
    for path in _python_files(SRC_DIR, SCRIPTS_DIR):
        text = path.read_text(encoding="utf-8")
        for pattern in secret_patterns:
            assert not pattern.search(text), f"{path.name} matched secret pattern {pattern.pattern}"

    for recording_path in sorted((ROOT / "fixtures" / "recordings").glob("*.json")):
        payload = json.loads(recording_path.read_text(encoding="utf-8"))
        for step in payload["steps"]:
            assert "screenshot" not in step, f"{recording_path.name} retains screenshot"
            if step.get("secretRef"):
                assert not step.get("value"), f"{recording_path.name} retains plaintext secret value"

    for golden_path in sorted((ROOT / "tests" / "golden").glob("*.json")):
        raw = golden_path.read_text(encoding="utf-8")
        assert "super-secret-password" not in raw, f"{golden_path.name} leaks test secret"
        golden = json.loads(raw)
        embedded_recording = json.loads(golden["files"]["recording.json"])
        for step in embedded_recording["steps"]:
            assert "screenshot" not in step, f"{golden_path.name} recording.json retains screenshot"
            if step.get("secretRef"):
                assert not step.get("value"), f"{golden_path.name} retains plaintext secret value"


def test_mobile_manifests_and_dependency_configs_are_secure():
    android_ns = "{http://schemas.android.com/apk/res/android}"
    dangerous_permissions = {
        "READ_SMS",
        "RECEIVE_SMS",
        "READ_CONTACTS",
        "READ_CALL_LOG",
        "ACCESS_FINE_LOCATION",
        "RECORD_AUDIO",
        "CAMERA",
        "WRITE_EXTERNAL_STORAGE",
    }

    sample_project = Project.create(
        "Manifest audit",
        Platform.ANDROID,
        ApplicationTarget(name="Fixture", package_name="com.qamobilester.fixture"),
    )
    sample_project.steps.append(
        Step.create(Action.TAP, locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "login_button"))
    )
    exported_espresso = export_project(sample_project, "espresso-kotlin")

    manifests = [
        ("fixtures/android/AndroidManifest.xml", (ROOT / "fixtures" / "android" / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")),
        ("exported/espresso/AndroidManifest.xml", exported_espresso.files["app/src/main/AndroidManifest.xml"]),
    ]
    for label, xml_text in manifests:
        root_elem = ET.fromstring(xml_text)  # noqa: S314
        for app_elem in root_elem.findall("application"):
            assert app_elem.attrib.get(f"{android_ns}usesCleartextTraffic") != "true", label
            assert app_elem.attrib.get(f"{android_ns}debuggable") != "true", label
        for perm_elem in root_elem.findall("uses-permission"):
            name = perm_elem.attrib.get(f"{android_ns}name", "")
            assert not any(bad in name for bad in dangerous_permissions), f"{label}: {name}"

    buildozer_lines = (ROOT / "buildozer.spec").read_text(encoding="utf-8").splitlines()
    spec_kv = {
        line.split("=", 1)[0].strip(): line.split("=", 1)[1].strip()
        for line in buildozer_lines
        if "=" in line and not line.strip().startswith("#")
    }
    assert spec_kv.get("android.permissions") == "INTERNET"
    assert spec_kv.get("warn_on_root") == "1"

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps = list(pyproject["project"]["dependencies"])
    for extra in pyproject["project"]["optional-dependencies"].values():
        deps.extend(extra)
    for dep in deps:
        assert any(op in dep for op in (">=", "<=", "==", "~=", "<", ">")), f"Unconstrained dependency: {dep}"

    xml_namespaces = (
        "http://maven.apache.org/POM/4.0.0",
        "http://www.w3.org/2001/XMLSchema-instance",
        "http://schemas.android.com/apk/res/android",
    )
    for target in ("appium-java", "appium-csharp", "appium-typescript", "appium-python", "espresso-kotlin"):
        res = export_project(sample_project, target)
        for path, contents in res.files.items():
            if path in {"pom.xml", "build.gradle", "package.json", "ExportedFlow.csproj", "requirements.txt"}:
                sanitized = contents
                for ns in xml_namespaces:
                    sanitized = sanitized.replace(ns, "")
                assert "http://" not in sanitized, f"{target}/{path} uses insecure HTTP repository/reference"


def test_ruff_bandit_security_rules_pass():
    completed = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "ruff", "check", "src", "scripts", "tests", "--select", "S"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_optional_external_security_tools_runner(monkeypatch):
    # Live offline tool check: runs bandit locally if installed, or skips gracefully if absent
    ran, code, output = run_local_security_tool("bandit", ["-r", "src", "-q"])
    if ran:
        assert code == 0, output
    else:
        assert "not installed" in output

    # Simulated absent external tools (works in offline/no-tool environments)
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    for tool in ("bandit", "pip-audit", "semgrep"):
        installed, rc, msg = run_local_security_tool(tool, ["--version"])
        assert installed is False
        assert rc == 0
        assert "not installed" in msg

    # Simulated installed external tool returning clean status
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_a, **_kw: SimpleNamespace(returncode=0, stdout="0 issues found", stderr=""),
    )
    installed, rc, msg = run_local_security_tool("semgrep", ["--config", "auto", "src"])
    assert installed is True
    assert rc == 0
    assert "0 issues found" in msg
