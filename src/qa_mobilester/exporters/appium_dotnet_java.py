from __future__ import annotations

from ..model import Platform, Project, Step
from .appium import candidates
from .common import class_name, enabled_steps, environment_name, json_string


def java_by(strategy: str, value: str) -> str:
    method = {"accessibility id": "AppiumBy.accessibilityId", "id": "By.id", "xpath": "By.xpath"}[strategy]
    return f"{method}({json_string(value)})"


def java_command(step: Step, index: int, app_id: str = "application") -> list[str]:
    locators = ", ".join(java_by(*locator) for locator in candidates(step))
    element = f"element{index}"
    match step.action.value:
        case "launch":
            return [f"driver.executeScript(\"mobile: activateApp\", Map.of(\"appId\", {json_string(step.value or app_id)}));"]
        case "tap":
            if step.locator and step.locator.strategy.value == "coordinates":
                x, y = [int(value.strip()) for value in step.locator.value.split(",")]
                return [f"tapCoordinates({x}, {y});"]
            return [f"WebElement {element} = waitFor(new By[]{{{locators}}});", f"{element}.click();"]
        case "enterText":
            value = f"requireSecret({json_string(environment_name(step.secret_ref or 'secret'))})" if step.secret_ref else json_string(step.value or "")
            return [f"WebElement {element} = waitFor(new By[]{{{locators}}});", f"{element}.sendKeys({value});"]
        case "scroll" | "swipe":
            return [f"swipe({json_string(step.direction or 'up')}, {step.duration_ms or 500});"]
        case "back":
            return ["driver.navigate().back();"]
        case "wait":
            return [f"waitFor(new By[]{{{locators}}}, {step.timeout_ms or 10000});"] if step.locator else [f"Thread.sleep({step.duration_ms or 1000});"]
        case "assert":
            assertion = step.assertion
            lines = [f"WebElement {element} = waitFor(new By[]{{{locators}}});"]
            if assertion and assertion.type == "text":
                expected_text = str(assertion.expected if assertion.expected is not None else (step.value or ""))
                lines.append(f"Assertions.assertEquals({json_string(expected_text)}, {element}.getText());")
            else:
                method = {"enabled": "isEnabled", "selected": "isSelected"}.get(assertion.type if assertion else "visible", "isDisplayed")
                assert_fn = "assertFalse" if assertion and assertion.expected is False else "assertTrue"
                lines.append(f"Assertions.{assert_fn}({element}.{method}());")
            return lines
    raise ValueError(step.action)


def export_appium_java(project: Project) -> dict[str, str]:
    name = class_name(project.name)
    body = "\n".join(f"        {line}" for index, step in enumerate(enabled_steps(project)) for line in java_command(step, index, project.application_id))
    source = f'''import io.appium.java_client.AppiumBy;
import io.appium.java_client.AppiumDriver;
import io.appium.java_client.android.AndroidDriver;
import io.appium.java_client.ios.IOSDriver;
import io.appium.java_client.remote.AppiumOptions;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.openqa.selenium.By;
import org.openqa.selenium.Dimension;
import org.openqa.selenium.Point;
import org.openqa.selenium.WebElement;
import org.openqa.selenium.interactions.PointerInput;
import org.openqa.selenium.interactions.Sequence;
import org.openqa.selenium.support.ui.WebDriverWait;

import java.net.URL;
import java.time.Duration;
import java.util.List;
import java.util.Map;

public class {name} {{
    private AppiumDriver driver;

    @BeforeEach
    public void setUp() throws Exception {{
        AppiumOptions options = new AppiumOptions()
            .setPlatformName({json_string(project.platform.value)})
            .setAutomationName({json_string('UiAutomator2' if project.platform == Platform.ANDROID else 'XCUITest')})
            .setDeviceName("QA Mobilester")
            .amend("appium:noReset", true);
        {f'options.setAppPackage({json_string(project.application.package_name)});' if project.platform == Platform.ANDROID else f'options.setBundleId({json_string(project.application.bundle_id)});'}
        {f'options.setAppActivity({json_string(project.application.activity)});' if project.application.activity else ''}
        driver = {'new AndroidDriver(new URL(System.getenv().getOrDefault("APPIUM_URL", "http://127.0.0.1:4723")), options)' if project.platform == Platform.ANDROID else 'new IOSDriver(new URL(System.getenv().getOrDefault("APPIUM_URL", "http://127.0.0.1:4723")), options)'};
    }}

    @AfterEach
    public void tearDown() {{ if (driver != null) driver.quit(); }}

    private WebElement waitFor(By[] locators) {{ return waitFor(locators, 10000); }}

    private WebElement waitFor(By[] locators, int timeoutMs) {{
        return new WebDriverWait(driver, Duration.ofMillis(timeoutMs)).until(current -> {{
            for (By locator : locators) {{
                List<WebElement> elements = current.findElements(locator);
                if (!elements.isEmpty()) return elements.get(0);
            }}
            return null;
        }});
    }}

    private String requireSecret(String name) {{
        String value = System.getenv(name);
        if (value == null) throw new AssertionError("Missing environment variable: " + name);
        return value;
    }}

    private void tapCoordinates(int x, int y) {{
        PointerInput finger = new PointerInput(PointerInput.Kind.TOUCH, "finger");
        Sequence sequence = new Sequence(finger, 1);
        sequence.addAction(finger.createPointerMove(Duration.ZERO, PointerInput.Origin.viewport(), x, y));
        sequence.addAction(finger.createPointerDown(PointerInput.MouseButton.LEFT.asArg()));
        sequence.addAction(finger.createPointerUp(PointerInput.MouseButton.LEFT.asArg()));
        driver.perform(List.of(sequence));
    }}

    private void swipe(String direction, int durationMs) {{
        Dimension size = driver.manage().window().getSize();
        int cx = size.width / 2, cy = size.height / 2, ox = size.width / 3, oy = size.height / 3;
        Point start = switch (direction) {{ case "down" -> new Point(cx, cy - oy); case "left" -> new Point(cx + ox, cy); case "right" -> new Point(cx - ox, cy); default -> new Point(cx, cy + oy); }};
        Point end = switch (direction) {{ case "down" -> new Point(cx, cy + oy); case "left" -> new Point(cx - ox, cy); case "right" -> new Point(cx + ox, cy); default -> new Point(cx, cy - oy); }};
        PointerInput finger = new PointerInput(PointerInput.Kind.TOUCH, "finger");
        Sequence sequence = new Sequence(finger, 1);
        sequence.addAction(finger.createPointerMove(Duration.ZERO, PointerInput.Origin.viewport(), start.x, start.y));
        sequence.addAction(finger.createPointerDown(PointerInput.MouseButton.LEFT.asArg()));
        sequence.addAction(finger.createPointerMove(Duration.ofMillis(durationMs), PointerInput.Origin.viewport(), end.x, end.y));
        sequence.addAction(finger.createPointerUp(PointerInput.MouseButton.LEFT.asArg()));
        driver.perform(List.of(sequence));
    }}

    @Test
    public void recordedFlow() throws Exception {{
{body}
    }}
}}
'''
    pom = '''<project xmlns="http://maven.apache.org/POM/4.0.0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion><groupId>com.qamobilester</groupId><artifactId>exported-flow</artifactId><version>1.0.0</version>
  <properties><maven.compiler.release>17</maven.compiler.release><project.build.sourceEncoding>UTF-8</project.build.sourceEncoding></properties>
  <dependencies>
    <dependency><groupId>io.appium</groupId><artifactId>java-client</artifactId><version>9.4.0</version></dependency>
    <dependency><groupId>org.junit.jupiter</groupId><artifactId>junit-jupiter</artifactId><version>5.11.4</version><scope>test</scope></dependency>
  </dependencies>
  <build><plugins><plugin><groupId>org.apache.maven.plugins</groupId><artifactId>maven-surefire-plugin</artifactId><version>3.5.2</version></plugin></plugins></build>
</project>
'''
    return {f"src/test/java/{name}.java": source, "pom.xml": pom}


def csharp_by(strategy: str, value: str) -> str:
    method = {"accessibility id": "MobileBy.AccessibilityId", "id": "MobileBy.Id", "xpath": "MobileBy.XPath"}[strategy]
    return f"{method}({json_string(value)})"


def csharp_command(step: Step, index: int, app_id: str = "application") -> list[str]:
    locators = ", ".join(csharp_by(*locator) for locator in candidates(step))
    element = f"element{index}"
    match step.action.value:
        case "launch":
            return [f"Driver.ExecuteScript(\"mobile: activateApp\", new Dictionary<string, object> {{ [\"appId\"] = {json_string(step.value or app_id)} }});"]
        case "tap":
            if step.locator and step.locator.strategy.value == "coordinates":
                x, y = [int(value.strip()) for value in step.locator.value.split(",")]
                return [f"TapCoordinates({x}, {y});"]
            return [f"var {element} = WaitFor(new By[] {{ {locators} }});", f"{element}.Click();"]
        case "enterText":
            value = f"RequireSecret({json_string(environment_name(step.secret_ref or 'secret'))})" if step.secret_ref else json_string(step.value or "")
            return [f"var {element} = WaitFor(new By[] {{ {locators} }});", f"{element}.SendKeys({value});"]
        case "scroll" | "swipe":
            return [f"Swipe({json_string(step.direction or 'up')}, {step.duration_ms or 500});"]
        case "back":
            return ["Driver.Navigate().Back();"]
        case "wait":
            return [f"WaitFor(new By[] {{ {locators} }}, {step.timeout_ms or 10000});"] if step.locator else [f"Thread.Sleep({step.duration_ms or 1000});"]
        case "assert":
            assertion = step.assertion
            lines = [f"var {element} = WaitFor(new By[] {{ {locators} }});"]
            if assertion and assertion.type == "text":
                expected_text = str(assertion.expected if assertion.expected is not None else (step.value or ""))
                lines.append(f"Assert.That({element}.Text, Is.EqualTo({json_string(expected_text)}));")
            else:
                method = {"enabled": "Enabled", "selected": "Selected"}.get(assertion.type if assertion else "visible", "Displayed")
                constraint = "Is.False" if assertion and assertion.expected is False else "Is.True"
                lines.append(f"Assert.That({element}.{method}, {constraint});")
            return lines
    raise ValueError(step.action)


def export_appium_csharp(project: Project) -> dict[str, str]:
    name = class_name(project.name)
    body = "\n".join(f"        {line}" for index, step in enumerate(enabled_steps(project)) for line in csharp_command(step, index, project.application_id))
    source = f'''using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using NUnit.Framework;
using OpenQA.Selenium;
using OpenQA.Selenium.Appium;
using OpenQA.Selenium.Appium.Android;
using OpenQA.Selenium.Appium.iOS;
using OpenQA.Selenium.Interactions;
using OpenQA.Selenium.Support.UI;

public sealed class {name}
{{
    private AppiumDriver Driver = null!;

    [SetUp]
    public void SetUp()
    {{
        var options = new AppiumOptions {{ PlatformName = {json_string(project.platform.value)}, AutomationName = {json_string('UiAutomator2' if project.platform == Platform.ANDROID else 'XCUITest')}, DeviceName = "QA Mobilester" }};
        options.AddAdditionalAppiumOption("noReset", true);
        {f'options.AppPackage = {json_string(project.application.package_name)};' if project.platform == Platform.ANDROID else f'options.BundleId = {json_string(project.application.bundle_id)};'}
        {f'options.AppActivity = {json_string(project.application.activity)};' if project.application.activity else ''}
        var server = new Uri(Environment.GetEnvironmentVariable("APPIUM_URL") ?? "http://127.0.0.1:4723");
        Driver = {'new AndroidDriver(server, options)' if project.platform == Platform.ANDROID else 'new IOSDriver(server, options)'};
    }}

    [TearDown]
    public void TearDown() => Driver?.Quit();

    private IWebElement WaitFor(By[] locators, int timeoutMs = 10000)
    {{
        return new WebDriverWait(Driver, TimeSpan.FromMilliseconds(timeoutMs)).Until(driver =>
        {{
            foreach (var locator in locators)
            {{
                var elements = driver.FindElements(locator);
                if (elements.Count > 0) return elements[0];
            }}
            return null;
        }});
    }}

    private static string RequireSecret(string name) => Environment.GetEnvironmentVariable(name) ?? throw new Exception("Missing environment variable: " + name);

    private void TapCoordinates(int x, int y)
    {{
        var finger = new PointerInputDevice(PointerInputKind.Touch, "finger");
        var sequence = new ActionSequence(finger);
        sequence.AddAction(finger.CreatePointerMove(CoordinateOrigin.Viewport, x, y, TimeSpan.Zero));
        sequence.AddAction(finger.CreatePointerDown(MouseButton.Left));
        sequence.AddAction(finger.CreatePointerUp(MouseButton.Left));
        Driver.PerformActions(new[] {{ sequence }});
    }}

    private void Swipe(string direction, int durationMs)
    {{
        var size = Driver.Manage().Window.Size;
        int cx = size.Width / 2, cy = size.Height / 2, ox = size.Width / 3, oy = size.Height / 3;
        var start = direction switch {{ "down" => new System.Drawing.Point(cx, cy - oy), "left" => new System.Drawing.Point(cx + ox, cy), "right" => new System.Drawing.Point(cx - ox, cy), _ => new System.Drawing.Point(cx, cy + oy) }};
        var end = direction switch {{ "down" => new System.Drawing.Point(cx, cy + oy), "left" => new System.Drawing.Point(cx - ox, cy), "right" => new System.Drawing.Point(cx + ox, cy), _ => new System.Drawing.Point(cx, cy - oy) }};
        var finger = new PointerInputDevice(PointerInputKind.Touch, "finger");
        var sequence = new ActionSequence(finger);
        sequence.AddAction(finger.CreatePointerMove(CoordinateOrigin.Viewport, start.X, start.Y, TimeSpan.Zero));
        sequence.AddAction(finger.CreatePointerDown(MouseButton.Left));
        sequence.AddAction(finger.CreatePointerMove(CoordinateOrigin.Viewport, end.X, end.Y, TimeSpan.FromMilliseconds(durationMs)));
        sequence.AddAction(finger.CreatePointerUp(MouseButton.Left));
        Driver.PerformActions(new[] {{ sequence }});
    }}

    [Test]
    public void RecordedFlow()
    {{
{body}
    }}
}}
'''
    csproj = f'''<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup><TargetFramework>net8.0</TargetFramework><Nullable>enable</Nullable><IsPackable>false</IsPackable><RootNamespace>{name}</RootNamespace></PropertyGroup>
  <ItemGroup>
    <PackageReference Include="Appium.WebDriver" Version="5.0.0" />
    <PackageReference Include="Microsoft.NET.Test.Sdk" Version="17.12.0" />
    <PackageReference Include="NUnit" Version="4.3.2" />
    <PackageReference Include="NUnit3TestAdapter" Version="4.6.0" />
  </ItemGroup>
</Project>
'''
    return {f"{name}.cs": source, "ExportedFlow.csproj": csproj}
