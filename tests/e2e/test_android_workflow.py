import os

import allure
import pytest
from fastapi.testclient import TestClient

from qa_mobilester.bridge.api import create_app
from qa_mobilester.model import Action, Assertion, Locator, LocatorStrategy, Step
from tests.framework.bridge_flow import BridgeFlow

pytestmark = pytest.mark.e2e


def accessibility(value):
    return Locator(LocatorStrategy.ACCESSIBILITY_ID, value)


@pytest.fixture(scope="module")
def bridge_client(bridge_auth_token):
    if os.environ.get("QA_MOBILESTER_DEVICE") != "1":
        pytest.skip("Set QA_MOBILESTER_DEVICE=1 to run end-to-end device tests")
    with TestClient(create_app(bridge_auth_token)) as client:
        yield client


@pytest.fixture
def bridge_flow(bridge_client, bridge_auth_token):
    flow = BridgeFlow(bridge_client, bridge_auth_token)
    yield flow
    flow.close()


@allure.title("Complete login recording and replay through the host bridge")
def test_record_replay_login_workflow(
    bridge_flow,
    appium_url,
    android_device_name,
    android_udid,
    test_credentials,
):
    bridge_flow.start_android_session(appium_url, android_device_name, android_udid)
    bridge_flow.execute(
        Step.create(
            Action.ENTER_TEXT,
            locator=accessibility("username_input"),
            value=test_credentials["username"],
        )
    )
    bridge_flow.execute(
        Step.create(
            Action.ENTER_TEXT,
            locator=accessibility("password_input"),
            secret_ref="QA_PASSWORD",
        ),
        {"QA_PASSWORD": test_credentials["password"]},
    )
    bridge_flow.execute(Step.create(Action.TAP, locator=accessibility("login_button")))
    alert = Step.create(
        Action.ASSERT,
        locator=Locator(LocatorStrategy.RESOURCE_ID, "android:id/message"),
        assertion=Assertion("text", "Welcome", timeout_ms=10000),
    )
    result = bridge_flow.execute(alert)
    assert result["stepId"] == alert.id
    bridge_flow.execute(
        Step.create(Action.TAP, locator=Locator(LocatorStrategy.RESOURCE_ID, "android:id/button1"))
    )
    bridge_flow.execute(
        Step.create(
            Action.ASSERT,
            locator=accessibility("status_label"),
            assertion=Assertion("text", "Welcome"),
        )
    )
