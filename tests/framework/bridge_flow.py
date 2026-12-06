import json
from typing import Any

import allure
from fastapi.testclient import TestClient

from qa_mobilester.model import Step
from qa_mobilester.schema import step_to_dict


class BridgeFlow:
    def __init__(self, client: TestClient, token: str):
        self.client = client
        self.headers = {"Authorization": f"Bearer {token}"}
        self.session: str | None = None

    @allure.step("Create an Android Appium session")
    def start_android_session(self, appium_url: str, device_name: str, udid: str | None = None) -> str:
        response = self.client.post(
            "/v1/sessions",
            headers=self.headers,
            json={
                "platform": "android",
                "application": {
                    "name": "Android fixture",
                    "packageName": "com.qamobilester.fixture",
                    "activity": ".MainActivity",
                },
                "appiumUrl": appium_url,
                "deviceName": device_name,
                "udid": udid,
            },
        )
        assert response.status_code == 201, response.text
        self.session = response.json()["id"]
        return self.session

    def execute(self, step: Step, secrets: dict[str, str] | None = None) -> dict[str, Any]:
        with allure.step(f"Execute {step.action} step through the bridge"):
            assert self.session is not None, "Start a session before executing steps"
            response = self.client.post(
                f"/v1/sessions/{self.session}/actions",
                headers=self.headers,
                json={"step": step_to_dict(step), "secrets": secrets or {}},
            )
            assert response.status_code == 200, response.text
            result = response.json()
            allure.attach(
                json.dumps(result, indent=2),
                name=f"Step result: {step.action}",
                attachment_type=allure.attachment_type.JSON,
            )
            assert result["status"] == "passed", result["detail"]
            return result

    @allure.step("Close the Appium session")
    def close(self):
        if self.session:
            self.client.delete(f"/v1/sessions/{self.session}", headers=self.headers)
            self.session = None
