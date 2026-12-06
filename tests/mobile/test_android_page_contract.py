from __future__ import annotations

import pytest
from appium.webdriver.common.appiumby import AppiumBy

from tests.framework.android_pages import AndroidFixturePage

pytestmark = pytest.mark.integration


class FakeElement:
    def __init__(self, state: dict[str, object], name: str):
        self.state = state
        self.name = name

    def is_displayed(self) -> bool:
        return True

    def is_enabled(self) -> bool:
        return True

    @property
    def text(self) -> str:
        if self.name == "status_label":
            return str(self.state["status"])
        if self.name == "android:id/message":
            return str(self.state["alert"])
        return self.name

    def send_keys(self, value: str) -> None:
        self.state[self.name] = value

    def click(self) -> None:
        if self.name == "login_button":
            valid = bool(self.state["username_input"] and self.state["password_input"])
            msg = "Welcome" if valid else "Enter credentials"
            self.state["status"] = msg
            self.state["alert"] = msg
        elif self.name == "android:id/button1":
            self.state["alert"] = ""
        elif self.name == "submit_button":
            self.state["status"] = "Submitted"
        elif "Load delayed content" in self.name:
            self.state["status"] = "Delayed content ready"


class FakeDriver:
    def __init__(self):
        self.state: dict[str, object] = {
            "username_input": "",
            "password_input": "",
            "status": "Ready",
            "alert": "",
            "backed": False,
        }

    def find_element(self, by: str, value: str) -> FakeElement:
        assert by in {
            AppiumBy.ACCESSIBILITY_ID,
            AppiumBy.ID,
            AppiumBy.ANDROID_UIAUTOMATOR,
        }
        return FakeElement(self.state, value)

    def back(self) -> None:
        self.state["backed"] = True


def test_android_page_object_contract():
    driver = FakeDriver()
    page = AndroidFixturePage(driver, timeout=1)

    page.login("qa@example.test", "secret")
    page.accept_login_alert("Welcome")
    assert page.status() == "Welcome"

    page.login("", "")
    page.accept_login_alert("Enter credentials")
    assert page.status() == "Enter credentials"

    page.load_delayed_content()
    assert page.status() == "Delayed content ready"
    assert page.scroll_to_text("Dynamic row 20").is_displayed()

    assert page.is_submit_enabled() is True
    page.submit()
    assert page.status() == "Submitted"

    page.tap_back()
    assert driver.state["backed"] is True
