import importlib
import json
import runpy

import httpx
import pytest
import uvicorn

from qa_mobilester.bridge.client import BridgeClient, BridgeError
from qa_mobilester.cli import main
from qa_mobilester.examples import representative_project
from qa_mobilester.model import Action, Platform, Step
from qa_mobilester.schema import project_to_dict

bridge_main = importlib.import_module("qa_mobilester.bridge.main")

pytestmark = pytest.mark.unit


class FakeAsyncClient:
    response = httpx.Response(200, json={"status": "ok"}, request=httpx.Request("GET", "http://bridge/health"))
    error = None
    requests = []

    def __init__(self, *args, **kwargs):
        self.headers = kwargs.get("headers", {})

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def request(self, method, url, **kwargs):
        type(self).requests.append((method, url, kwargs, self.headers))
        if self.error:
            raise self.error
        return self.response

    async def get(self, url):
        return self.response


@pytest.fixture(autouse=True)
def reset_fake_client():
    FakeAsyncClient.requests = []
    FakeAsyncClient.error = None
    FakeAsyncClient.response = httpx.Response(200, json={"status": "ok"}, request=httpx.Request("GET", "http://bridge/health"))


@pytest.mark.asyncio
async def test_bridge_client_full_workflow(monkeypatch, android_project):
    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    client = BridgeClient("http://bridge/", "token")
    assert await client.health() == {"status": "ok"}
    assert await client.devices() == {"status": "ok"}
    FakeAsyncClient.response = httpx.Response(200, json={"id": "session-1"})
    assert await client.create_session(android_project, udid="device-1") == "session-1"
    FakeAsyncClient.response = httpx.Response(200, json={"status": "passed"})
    assert await client.execute("session-1", Step.create(Action.BACK)) == {"status": "passed"}
    FakeAsyncClient.response = httpx.Response(204)
    assert await client.close_session("session-1") is None
    assert FakeAsyncClient.requests[-1][3]["Authorization"] == "Bearer token"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(500, text="bad gateway"), "invalid response"),
        (httpx.Response(401, json={"detail": "unauthorized"}), "unauthorized"),
    ],
)
async def test_bridge_client_response_errors(monkeypatch, response, message):
    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    FakeAsyncClient.response = response
    with pytest.raises(BridgeError, match=message):
        await BridgeClient("http://bridge", "token").devices()


@pytest.mark.asyncio
async def test_bridge_client_connection_error(monkeypatch):
    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    FakeAsyncClient.error = httpx.ConnectError("offline")
    with pytest.raises(BridgeError, match="connection failed"):
        await BridgeClient("http://bridge", "token").devices()


def test_cli_exports_recording(monkeypatch, tmp_path, capsys):
    recording = tmp_path / "recording.json"
    output = tmp_path / "export"
    recording.write_text(json.dumps(project_to_dict(representative_project(Platform.ANDROID))), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["qa-mobilester-export", str(recording), "appium-python", "--output", str(output)])
    main()
    assert (output / "test_flow.py").exists()
    assert (output / "recording.json").exists()
    assert "Exported" in capsys.readouterr().out


def test_cli_prints_compatibility_warnings(monkeypatch, tmp_path, capsys):
    recording = tmp_path / "ios_recording.json"
    output = tmp_path / "export_warn"
    recording.write_text(json.dumps(project_to_dict(representative_project(Platform.IOS))), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["qa-mobilester-export", str(recording), "espresso-kotlin", "--output", str(output)])
    main()
    out = capsys.readouterr().out
    assert "ERROR:" in out
    assert "does not support ios" in out


def test_bridge_cli_entry_points(monkeypatch, capsys):
    uvicorn_calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: uvicorn_calls.append((args, kwargs)))

    monkeypatch.setattr(bridge_main, "pairing_token", lambda: ("t" * 32, True))
    monkeypatch.setattr("sys.argv", ["qa-mobilester-bridge", "--host", "0.0.0.0", "--port", "9000"])  # noqa: S104
    bridge_main.main()
    out = capsys.readouterr().out
    assert f"Pairing token: {'t' * 32}" in out
    assert "http://0.0.0.0:9000" in out
    assert uvicorn_calls[-1][1]["host"] == "0.0.0.0"  # noqa: S104
    assert uvicorn_calls[-1][1]["port"] == 9000

    monkeypatch.setattr(bridge_main, "pairing_token", lambda: ("t" * 32, False))
    monkeypatch.setattr("sys.argv", ["qa-mobilester-bridge"])
    bridge_main.main()
    out2 = capsys.readouterr().out
    assert "Pairing token already configured" in out2
    assert "t" * 32 not in out2

    runpy.run_module("qa_mobilester.bridge.__main__", run_name="__main__")
    assert len(uvicorn_calls) == 3
