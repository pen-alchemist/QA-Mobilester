from __future__ import annotations

from ..model import Project, Step
from .common import enabled_steps, environment_name, json_string


def target(step: Step) -> str:
    locator = step.locator
    if not locator:
        return 'id: "missing-locator"'
    match locator.strategy.value:
        case "accessibilityId" | "semanticId" | "resourceId":
            return f"id: {json_string(locator.value)}"
        case "roleText" | "xpath":
            return f"text: {json_string(locator.value)}"
        case "coordinates":
            return f"point: {json_string(locator.value)}"
    raise ValueError(locator.strategy)


def command(step: Step) -> list[str]:
    element = target(step)
    match step.action.value:
        case "launch":
            return [f"- launchApp: {json_string(step.value or '')}"]
        case "tap":
            return [f"- tapOn:\n    {element}"]
        case "enterText":
            value = f"${{{environment_name(step.secret_ref)}}}" if step.secret_ref else json_string(step.value or "")
            return [f"- tapOn:\n    {element}", f"- inputText: {value}"]
        case "scroll":
            return [f"- scroll:\n    direction: {(step.direction or 'down').upper()}" + (f"\n    element:\n      {element}" if step.locator else "")]
        case "swipe":
            return [f"- swipe:\n    direction: {(step.direction or 'up').upper()}\n    duration: {step.duration_ms or 500}"]
        case "back":
            return ["- back"]
        case "wait":
            return [f"- extendedWaitUntil:\n    visible:\n      {element}\n    timeout: {step.timeout_ms or 10000}"] if step.locator else [f"- wait: {step.duration_ms or 1000}"]
        case "assert":
            if step.assertion and step.assertion.type == "text":
                expected_text = str(step.assertion.expected if step.assertion.expected is not None else (step.value or ""))
                return [f"- assertVisible:\n    text: {json_string(expected_text)}"]
            if not step.assertion or step.assertion.type == "visible":
                return [f"- assertVisible:\n    {element}"]
            return [f"- assertTrue: true == false # Unsupported {step.assertion.type} assertion; replace before running"]
    raise ValueError(step.action)


def export_maestro(project: Project) -> dict[str, str]:
    lines = [f"appId: {json_string(project.application_id)}", "---", f"- launchApp: {json_string(project.application_id)}"]
    for step in enabled_steps(project):
        if step.action.value != "launch":
            lines.extend(command(step))
    return {"flow.yaml": "\n".join(lines) + "\n"}
