from __future__ import annotations

import json

from ..model import Project, Step
from .common import enabled_steps, environment_name, json_string


def matcher(step: Step) -> str:
    locator = step.locator
    if not locator:
        return 'element(by.id("missing-locator"))'
    match locator.strategy.value:
        case "accessibilityId" | "semanticId" | "resourceId":
            return f"element(by.id({json_string(locator.value)}))"
        case "roleText":
            return f"element(by.text({json_string(locator.value)}))"
        case "xpath":
            return f"element(by.label({json_string(locator.value)}))"
        case "coordinates":
            return 'element(by.id("UNSUPPORTED_COORDINATES"))'
    raise ValueError(locator.strategy)


def command(step: Step) -> str:
    element = matcher(step)
    match step.action.value:
        case "launch":
            return "await device.launchApp({ newInstance: true });"
        case "tap":
            return f"await {element}.tap();"
        case "enterText":
            value = f"requireSecret({json_string(environment_name(step.secret_ref))})" if step.secret_ref else json_string(step.value or "")
            return f"await {element}.replaceText({value});"
        case "scroll":
            return f"await {element}.scroll({step.distance or 200}, {json_string(step.direction or 'down')});"
        case "swipe":
            return f"await {element}.swipe({json_string(step.direction or 'up')}, 'slow', {step.distance or 0.75});"
        case "back":
            return "await device.pressBack();"
        case "wait":
            return f"await waitFor({element}).toBeVisible().withTimeout({step.timeout_ms or 10000});" if step.locator else f"await new Promise(resolve => setTimeout(resolve, {step.duration_ms or 1000}));"
        case "assert":
            if step.assertion and step.assertion.type == "text":
                expected_text = str(step.assertion.expected if step.assertion.expected is not None else (step.value or ""))
                return f"await expect({element}).toHaveText({json_string(expected_text)});"
            if not step.assertion or step.assertion.type == "visible":
                return f"await expect({element}).toBeVisible();"
            return f"throw new Error({json_string('Unsupported Detox assertion: ' + step.assertion.type)});"
    raise ValueError(step.action)


def export_detox(project: Project, typescript: bool) -> dict[str, str]:
    extension = "ts" if typescript else "js"
    body = "\n".join(f"    {command(step)}" for step in enabled_steps(project))
    imports = "import { by, device, element, expect, waitFor } from 'detox';" if typescript else "const { by, device, element, expect, waitFor } = require('detox');"
    source = f'''{imports}

function requireSecret(name{": string" if typescript else ""}) {{
  const value = process.env[name];
  if (!value) throw new Error(`Missing environment variable: ${{name}}`);
  return value;
}}

describe({json_string(project.name)}, () => {{
  beforeAll(async () => {{
    await device.launchApp({{ newInstance: true }});
  }});

  it('replays the recorded flow', async () => {{
{body}
  }});
}});
'''
    transform = "  transform: { '^.+\\.tsx?$': ['ts-jest', { tsconfig: { allowJs: true } }] },\n" if typescript else ""
    jest = "module.exports = {\n  testTimeout: 120000,\n" + transform + "  reporters: ['detox/runners/jest/reporter'],\n  testEnvironment: 'detox/runners/jest/testEnvironment',\n  setupFilesAfterEnv: ['detox/runners/jest/adapter'],\n};\n"
    config = {
        "testRunner": {"args": {"config": "e2e/jest.config.js"}, "type": "jest"},
        "apps": {"fixture": {"type": "android.apk" if project.platform.value == "android" else "ios.app", "binaryPath": "android/app/build/outputs/apk/debug/app-debug.apk" if project.platform.value == "android" else "ios/build/Build/Products/Debug-iphonesimulator/Fixture.app"}},
        "devices": {"simulator": {"type": "android.emulator" if project.platform.value == "android" else "ios.simulator", "device": {"type": "Pixel_7" if project.platform.value == "android" else "iPhone 15"}}},
        "configurations": {project.platform.value: {"device": "simulator", "app": "fixture"}},
    }
    dependencies = {"detox": "^20.40.0", "jest": "^29.7.0"}
    if typescript:
        dependencies.update({"typescript": "^5.9.3", "ts-jest": "^29.4.0", "@types/jest": "^29.5.14", "@types/node": "^24.0.0"})
    files = {
        f"e2e/flow.{extension}": source,
        "e2e/jest.config.js": jest,
        ".detoxrc.json": json.dumps(config, indent=2) + "\n",
        "package.json": json.dumps({"private": True, "scripts": {"test": f"detox test --configuration {project.platform.value}"}, "devDependencies": dependencies}, indent=2) + "\n",
    }
    if typescript:
        files["tsconfig.json"] = json.dumps({"compilerOptions": {"target": "ES2022", "module": "CommonJS", "moduleResolution": "Node", "strict": True, "skipLibCheck": True, "esModuleInterop": True, "types": ["jest", "node"]}, "include": ["e2e/flow.ts"]}, indent=2) + "\n"
    return files
