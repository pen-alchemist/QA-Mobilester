import allure
from appium.webdriver.common.appiumby import AppiumBy
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support import expected_conditions
from selenium.webdriver.support.ui import WebDriverWait


class AndroidFixturePage:
    def __init__(self, driver: WebDriver, timeout: int = 10):
        self.driver = driver
        self.wait = WebDriverWait(driver, timeout)

    def find(self, strategy: str, value: str):
        return self.wait.until(expected_conditions.visibility_of_element_located((strategy, value)))

    def accessibility(self, value: str):
        return self.find(AppiumBy.ACCESSIBILITY_ID, value)

    def resource_id(self, value: str):
        return self.find(AppiumBy.ID, value)

    def ui_selector(self, value: str):
        return self.find(AppiumBy.ANDROID_UIAUTOMATOR, f'new UiSelector().text("{value}")')

    @allure.step("Sign in as {username}")
    def login(self, username: str, password: str):
        self.accessibility("username_input").send_keys(username)
        self.accessibility("password_input").send_keys(password)
        self.accessibility("login_button").click()

    @allure.step("Validate and dismiss the login alert")
    def accept_login_alert(self, expected_message: str):
        message = self.resource_id("android:id/message")
        assert message.text == expected_message
        self.resource_id("android:id/button1").click()

    def status(self) -> str:
        return self.accessibility("status_label").text

    @allure.step("Load delayed content")
    def load_delayed_content(self):
        self.ui_selector("Load delayed content").click()
        status = self.accessibility("status_label")
        self.wait.until(lambda _driver: status.text == "Delayed content ready")

    @allure.step("Scroll to {text}")
    def scroll_to_text(self, text: str):
        return self.find(
            AppiumBy.ANDROID_UIAUTOMATOR,
            f'new UiScrollable(new UiSelector().scrollable(true)).scrollTextIntoView("{text}")',
        )

    @allure.step("Submit the fixture form")
    def submit(self):
        self.accessibility("submit_button").click()

    def is_submit_enabled(self) -> bool:
        return self.accessibility("submit_button").is_enabled()

    @allure.step("Navigate back on Android")
    def tap_back(self):
        self.driver.back()
