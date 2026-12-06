from __future__ import annotations

from ..model import Project, Step
from .common import enabled_steps, environment_name, json_string


def locator(step: Step, kotlin: bool) -> str:
    if not step.locator:
        return "isRoot()"
    value = json_string(step.locator.value)
    match step.locator.strategy.value:
        case "accessibilityId" | "semanticId":
            return f"withContentDescription({value})"
        case "resourceId":
            return f"withResourceName({value})"
        case "roleText":
            return f"withText({value})"
        case "xpath":
            return 'withText("UNSUPPORTED_XPATH")'
        case "coordinates":
            return "isRoot()"
    raise ValueError(step.locator.strategy)


def command(step: Step, kotlin: bool) -> list[str]:
    end = "" if kotlin else ";"
    target = f"onView({locator(step, kotlin)})"
    match step.action.value:
        case "launch":
            return [f"launchApp(){end}"]
        case "tap":
            if step.locator and step.locator.strategy.value == "coordinates":
                x, y = [int(part.strip()) for part in step.locator.value.split(",")]
                return [f"UiDevice.getInstance(InstrumentationRegistry.getInstrumentation()).click({x}, {y}){end}"]
            if step.locator and step.locator.strategy.value == "xpath":
                return [f"throw {'AssertionError' if kotlin else 'new AssertionError'}(\"XPath requires an Appium export\"){end}"]
            return [f"{target}.perform(click()){end}"]
        case "enterText":
            value = f"InstrumentationRegistry.getArguments().getString({json_string(environment_name(step.secret_ref))}) ?: error(\"Missing secret argument\")" if step.secret_ref and kotlin else f"requireSecret({json_string(environment_name(step.secret_ref))})" if step.secret_ref else json_string(step.value or "")
            return [f"{target}.perform(replaceText({value})){end}"]
        case "scroll" | "swipe":
            gesture = {"down": "swipeDown", "left": "swipeLeft", "right": "swipeRight"}.get(step.direction or "up", "swipeUp")
            return [f"{target}.perform({gesture}()){end}"]
        case "back":
            return [f"Espresso.pressBack(){end}"]
        case "wait":
            return [f"waitFor({'{' if kotlin else '() ->'} {target}.check(matches(isDisplayed())){'}' if kotlin else ''}){end}"] if step.locator else [f"SystemClock.sleep({step.duration_ms or 1000}){end}"]
        case "assert":
            assertion = step.assertion
            expected = json_string(str(assertion.expected if assertion.expected is not None else (step.value or ""))) if assertion else '""'
            matcher = f"withText({expected})" if assertion and assertion.type == "text" else "isEnabled()" if assertion and assertion.type == "enabled" else "isSelected()" if assertion and assertion.type == "selected" else "isDisplayed()"
            if assertion and assertion.type != "text" and assertion.expected is False:
                matcher = f"org.hamcrest.CoreMatchers.not({matcher})"
            return [f"{target}.check(matches({matcher})){end}"]
    raise ValueError(step.action)


KOTLIN = r'''package com.qamobilester.exported

import android.content.Intent
import android.os.SystemClock
import androidx.test.core.app.ApplicationProvider
import androidx.test.espresso.Espresso
import androidx.test.espresso.Espresso.onView
import androidx.test.espresso.action.ViewActions.*
import androidx.test.espresso.assertion.ViewAssertions.matches
import androidx.test.espresso.matcher.ViewMatchers.*
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.UiDevice
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class RecordedFlowTest {
    @Before fun setUp() { launchApp() }

    @Test fun recordedFlow() {
__BODY__
    }

    private fun launchApp() {
        val context = ApplicationProvider.getApplicationContext<android.content.Context>()
        val intent = context.packageManager.getLaunchIntentForPackage("__APP_ID__") ?: error("Target application is not installed")
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        context.startActivity(intent)
    }

    private fun waitFor(action: () -> Unit) {
        val deadline = SystemClock.uptimeMillis() + 10000
        var failure: Throwable? = null
        while (SystemClock.uptimeMillis() < deadline) {
            try { action(); return } catch (error: Throwable) { failure = error; SystemClock.sleep(100) }
        }
        throw failure ?: AssertionError("Condition timed out")
    }
}
'''

JAVA = r'''package com.qamobilester.exported;

import android.content.Intent;
import android.os.SystemClock;
import androidx.test.core.app.ApplicationProvider;
import androidx.test.espresso.Espresso;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import androidx.test.uiautomator.UiDevice;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import static androidx.test.espresso.Espresso.*;
import static androidx.test.espresso.action.ViewActions.*;
import static androidx.test.espresso.assertion.ViewAssertions.matches;
import static androidx.test.espresso.matcher.ViewMatchers.*;

@RunWith(AndroidJUnit4.class)
public class RecordedFlowTest {
    interface CheckedAction { void run(); }
    @Before public void setUp() { launchApp(); }

    @Test public void recordedFlow() {
__BODY__
    }

    private void launchApp() {
        android.content.Context context = ApplicationProvider.getApplicationContext();
        Intent intent = context.getPackageManager().getLaunchIntentForPackage("__APP_ID__");
        if (intent == null) throw new AssertionError("Target application is not installed");
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        context.startActivity(intent);
    }

    private String requireSecret(String name) {
        String value = InstrumentationRegistry.getArguments().getString(name);
        if (value == null) throw new AssertionError("Missing secret argument: " + name);
        return value;
    }

    private void waitFor(CheckedAction action) {
        long deadline = SystemClock.uptimeMillis() + 10000;
        Throwable failure = null;
        while (SystemClock.uptimeMillis() < deadline) {
            try { action.run(); return; } catch (Throwable error) { failure = error; SystemClock.sleep(100); }
        }
        throw new AssertionError("Condition timed out", failure);
    }
}
'''


def export_espresso(project: Project, kotlin: bool) -> dict[str, str]:
    extension = "kt" if kotlin else "java"
    body = "\n".join(f"        {line}" for step in enabled_steps(project) for line in command(step, kotlin))
    source = (KOTLIN if kotlin else JAVA).replace("__BODY__", body).replace("__APP_ID__", project.application_id)
    return {
        f"app/src/androidTest/java/com/qamobilester/exported/RecordedFlowTest.{extension}": source,
        "settings.gradle": "pluginManagement { repositories { google(); mavenCentral(); gradlePluginPortal() } }\ndependencyResolutionManagement { repositories { google(); mavenCentral() } }\nrootProject.name = 'QAMobilesterExport'\ninclude ':app'\n",
        "gradle.properties": "android.useAndroidX=true\nandroid.nonTransitiveRClass=true\norg.gradle.jvmargs=-Xmx2g -Dfile.encoding=UTF-8\n",
        "app/src/main/AndroidManifest.xml": "<manifest xmlns:android=\"http://schemas.android.com/apk/res/android\" />\n",
        "build.gradle": "plugins {\n    id 'com.android.application' version '8.7.3' apply false\n" + ("    id 'org.jetbrains.kotlin.android' version '2.0.21' apply false\n" if kotlin else "") + "}\n",
        "app/build.gradle": "plugins { id 'com.android.application'" + ("\n    id 'org.jetbrains.kotlin.android'" if kotlin else "") + " }\nandroid {\n    namespace 'com.qamobilester.exported'\n    compileSdk 35\n    defaultConfig { applicationId 'com.qamobilester.exported'; minSdk 26; targetSdk 35; testInstrumentationRunner 'androidx.test.runner.AndroidJUnitRunner' }\n}\ndependencies {\n    androidTestImplementation 'androidx.test.ext:junit:1.2.1'\n    androidTestImplementation 'androidx.test.espresso:espresso-core:3.6.1'\n    androidTestImplementation 'androidx.test.uiautomator:uiautomator:2.3.0'\n}\n",
    }
