from .model import Locator, Step

SCORES = {
    "accessibilityId": 0.98,
    "resourceId": 0.95,
    "semanticId": 0.90,
    "roleText": 0.72,
    "xpath": 0.40,
    "coordinates": 0.15,
}


def locator_score(locator: Locator) -> float:
    return min(locator.confidence if locator.confidence is not None else 1.0, SCORES[locator.strategy.value])


def rank_locators(locators: list[Locator]) -> list[Locator]:
    return sorted(locators, key=locator_score, reverse=True)


def locator_candidates(step: Step) -> list[Locator]:
    return rank_locators([*([step.locator] if step.locator else []), *step.alternatives])


def locator_issues(step: Step) -> list[dict[str, str | None]]:
    if not step.locator or locator_score(step.locator) >= 0.7:
        return []
    return [{
        "severity": "warning", "step_id": step.id,
        "message": f"{step.locator.strategy.value} is fragile (confidence {locator_score(step.locator):.0%}); prefer a semantic identifier.",
    }]
