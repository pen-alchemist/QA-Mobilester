import pytest

from qa_mobilester.examples import REGRESSION_SCENARIOS, representative_project
from qa_mobilester.exporters import export_project
from qa_mobilester.locators import locator_candidates, locator_score
from qa_mobilester.model import Locator, LocatorStrategy, Platform

pytestmark = pytest.mark.unit


def test_twenty_representative_regression_scenarios():
    assert len(REGRESSION_SCENARIOS) == 20
    assert len(set(REGRESSION_SCENARIOS)) == 20
    for platform in (Platform.ANDROID, Platform.IOS):
        project = representative_project(platform)
        for scenario in REGRESSION_SCENARIOS:
            result = export_project(project, "appium-python")
            assert result.files["test_flow.py"], scenario


def test_semantic_locators_outrank_fragile_fallbacks(android_project):
    step = android_project.steps[1]
    step.alternatives.append(Locator(LocatorStrategy.COORDINATES, "100,200"))
    ranked = locator_candidates(step)
    assert ranked[0].strategy in {LocatorStrategy.RESOURCE_ID, LocatorStrategy.ACCESSIBILITY_ID}
    assert ranked[-1].strategy == LocatorStrategy.COORDINATES
    assert locator_score(ranked[0]) > locator_score(ranked[-1])
