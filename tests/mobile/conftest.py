import os

import pytest
from appium import webdriver
from appium.options.android import UiAutomator2Options

from tests.framework.android_pages import AndroidFixturePage


@pytest.fixture(scope="session")
def android_driver(appium_url, android_device_name, android_udid):
    if os.environ.get("QA_MOBILESTER_DEVICE") != "1":
        pytest.skip("Set QA_MOBILESTER_DEVICE=1 to run real-device tests")
    options = UiAutomator2Options()
    options.platform_name = "Android"
    options.device_name = android_device_name
    options.udid = android_udid
    options.app_package = "com.qamobilester.fixture"
    options.app_activity = ".MainActivity"
    options.no_reset = True
    options.new_command_timeout = 300
    driver = webdriver.Remote(appium_url, options=options)
    yield driver
    driver.quit()


@pytest.fixture
def fixture_page(android_driver):
    return AndroidFixturePage(android_driver)
