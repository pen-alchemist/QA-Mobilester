import asyncio
import os
import shutil
from types import SimpleNamespace

import httpx
import pytest

from qa_mobilester.bridge.appium import AppiumAdapter, AppiumError
from qa_mobilester.model import Action, Assertion, Locator, LocatorStrategy, Platform, Step

pytestmark = pytest.mark.integration


def handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/session":
        return httpx.Response(200, json={"value": {"sessionId": "remote-1"}})
    if path.endswith("/elements"):
        return httpx.Response(200, json={"value": [{"ELEMENT": "element-1"}]})
    if path.endswith("/text"):
        return httpx.Response(200, json={"value": "Welcome"})
    if path.endswith(("/enabled", "/selected", "/displayed")):
        return httpx.Response(200, json={"value": True})
    if path.endswith("/window/rect"):
        return httpx.Response(200, json={"value": {"width": 1080, "height": 1920}})
    if path.endswith("/screenshot"):
        return httpx.Response(200, json={"value": "cG5n"})
    return httpx.Response(200, json={"value": None})


async def execute(step: Step):
    adapter = AppiumAdapter(transport=httpx.MockTransport(handler))
    session = await adapter.create_session(
        Platform.ANDROID,
        {"packageName": "com.fixture", "activity": ".MainActivity"},
        appium_url="http://appium/",
        device_name="Pixel",
        udid="emulator-5554",
    )
    return await adapter.execute(session.id, step)


def locator(strategy=LocatorStrategy.ACCESSIBILITY_ID):
    return Locator(strategy, "target")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "step",
    [
        Step.create(Action.LAUNCH),
        Step.create(Action.TAP, locator=locator()),
        Step.create(Action.TAP, locator=Locator(LocatorStrategy.COORDINATES, "10,20")),
        Step.create(Action.ENTER_TEXT, locator=locator(), value="hello"),
        Step.create(Action.SCROLL, direction="up"),
        Step.create(Action.SWIPE, direction="down"),
        Step.create(Action.SWIPE, direction="left"),
        Step.create(Action.SWIPE, direction="right"),
        Step.create(Action.BACK),
        Step.create(Action.WAIT, duration_ms=0),
        Step.create(Action.WAIT, locator=locator()),
        Step.create(Action.ASSERT, locator=locator(), assertion=Assertion("text", "Welcome")),
        Step.create(Action.ASSERT, locator=locator(), assertion=Assertion("enabled", True)),
        Step.create(Action.ASSERT, locator=locator(), assertion=Assertion("selected", True)),
        Step.create(Action.ASSERT, locator=locator(), assertion=Assertion("visible", True)),
    ],
)
async def test_adapter_executes_every_supported_action(step):
    result = await execute(step)
    assert result["status"] == "passed"
    assert result["screenshot"] == "cG5n"


@pytest.mark.asyncio
async def test_secret_text_and_boolean_assertion_failure():
    secret = Step.create(Action.ENTER_TEXT, locator=locator(), secret_ref="PASSWORD")
    adapter = AppiumAdapter(transport=httpx.MockTransport(handler))
    session = await adapter.create_session(Platform.ANDROID, {"packageName": "com.fixture"}, appium_url="http://appium")
    assert (await adapter.execute(session.id, secret, {"PASSWORD": "hidden"}))["status"] == "passed"
    assert "not supplied" in (await adapter.execute(session.id, secret))["detail"]
    wrong = Step.create(Action.ASSERT, locator=locator(), assertion=Assertion("enabled", False))
    assert "Expected enabled" in (await adapter.execute(session.id, wrong))["detail"]


@pytest.mark.asyncio
async def test_session_errors_and_recovery():
    requests = 0

    def recovering_handler(request):
        nonlocal requests
        if request.url.path == "/session":
            requests += 1
            return httpx.Response(200, json={"value": {"sessionId": f"remote-{requests}"}})
        if request.url.path.endswith("/elements") and "remote-1" in request.url.path:
            return httpx.Response(404, json={"value": {"error": "invalid session id", "message": "expired"}})
        return handler(request)

    adapter = AppiumAdapter(transport=httpx.MockTransport(recovering_handler))
    session = await adapter.create_session(Platform.ANDROID, {"packageName": "com.fixture"}, appium_url="http://appium")
    result = await adapter.execute(session.id, Step.create(Action.TAP, locator=locator()))
    assert result["status"] == "passed", result["detail"]
    assert result["detail"].startswith("Recovered session")
    await adapter.close_session(session.id)
    with pytest.raises(AppiumError, match="Session not found"):
        await adapter.close_session(session.id)
    with pytest.raises(AppiumError, match="reconnect"):
        await adapter.execute("missing", Step.create(Action.BACK))


@pytest.mark.asyncio
async def test_session_creation_and_recovery_edge_failures():
    # Missing sessionId during create_session
    no_sid = AppiumAdapter(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"value": {}})))
    with pytest.raises(AppiumError, match="did not return a session ID"):
        await no_sid.create_session(Platform.ANDROID, {"packageName": "com.fixture"}, appium_url="http://appium")

    # Missing sessionId during _recover
    count = 0

    def recover_empty(request: httpx.Request) -> httpx.Response:
        nonlocal count
        if request.url.path == "/session":
            count += 1
            return httpx.Response(200, json={"value": {"sessionId": "r1"} if count == 1 else {}})
        return httpx.Response(404, json={"value": {"error": "invalid session id", "message": "gone"}})

    adapter = AppiumAdapter(transport=httpx.MockTransport(recover_empty))
    session = await adapter.create_session(Platform.ANDROID, {"packageName": "com.fixture"}, appium_url="http://appium")
    with pytest.raises(AppiumError, match="recovery failed"):
        await adapter.execute(session.id, Step.create(Action.BACK))

    # Recovery succeeds, but re-executed command fails and screenshot fails too
    def recover_then_fail(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json={"value": {"sessionId": "r2"}})
        if request.url.path.endswith("/back") and "r1" in request.url.path:
            return httpx.Response(404, json={"value": {"error": "invalid session id", "message": "gone"}})
        if request.url.path.endswith("/back") and "r2" in request.url.path:
            return httpx.Response(500, json={"value": {"message": "device error"}})
        if request.url.path.endswith("/screenshot"):
            return httpx.Response(500, json={"value": {"message": "no screen"}})
        return handler(request)

    adapter2 = AppiumAdapter(transport=httpx.MockTransport(recover_then_fail))
    s2 = await adapter2.create_session(Platform.ANDROID, {"packageName": "com.fixture"}, appium_url="http://appium")
    s2.appium_session = "r1"
    failed = await adapter2.execute(s2.id, Step.create(Action.BACK))
    assert failed["status"] == "failed"
    assert "Appium 500: device error" in failed["detail"]
    assert failed["screenshot"] is None


@pytest.mark.asyncio
async def test_fallback_locator_invalid_swipe_and_unsupported_action():
    def fallback_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/elements"):
            payload = request.read().decode("utf-8")
            if "primary" in payload:
                return httpx.Response(500, json={"value": {"message": "bad selector"}})
            return httpx.Response(200, json={"value": [{"ELEMENT": "fallback-el"}]})
        return handler(request)

    adapter = AppiumAdapter(timeout=1, transport=httpx.MockTransport(fallback_handler))
    session = await adapter.create_session(Platform.ANDROID, {"packageName": "com.fixture"}, appium_url="http://appium")
    step = Step.create(
        Action.TAP,
        locator=Locator(LocatorStrategy.ACCESSIBILITY_ID, "primary"),
        alternatives=[Locator(LocatorStrategy.RESOURCE_ID, "secondary")],
        timeout_ms=200,
    )
    assert (await adapter.execute(session.id, step))["status"] == "passed"

    bad_swipe = await adapter.execute(session.id, Step.create(Action.SWIPE, direction="diagonal"))
    assert bad_swipe["status"] == "failed"
    assert "Unknown swipe direction" in bad_swipe["detail"]

    unsupported = await adapter.execute(session.id, SimpleNamespace(id="s_bad", action="unknown", locator=None))  # type: ignore[arg-type]
    assert unsupported["status"] == "failed"
    assert "Unsupported action" in unsupported["detail"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("application", "platform", "message"),
    [({}, Platform.ANDROID, "packageName"), ({}, Platform.IOS, "bundleId")],
)
async def test_application_identifiers_are_required(application, platform, message):
    adapter = AppiumAdapter()
    with pytest.raises(AppiumError, match=message):
        await adapter.create_session(platform, application, appium_url="http://appium")


@pytest.mark.asyncio
async def test_protocol_and_transport_errors_are_normalized(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _cmd: None)
    monkeypatch.delenv("ANDROID_HOME", raising=False)

    adapter = AppiumAdapter(transport=httpx.MockTransport(lambda request: httpx.Response(200, text="not-json")))
    with pytest.raises(AppiumError, match="non-JSON"):
        await adapter.create_session(Platform.ANDROID, {"packageName": "com.fixture"}, appium_url="http://appium")

    def unavailable(request):
        raise httpx.ConnectError("offline", request=request)

    adapter = AppiumAdapter(transport=httpx.MockTransport(unavailable))
    with pytest.raises(AppiumError, match="Cannot reach"):
        await adapter.create_session(Platform.ANDROID, {"packageName": "com.fixture"}, appium_url="http://appium")
    status = await adapter.devices("http://appium")
    assert status["appium"]["ready"] is False


@pytest.mark.asyncio
async def test_devices_discovers_adb_via_android_home_and_handles_timeouts(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda _cmd: None)
    monkeypatch.setenv("ANDROID_HOME", str(tmp_path))
    platform_tools = tmp_path / "platform-tools"
    platform_tools.mkdir()
    adb_path = platform_tools / ("adb.exe" if os.name == "nt" else "adb")
    adb_path.write_text("", encoding="utf-8")

    class FakeProcess:
        def __init__(self, stdout=b"", returncode=0, raise_timeout=False):
            self._stdout = stdout
            self.returncode = returncode
            self._raise_timeout = raise_timeout
            self.killed = False
            self.waited = False

        async def communicate(self):
            if self._raise_timeout:
                raise TimeoutError("adb hung")
            return self._stdout, b""

        def kill(self):
            self.killed = True

        async def wait(self):
            self.waited = True

    async def fake_exec_ok(*_args, **_kwargs):
        return FakeProcess(b"List of devices attached\nemulator-5554\tdevice\nemulator-5556\toffline\n", 0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec_ok)
    adapter = AppiumAdapter(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"value": {"ready": True, "message": "Appium ready"}})))
    result = await adapter.devices("http://appium")
    assert result["devices"] == [{"id": "emulator-5554", "platform": "android", "status": "available"}]
    assert result["appium"] == {"ready": True, "detail": "Appium ready"}

    hung_proc = FakeProcess(raise_timeout=True)

    async def fake_exec_timeout(*_args, **_kwargs):
        return hung_proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec_timeout)
    timed_out = await adapter.devices("http://appium")
    assert timed_out["devices"] == []
    assert hung_proc.killed is True
    assert hung_proc.waited is True

    async def fake_exec_oserror(*_args, **_kwargs):
        raise OSError("cannot spawn")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec_oserror)
    errored = await adapter.devices("http://appium")
    assert errored["devices"] == []


@pytest.mark.asyncio
async def test_find_retries_and_reports_missing_element():
    # First return an element payload missing ELEMENT id, then empty, until timeout
    adapter = AppiumAdapter(
        timeout=1,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={"value": {"sessionId": "one"}}
                if request.url.path == "/session"
                else {"value": [{"unexpected": "id"}]},
            )
        ),
    )
    session = await adapter.create_session(Platform.ANDROID, {"packageName": "com.fixture"}, appium_url="http://appium")
    result = await adapter.execute(session.id, Step.create(Action.TAP, locator=locator(), timeout_ms=1))
    assert result["status"] == "failed"
    assert "after 1ms" in result["detail"]


@pytest.mark.parametrize(
    ("strategy", "using"),
    [
        (LocatorStrategy.RESOURCE_ID, "id"),
        (LocatorStrategy.SEMANTIC_ID, "accessibility id"),
        (LocatorStrategy.ROLE_TEXT, "xpath"),
        (LocatorStrategy.XPATH, "xpath"),
    ],
)
def test_webdriver_locator_strategies(strategy, using):
    assert AppiumAdapter._webdriver_locator(strategy.value, "target")[0] == using


def test_role_text_escapes_quotes_with_valid_xpath():
    _, double_only = AppiumAdapter._webdriver_locator("roleText", 'Say "Hi"')
    assert '\\"' not in double_only
    assert "'Say \"Hi\"'" in double_only

    _, mixed = AppiumAdapter._webdriver_locator("roleText", "Bob's \"Menu\"")
    assert '\\"' not in mixed
    assert "concat(" in mixed


def test_coordinates_cannot_be_used_for_element_lookup():
    with pytest.raises(AppiumError, match="Coordinates"):
        AppiumAdapter._webdriver_locator("coordinates", "1,2")

