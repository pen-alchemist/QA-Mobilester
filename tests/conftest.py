import os

import allure
import pytest

from qa_mobilester.examples import representative_project
from qa_mobilester.model import Platform


@pytest.fixture
def android_project():
    return representative_project(Platform.ANDROID)


@pytest.fixture
def ios_project():
    return representative_project(Platform.IOS)


@pytest.fixture(scope="session")
def test_credentials():
    return {"username": "qa@example.test", "password": "test-only-password"}


@pytest.fixture(scope="session")
def appium_url():
    return os.environ.get("APPIUM_URL", "http://127.0.0.1:4723")


@pytest.fixture(scope="session")
def android_device_name():
    return os.environ.get("QA_ANDROID_DEVICE_NAME", "Android")


@pytest.fixture(scope="session")
def android_udid():
    return os.environ.get("QA_ANDROID_UDID")


@pytest.fixture(scope="session")
def bridge_auth_token():
    return "e2e-test-token-that-is-long-enough"


def pytest_collection_modifyitems(items):
    for item in items:
        parts = item.path.parts
        if "mobile" in parts:
            item.add_marker(allure.feature("Mobile Appium"))
            item.add_marker(allure.severity(allure.severity_level.CRITICAL))
        elif "e2e" in parts:
            item.add_marker(allure.feature("End-to-end workflows"))
            item.add_marker(allure.severity(allure.severity_level.BLOCKER))
        elif "security" in parts or item.get_closest_marker("security"):
            item.add_marker(allure.feature("Security tests"))
            item.add_marker(allure.severity(allure.severity_level.CRITICAL))
        else:
            item.add_marker(allure.feature("Unit and contract tests"))
            item.add_marker(allure.severity(allure.severity_level.NORMAL))
        item.add_marker(allure.story(item.name))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == "call" and report.failed and "android_driver" in item.fixturenames:
        driver = item.funcargs.get("android_driver")
        if driver:
            allure.attach(
                driver.get_screenshot_as_png(),
                name="Failure screenshot",
                attachment_type=allure.attachment_type.PNG,
            )
