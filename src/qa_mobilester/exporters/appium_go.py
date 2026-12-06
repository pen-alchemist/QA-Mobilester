from __future__ import annotations

from ..model import Platform, Project, Step
from .appium import candidates
from .common import enabled_steps, environment_name, json_string


def go_command(step: Step, index: int, app_id: str = "application") -> list[str]:
    locators = ", ".join(f"locator{{using: {json_string(strategy)}, value: {json_string(value)}}}" for strategy, value in candidates(step))
    element = f"element{index}"
    match step.action.value:
        case "launch":
            return [f"must(t, client.post(\"/appium/device/activate_app\", map[string]any{{\"appId\": {json_string(step.value or app_id)}}}, nil))"]
        case "tap":
            if step.locator and step.locator.strategy.value == "coordinates":
                x, y = [int(value.strip()) for value in step.locator.value.split(",")]
                return [f"must(t, client.tapCoordinates({x}, {y}))"]
            return [f"{element} := mustElement(t, client.find([]locator{{{locators}}}, 10000))", f"must(t, {element}.click())"]
        case "enterText":
            value = f"requireSecret({json_string(environment_name(step.secret_ref or 'secret'))})" if step.secret_ref else json_string(step.value or "")
            return [f"{element} := mustElement(t, client.find([]locator{{{locators}}}, 10000))", f"must(t, {element}.sendKeys({value}))"]
        case "scroll" | "swipe":
            return [f"must(t, client.swipe({json_string(step.direction or 'up')}, {step.duration_ms or 500}))"]
        case "back":
            return ["must(t, client.post(\"/back\", map[string]any{}, nil))"]
        case "wait":
            return [f"mustElement(t, client.find([]locator{{{locators}}}, {step.timeout_ms or 10000}))"] if step.locator else [f"time.Sleep({step.duration_ms or 1000} * time.Millisecond)"]
        case "assert":
            assertion = step.assertion
            lines = [f"{element} := mustElement(t, client.find([]locator{{{locators}}}, 10000))"]
            if assertion and assertion.type == "text":
                expected_text = str(assertion.expected if assertion.expected is not None else (step.value or ""))
                lines.extend([f"actual{index}, err := {element}.text()", "must(t, err)", f"if actual{index} != {json_string(expected_text)} {{ t.Fatalf(\"unexpected text: %q\", actual{index}) }}"])
            else:
                method = {"enabled": "enabled", "selected": "selected"}.get(assertion.type if assertion else "visible", "displayed")
                condition = f"actual{index}" if assertion and assertion.expected is False else f"!actual{index}"
                lines.extend([f"actual{index}, err := {element}.{method}()", "must(t, err)", f"if {condition} {{ t.Fatal({json_string('Assertion failed: ' + (assertion.type if assertion else 'visible'))}) }}"])
            return lines
    raise ValueError(step.action)


SOURCE = r'''package exportedflow

import (
    "bytes"
    "encoding/json"
    "fmt"
    "io"
    "net/http"
    "os"
    "strings"
    "testing"
    "time"
)

type locator struct { using, value string }
type appiumClient struct { base, session string; http *http.Client }
type elementRef struct { client *appiumClient; id string }

func newClient(t *testing.T) *appiumClient {
    t.Helper()
    base := strings.TrimRight(os.Getenv("APPIUM_URL"), "/")
    if base == "" { base = "http://127.0.0.1:4723" }
    client := &appiumClient{base: base, http: &http.Client{Timeout: 90 * time.Second}}
    capabilities := __CAPABILITIES__
    var created struct { Value struct { SessionID string `json:"sessionId"` } `json:"value"` }
    if err := client.post("/session", map[string]any{"capabilities": map[string]any{"alwaysMatch": capabilities}, "desiredCapabilities": capabilities}, &created); err != nil { t.Fatal(err) }
    if created.Value.SessionID == "" { t.Fatal("Appium returned no session ID") }
    client.session = created.Value.SessionID
    return client
}

func (c *appiumClient) request(method, path string, payload any, output any) error {
    var body io.Reader
    if payload != nil {
        data, err := json.Marshal(payload)
        if err != nil { return err }
        body = bytes.NewReader(data)
    }
    prefix := ""
    if c.session != "" { prefix = "/session/" + c.session }
    request, err := http.NewRequest(method, c.base + prefix + path, body)
    if err != nil { return err }
    request.Header.Set("Content-Type", "application/json")
    response, err := c.http.Do(request)
    if err != nil { return err }
    defer response.Body.Close()
    data, err := io.ReadAll(response.Body)
    if err != nil { return err }
    if response.StatusCode >= 400 { return fmt.Errorf("Appium %s: %s", response.Status, strings.TrimSpace(string(data))) }
    if output != nil { return json.Unmarshal(data, output) }
    return nil
}

func (c *appiumClient) post(path string, payload any, output any) error { return c.request(http.MethodPost, path, payload, output) }
func (c *appiumClient) get(path string, output any) error { return c.request(http.MethodGet, path, nil, output) }
func (c *appiumClient) close() {
    request, _ := http.NewRequest(http.MethodDelete, c.base+"/session/"+c.session, nil)
    response, err := c.http.Do(request)
    if err == nil { response.Body.Close() }
}

func (c *appiumClient) find(locators []locator, timeoutMs int) (elementRef, error) {
    deadline := time.Now().Add(time.Duration(timeoutMs) * time.Millisecond)
    var lastErr error
    for time.Now().Before(deadline) {
        for _, candidate := range locators {
            var result struct { Value []map[string]string `json:"value"` }
            lastErr = c.post("/elements", map[string]any{"using": candidate.using, "value": candidate.value}, &result)
            if lastErr == nil && len(result.Value) > 0 {
                id := result.Value[0]["element-6066-11e4-a52e-4f735466cecf"]
                if id == "" { id = result.Value[0]["ELEMENT"] }
                return elementRef{client: c, id: id}, nil
            }
        }
        time.Sleep(100 * time.Millisecond)
    }
    return elementRef{}, fmt.Errorf("element not found after %dms: %v", timeoutMs, lastErr)
}

func (e elementRef) click() error { return e.client.post("/element/"+e.id+"/click", map[string]any{}, nil) }
func (e elementRef) sendKeys(value string) error { return e.client.post("/element/"+e.id+"/value", map[string]any{"text": value, "value": strings.Split(value, "")}, nil) }
func (e elementRef) text() (string, error) { var result struct{ Value string `json:"value"` }; err := e.client.get("/element/"+e.id+"/text", &result); return result.Value, err }
func (e elementRef) displayed() (bool, error) { return e.boolean("displayed") }
func (e elementRef) enabled() (bool, error) { return e.boolean("enabled") }
func (e elementRef) selected() (bool, error) { return e.boolean("selected") }
func (e elementRef) boolean(property string) (bool, error) {
    var result struct{ Value bool `json:"value"` }
    err := e.client.get("/element/"+e.id+"/"+property, &result)
    return result.Value, err
}

func (c *appiumClient) tapCoordinates(x, y int) error { return c.actions(x, y, x, y, 0) }
func (c *appiumClient) swipe(direction string, duration int) error {
    var size struct { Value struct { Width, Height int } `json:"value"` }
    if err := c.get("/window/rect", &size); err != nil { return err }
    cx, cy, ox, oy := size.Value.Width/2, size.Value.Height/2, size.Value.Width/3, size.Value.Height/3
    sx, sy, ex, ey := cx, cy+oy, cx, cy-oy
    switch direction { case "down": sy, ey = cy-oy, cy+oy; case "left": sx, sy, ex, ey = cx+ox, cy, cx-ox, cy; case "right": sx, sy, ex, ey = cx-ox, cy, cx+ox, cy }
    return c.actions(sx, sy, ex, ey, duration)
}

func (c *appiumClient) actions(sx, sy, ex, ey, duration int) error {
    actions := []map[string]any{{"type": "pointerMove", "duration": 0, "x": sx, "y": sy}, {"type": "pointerDown", "button": 0}}
    if duration > 0 { actions = append(actions, map[string]any{"type": "pause", "duration": duration}) }
    actions = append(actions, map[string]any{"type": "pointerMove", "duration": duration, "x": ex, "y": ey}, map[string]any{"type": "pointerUp", "button": 0})
    return c.post("/actions", map[string]any{"actions": []any{map[string]any{"type": "pointer", "id": "finger", "parameters": map[string]any{"pointerType": "touch"}, "actions": actions}}}, nil)
}

func must(t *testing.T, err error) { t.Helper(); if err != nil { t.Fatal(err) } }
func mustElement(t *testing.T, element elementRef, err error) elementRef { t.Helper(); if err != nil { t.Fatal(err) }; return element }
func requireSecret(name string) string { value := os.Getenv(name); if value == "" { panic("missing environment variable: " + name) }; return value }

func TestRecordedFlow(t *testing.T) {
    client := newClient(t)
    defer client.close()
__BODY__
}
'''


def go_map(values: dict[str, object]) -> str:
    entries = []
    for key, value in values.items():
        if isinstance(value, bool):
            rendered = "true" if value else "false"
        else:
            rendered = json_string(value)
        entries.append(f"{json_string(key)}: {rendered}")
    return "map[string]any{" + ", ".join(entries) + "}"


def export_appium_go(project: Project) -> dict[str, str]:
    body = "\n".join(f"    {line}" for index, step in enumerate(enabled_steps(project)) for line in go_command(step, index, project.application_id))
    capabilities = {
        "platformName": project.platform.value,
        "appium:automationName": "UiAutomator2" if project.platform == Platform.ANDROID else "XCUITest",
        "appium:deviceName": "QA Mobilester", "appium:noReset": True,
        "appium:appPackage": project.application.package_name, "appium:appActivity": project.application.activity,
        "appium:bundleId": project.application.bundle_id,
    }
    capabilities = {key: value for key, value in capabilities.items() if value is not None}
    source = SOURCE.replace("__CAPABILITIES__", go_map(capabilities)).replace("__BODY__", body)
    return {"flow_test.go": source, "go.mod": "module qa-mobilester/exported\n\ngo 1.22\n"}
