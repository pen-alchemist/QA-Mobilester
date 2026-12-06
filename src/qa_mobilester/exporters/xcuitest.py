from __future__ import annotations

from ..model import Project, Step
from .common import enabled_steps, environment_name, json_string


def element(step: Step) -> str:
    locator = step.locator
    if not locator:
        return 'app.descendants(matching: .any)["missing-locator"].firstMatch'
    match locator.strategy.value:
        case "accessibilityId" | "semanticId" | "xpath":
            return f"app.descendants(matching: .any)[{json_string(locator.value)}].firstMatch"
        case "roleText":
            return f"app.staticTexts[{json_string(locator.value)}].firstMatch"
        case "resourceId":
            return 'app.descendants(matching: .any)["UNSUPPORTED_ANDROID_RESOURCE_ID"].firstMatch'
        case "coordinates":
            return "app"
    raise ValueError(locator.strategy)


def command(step: Step, index: int) -> list[str]:
    name = f"element{index}"
    lines = [f"let {name} = {element(step)}"] if step.locator and step.locator.strategy.value != "coordinates" else []
    target = name if lines else "app"
    match step.action.value:
        case "launch":
            return ["app.launch()"]
        case "tap":
            if step.locator and step.locator.strategy.value == "coordinates":
                x, y = [int(value.strip()) for value in step.locator.value.split(",")]
                return [f"app.coordinate(withNormalizedOffset: CGVector(dx: {x / 100:g}, dy: {y / 100:g})).tap()"]
            return [*lines, f"XCTAssertTrue({target}.waitForExistence(timeout: {(step.timeout_ms or 10000) / 1000:g}))", f"{target}.tap()"]
        case "enterText":
            value = f"ProcessInfo.processInfo.environment[{json_string(environment_name(step.secret_ref))}]!" if step.secret_ref else json_string(step.value or "")
            return [*lines, f"XCTAssertTrue({target}.waitForExistence(timeout: 10))", f"{target}.tap()", f"{target}.typeText({value})"]
        case "scroll" | "swipe":
            gesture = {"down": "swipeDown", "left": "swipeLeft", "right": "swipeRight"}.get(step.direction or "up", "swipeUp")
            return [f"app.{gesture}()"]
        case "back":
            return ["app.navigationBars.buttons.element(boundBy: 0).tap()"]
        case "wait":
            return [*lines, f"XCTAssertTrue({target}.waitForExistence(timeout: {(step.timeout_ms or 10000) / 1000:g}))"] if step.locator else [f"Thread.sleep(forTimeInterval: {(step.duration_ms or 1000) / 1000:g})"]
        case "assert":
            assertion = step.assertion
            if assertion and assertion.type == "text":
                expected_text = str(assertion.expected if assertion.expected is not None else (step.value or ""))
                return [*lines, f"XCTAssertEqual({target}.label, {json_string(expected_text)})"]
            prop = "isEnabled" if assertion and assertion.type == "enabled" else "isSelected" if assertion and assertion.type == "selected" else "exists"
            expected_false = assertion is not None and assertion.expected is False
            return [*lines, f"XCTAssert{'False' if expected_false else 'True'}({target}.{prop})"]
    raise ValueError(step.action)


def export_xcuitest(project: Project) -> dict[str, str]:
    body = "\n".join(f"        {line}" for index, step in enumerate(enabled_steps(project)) for line in command(step, index))
    source = f'''import XCTest

final class RecordedFlowTests: XCTestCase {{
    private var app: XCUIApplication!

    override func setUpWithError() throws {{
        continueAfterFailure = false
        app = XCUIApplication(bundleIdentifier: {json_string(project.application_id)})
        app.launch()
    }}

    func testRecordedFlow() throws {{
{body}
    }}
}}
'''
    return {
        "RecordedFlowTests.swift": source,
        "project.yml": "name: QAMobilesterExport\noptions:\n  bundleIdPrefix: com.qamobilester\ntargets:\n  RecordedFlowTests:\n    type: bundle.ui-testing\n    platform: iOS\n    sources: [RecordedFlowTests.swift]\n",
    }
