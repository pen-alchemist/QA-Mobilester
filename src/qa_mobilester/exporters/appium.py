from __future__ import annotations

import json
import pprint
import re

from ..model import Locator, Platform, Project, Step
from .common import class_name, enabled_steps, environment_name, json_string, secret_text


def xpath_literal(value: str) -> str:
    if "'" not in value:
        return f"'{value}'"
    if '"' not in value:
        return f'"{value}"'
    return "concat(" + ", \"'\", ".join(f"'{part}'" for part in value.split("'")) + ")"


def webdriver_locator(locator: Locator) -> tuple[str, str]:
    match locator.strategy.value:
        case "accessibilityId" | "semanticId":
            return "accessibility id", locator.value
        case "resourceId":
            return "id", locator.value
        case "roleText":
            literal = xpath_literal(locator.value)
            return "xpath", f"//*[@text={literal} or @label={literal} or @content-desc={literal}]"
        case "xpath":
            return "xpath", locator.value
        case "coordinates":
            raise ValueError("Coordinates use pointer actions, not element lookup")
    raise ValueError(f"Unsupported locator: {locator.strategy}")


def candidates(step: Step) -> list[tuple[str, str]]:
    locators = [step.locator, *step.alternatives]
    return [webdriver_locator(locator) for locator in locators if locator and locator.strategy.value != "coordinates"]


def python_command(step: Step) -> list[str]:
    locators = repr(candidates(step))
    match step.action.value:
        case "launch":
            return ["driver.activate_app(APP_ID)"]
        case "tap":
            if step.locator and step.locator.strategy.value == "coordinates":
                x, y = [int(value.strip()) for value in step.locator.value.split(",")]
                return [f"tap_coordinates({x}, {y})"]
            return [f"element = wait_for({locators})", "element.click()"]
        case "enterText":
            value = secret_text(step, "python") if step.secret_ref else repr(step.value or "")
            return [f"element = wait_for({locators})", f"element.send_keys({value})"]
        case "scroll" | "swipe":
            return [f"swipe({(step.direction or 'up')!r}, {step.duration_ms or 500})"]
        case "back":
            return ["driver.back()"]
        case "wait":
            return [f"wait_for({locators}, {step.timeout_ms or 10000})"] if step.locator else [f"time.sleep({(step.duration_ms or 1000) / 1000:g})"]
        case "assert":
            assertion = step.assertion
            lines = [f"element = wait_for({locators})"]
            if assertion and assertion.type == "text":
                expected_text = str(assertion.expected if assertion.expected is not None else (step.value or ""))
                lines.append(f"assert element.text == {expected_text!r}")
            else:
                method = {"enabled": "is_enabled", "selected": "is_selected"}.get(assertion.type if assertion else "visible", "is_displayed")
                prefix = "not " if assertion and assertion.expected is False else ""
                lines.append(f"assert {prefix}element.{method}()")
            return lines
    raise ValueError(f"Unsupported action {step.action}")


def export_appium_python(project: Project) -> dict[str, str]:
    body = "\n".join(f"        {line}" for step in enabled_steps(project) for line in python_command(step))
    capabilities = {
        "platformName": project.platform.value,
        "appium:automationName": "UiAutomator2" if project.platform == Platform.ANDROID else "XCUITest",
        "appium:deviceName": "QA Mobilester",
        "appium:appPackage": project.application.package_name,
        "appium:appActivity": project.application.activity,
        "appium:bundleId": project.application.bundle_id,
        "appium:noReset": True,
    }
    capabilities = {key: value for key, value in capabilities.items() if value is not None}
    source = f'''import os
import time
import unittest

from appium import webdriver
from appium.options.android import UiAutomator2Options
from appium.options.ios import XCUITestOptions
from selenium.webdriver.common.actions.action_builder import ActionBuilder
from selenium.webdriver.common.actions.pointer_input import PointerInput
from selenium.webdriver.support.ui import WebDriverWait

APP_ID = {project.application_id!r}


class {class_name(project.name)}(unittest.TestCase):
    def setUp(self):
        capabilities = {pprint.pformat(capabilities, indent=8, sort_dicts=False)}
        options = UiAutomator2Options() if {project.platform.value!r} == "android" else XCUITestOptions()
        options.load_capabilities(capabilities)
        self.driver = webdriver.Remote(os.getenv("APPIUM_URL", "http://127.0.0.1:4723"), options=options)

    def tearDown(self):
        self.driver.quit()

    def wait_for(self, locators, timeout_ms=10000):
        def locate(driver):
            for strategy, value in locators:
                elements = driver.find_elements(strategy, value)
                if elements:
                    return elements[0]
            return False
        return WebDriverWait(self.driver, timeout_ms / 1000).until(locate)

    def tap_coordinates(self, x, y):
        finger = PointerInput("touch", "finger")
        actions = ActionBuilder(self.driver, mouse=finger)
        actions.pointer_action.move_to_location(x, y)
        actions.pointer_action.pointer_down()
        actions.pointer_action.pointer_up()
        actions.perform()

    def swipe(self, direction, duration):
        size = self.driver.get_window_size()
        center_x, center_y = size["width"] // 2, size["height"] // 2
        offset_x, offset_y = size["width"] // 3, size["height"] // 3
        start = {{"up": (center_x, center_y + offset_y), "down": (center_x, center_y - offset_y),
                 "left": (center_x + offset_x, center_y), "right": (center_x - offset_x, center_y)}}[direction]
        end = {{"up": (center_x, center_y - offset_y), "down": (center_x, center_y + offset_y),
               "left": (center_x - offset_x, center_y), "right": (center_x + offset_x, center_y)}}[direction]
        finger = PointerInput("touch", "finger")
        actions = ActionBuilder(self.driver, mouse=finger)
        actions.pointer_action.move_to_location(*start)
        actions.pointer_action.pointer_down()
        actions.pointer_action.pause(duration / 1000)
        actions.pointer_action.move_to_location(*end)
        actions.pointer_action.pointer_up()
        actions.perform()

    def test_recorded_flow(self):
        driver = self.driver
        wait_for = self.wait_for
        tap_coordinates = self.tap_coordinates
        swipe = self.swipe
{body}


if __name__ == "__main__":
    unittest.main()
'''
    return {
        "test_flow.py": source,
        "requirements.txt": "Appium-Python-Client==5.1.0\nselenium==4.27.1\n",
    }


def wdio_selector(strategy: str, value: str) -> str:
    if strategy == "accessibility id":
        return f"~{value}"
    if strategy == "id":
        return f"id={value}"
    return value


def wdio_command(step: Step) -> list[str]:
    selectors = json.dumps([wdio_selector(*locator) for locator in candidates(step)])
    match step.action.value:
        case "launch":
            return ["await driver.execute('mobile: activateApp', { appId: APP_ID });"]
        case "tap":
            if step.locator and step.locator.strategy.value == "coordinates":
                x, y = [int(value.strip()) for value in step.locator.value.split(",")]
                return [f"await tapCoordinates({x}, {y});"]
            return [f"await (await findElement({selectors})).click();"]
        case "enterText":
            value = f"requireSecret({json_string(environment_name(step.secret_ref))})" if step.secret_ref else json_string(step.value or "")
            return [f"await (await findElement({selectors})).setValue({value});"]
        case "scroll" | "swipe":
            return [f"await driver.swipe({{ direction: {json_string(step.direction or 'up')}, percent: 0.75, duration: {step.duration_ms or 500} }});"]
        case "back":
            return ["await driver.back();"]
        case "wait":
            return [f"await findElement({selectors}, {step.timeout_ms or 10000});"] if step.locator else [f"await driver.pause({step.duration_ms or 1000});"]
        case "assert":
            assertion = step.assertion
            variable = f"element{re.sub(r'[^A-Za-z0-9_]', '_', step.id)}"
            lines = [f"const {variable} = await findElement({selectors});"]
            if assertion and assertion.type == "text":
                expected_text = str(assertion.expected if assertion.expected is not None else (step.value or ""))
                lines.append(f"assert.equal(await {variable}.getText(), {json_string(expected_text)});")
            else:
                method = {"enabled": "isEnabled", "selected": "isSelected"}.get(assertion.type if assertion else "visible", "isDisplayed")
                check = f"!(await {variable}.{method}())" if assertion and assertion.expected is False else f"await {variable}.{method}()"
                lines.append(f"assert.ok({check});")
            return lines
    raise ValueError(f"Unsupported action {step.action}")


def export_appium_webdriverio(project: Project, typescript: bool) -> dict[str, str]:
    extension = "ts" if typescript else "js"
    body = "\n".join(f"  {line}" for step in enabled_steps(project) for line in wdio_command(step))
    capabilities = {
        "platformName": project.platform.value,
        "appium:automationName": "UiAutomator2" if project.platform == Platform.ANDROID else "XCUITest",
        "appium:deviceName": "QA Mobilester",
        "appium:appPackage": project.application.package_name,
        "appium:appActivity": project.application.activity,
        "appium:bundleId": project.application.bundle_id,
    }
    capabilities = {key: value for key, value in capabilities.items() if value is not None}
    source = f'''import assert from "node:assert/strict";
import {{ remote }} from "webdriverio";

const APP_ID = {json_string(project.application_id)};
const driver = await remote({{
  hostname: new URL(process.env.APPIUM_URL || "http://127.0.0.1:4723").hostname,
  port: Number(new URL(process.env.APPIUM_URL || "http://127.0.0.1:4723").port || 4723),
  path: new URL(process.env.APPIUM_URL || "http://127.0.0.1:4723").pathname,
  capabilities: {json.dumps(capabilities, indent=4)}
}});

function requireSecret(name{": string" if typescript else ""}){": string" if typescript else ""} {{
  const value = process.env[name];
  if (!value) throw new Error(`Missing environment variable: ${{name}}`);
  return value;
}}

async function findElement(selectors{": string[]" if typescript else ""}, timeout = 10000) {{
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {{
    for (const selector of selectors) {{
      const elements = await driver.$$(selector);
      if (await elements.length) return elements[0];
    }}
    await driver.pause(100);
  }}
  throw new Error(`Element not found: ${{selectors.join(", ")}}`);
}}

async function tapCoordinates(x{": number" if typescript else ""}, y{": number" if typescript else ""}) {{
  await driver.action("pointer", {{ parameters: {{ pointerType: "touch" }} }})
    .move({{ x, y }}).down().up().perform();
}}

try {{
{body}
}} finally {{
  await driver.deleteSession();
}}
'''
    files = {
        f"test-flow.{extension}": source,
        "package.json": json.dumps({
            "private": True, "type": "module", "scripts": {"test": ("tsx test-flow.ts" if typescript else "node test-flow.js")},
            "dependencies": {"webdriverio": "^9.20.0"},
            **({"devDependencies": {"tsx": "^4.20.0", "typescript": "^5.9.3", "@types/node": "^24.0.0"}} if typescript else {}),
        }, indent=2) + "\n",
    }
    if typescript:
        files["tsconfig.json"] = json.dumps({"compilerOptions": {"target": "ES2022", "module": "NodeNext", "moduleResolution": "NodeNext", "strict": True, "skipLibCheck": True, "types": ["node"]}}, indent=2) + "\n"
    return files
