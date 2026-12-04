import httpx
import pytest

from qa_mobilester.bridge.appium import AppiumAdapter, AppiumError
from qa_mobilester.model import Action, Assertion, Locator, LocatorStrategy, Platform, Step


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
@pytest.mark.parametrize(
    ("application", "platform", "message"),
    [({}, Platform.ANDROID, "packageName"), ({}, Platform.IOS, "bundleId")],
)
async def test_application_identifiers_are_required(application, platform, message):
    adapter = AppiumAdapter()
    with pytest.raises(AppiumError, match=message):
        await adapter.create_session(platform, application, appium_url="http://appium")


@pytest.mark.asyncio
async def test_protocol_and_transport_errors_are_normalized():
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
async def test_find_retries_and_reports_missing_element():
    adapter = AppiumAdapter(timeout=1, transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"value": {"sessionId": "one"}} if request.url.path == "/session" else {"value": []})))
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


def test_coordinates_cannot_be_used_for_element_lookup():
    with pytest.raises(AppiumError, match="Coordinates"):
        AppiumAdapter._webdriver_locator("coordinates", "1,2")
