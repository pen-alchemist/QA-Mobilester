import allure
import pytest

pytestmark = pytest.mark.mobile


@allure.title("Android user can sign in through the native form")
def test_login_form_on_android(fixture_page, test_credentials):
    fixture_page.login(**test_credentials)
    fixture_page.accept_login_alert("Welcome")
    assert fixture_page.status() == "Welcome"


@allure.title("Android screen supports delayed content and scrolling")
def test_delayed_content_and_scroll_on_android(fixture_page):
    fixture_page.load_delayed_content()
    assert fixture_page.status() == "Delayed content ready"
    assert fixture_page.scroll_to_text("Dynamic row 20").is_displayed()


@allure.title("Android login validates empty credentials via alert dialog")
def test_empty_login_alert_on_android(fixture_page):
    fixture_page.login("", "")
    fixture_page.accept_login_alert("Enter credentials")
    assert fixture_page.status() == "Enter credentials"


@allure.title("Android submit button updates fixture status")
def test_submit_action_on_android(fixture_page):
    assert fixture_page.is_submit_enabled()
    fixture_page.submit()
    assert fixture_page.status() == "Submitted"
