<div align="center">

# QA Mobilester

**Record once. Replay confidently. Test everywhere.**

A local-first mobile testing workspace that turns Appium interactions into maintainable, framework-native test projects.

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Appium 2](https://img.shields.io/badge/Appium-2-662D91?style=flat-square)](https://appium.io/)
[![Coverage](https://img.shields.io/badge/coverage-80%25%20required-brightgreen?style=flat-square)](#testing-pyramid)

</div>

## Why QA Mobilester?

QA Mobilester connects recording, editing, replay, and code generation in one workflow. Keep your recordings framework-independent, protect sensitive data locally, and export tests in the language your team already uses.

- **Record through Appium** — capture taps, text entry, gestures, navigation, waits, and assertions.
- **Replay with useful diagnostics** — locator fallbacks, step-level errors, screenshots, and invalid-session recovery.
- **Edit without starting over** — reorder, duplicate, disable, or delete steps and mask sensitive screenshot regions.
- **Keep data local** — AES-GCM encrypted projects, runtime-only secrets, and an authenticated host bridge.
- **Export real projects** — source code, dependency manifests, setup instructions, compatibility warnings, and sanitized recordings.

## Supported exports

| Framework | Languages / formats |
| --- | --- |
| Appium | Python, TypeScript, JavaScript, Java, C#, Go |
| Detox | TypeScript, JavaScript |
| Espresso | Kotlin, Java |
| XCUITest | Swift |
| Maestro | YAML |

## How it works

```mermaid
flowchart LR
    A[Kivy workspace] -->|authenticated API| B[Host bridge]
    B -->|WebDriver protocol| C[Appium 2]
    C --> D[Android / iOS app]
    A --> E[Encrypted project store]
    A --> F[Multi-framework exporter]
    F --> G[Runnable test projects]
```

Recording means executing and capturing actions through Appium from QA Mobilester; it does not intercept events from other applications independently.

## Quick start

### Requirements

- Python 3.11+
- Kivy only for the graphical workspace
- Appium 2 and Android SDK/adb for Android automation
- macOS, Xcode, and a signed WebDriverAgent for iOS automation

Install the core project and development tools:

```bash
python -m pip install -e '.[dev]'
```

Install the graphical application:

```bash
python -m pip install -e '.[mobile]'
qa-mobilester
```

### Start the host bridge

```bash
qa-mobilester-bridge --show-token
```

The bridge binds to `127.0.0.1:8765` by default. Start Appium separately at `http://127.0.0.1:4723`, then pair the application with the displayed token.

For a physical phone on a trusted network, explicitly expose the bridge:

```bash
qa-mobilester-bridge --host 0.0.0.0 --show-token
```

You can also provide a random token of at least 32 characters through `QA_MOBILESTER_TOKEN`.

### Export from the command line

```bash
qa-mobilester-export fixtures/recordings/android.json appium-python --output artifacts/python-flow
qa-mobilester-export fixtures/recordings/android.json maestro-yaml --output artifacts/maestro-flow
```

Each ZIP/directory export contains runnable source, dependency files, commands, compatibility notes, and a `recording.json` without screenshots or secret values.

## Testing pyramid

The suite separates fast deterministic checks from hardware-dependent validation:

| Layer | Location / Marker | What it verifies |
| --- | --- | --- |
| Unit & contract | `tests/test_schema_editor.py`, `test_storage.py`, `test_privacy.py`, `test_exporters.py`, `test_client_cli.py`, `test_regression.py` (`-m unit`) | Models, descriptions, schema migration & validation, editing, encryption, bridge security tokens, exporters, CLI |
| Integration & UI | `tests/test_appium_actions.py`, `test_bridge.py`, `test_mobile_ui.py`, `tests/mobile/test_android_page_contract.py` (`-m integration`) | Appium WebDriver adapter, FastAPI bridge, `BridgeClient` → ASGI → Appium integration, Kivy workspace screens, Android page-object contracts |
| Security (SAST & DAST) | `tests/security/` (`-m security`, `static_security`, `dynamic_security`) | Tool-free AST SAST, Ruff `S` security rules, optional external tools (`bandit`, `pip-audit`, `semgrep`), manifest audits, bridge auth/input DAST, AES-GCM AAD/tampering, path traversal, code-injection neutralization, secret redaction |
| Mobile / Appium | `tests/mobile/test_android_appium.py` (`-m mobile`) | Real Android login, validation alerts, form submission, delayed content, and scrolling |
| End to end | `tests/e2e/` (`-m e2e`) | Local stateful E2E bridge → Appium → storage → export flows, plus real-device Android workflows (`QA_MOBILESTER_DEVICE=1`) |

The reusable framework in `tests/framework/` provides Android page objects and a bridge workflow client. Shared fixtures in `tests/conftest.py` manage credentials, device configuration, authentication, drivers, and representative projects. Tests are plain Python functions, so adding a scenario only requires a function and the fixtures it needs.

Run the default suite with branch coverage and an enforced **80% minimum**:

```bash
python -m pytest --cov=qa_mobilester --cov-report=term-missing
python -m ruff check .
```

Run static and dynamic security autotests locally (works with or without optional external security scanners installed):

```bash
python -m pytest -m security -v
```

Real-device tests (`QA_MOBILESTER_DEVICE=1`) are opt-in and skipped during normal local/CI runs.

### Allure reports

Generate Allure results while running any suite:

```bash
python -m pytest --cov=qa_mobilester --alluredir=allure-results
allure serve allure-results
```

The second command requires the [Allure command-line tool](https://allurereport.org/docs/install/) and Java. Reports group tests by layer and include step results for E2E actions, page-object steps for mobile scenarios, and Android screenshots on failures. CI uploads raw `allure-results` as an artifact for each Python version.

### Run Android Appium and E2E tests

1. Build and install the fixture:

   ```bash
   cd fixtures/android
   gradle assembleDebug
   adb install -r app/build/outputs/apk/debug/app-debug.apk
   cd ../..
   ```

2. Install and start Appium with the Android driver:

   ```bash
   npm install -g appium
   appium driver install uiautomator2
   appium
   ```

3. Start an emulator or connect a device, then run both hardware layers:

   ```bash
   export QA_MOBILESTER_DEVICE=1
   export APPIUM_URL=http://127.0.0.1:4723
   export QA_ANDROID_UDID=emulator-5554  # optional
   python -m pytest tests/mobile tests/e2e -v
   ```

   PowerShell equivalent:

   ```powershell
   $env:QA_MOBILESTER_DEVICE = "1"
   $env:APPIUM_URL = "http://127.0.0.1:4723"
   $env:QA_ANDROID_UDID = "emulator-5554"  # optional
   python -m pytest tests/mobile tests/e2e -v
   ```

Real-device tests require the fixture application, a running Appium server, and an available Android target. iOS compilation/execution and Detox execution remain platform-specific release gates; they are not simulated by unit tests.

## Privacy and security

- Projects, screenshots, and bridge tokens are encrypted at rest with AES-GCM.
- Secret steps store only references; values are supplied at runtime.
- Every device API requires bearer authentication; `/health` is the only public endpoint.
- Exports exclude screenshots by default and never embed secret values.
- Sensitive screenshot regions can be permanently masked during capture.

## Project layout

```text
src/qa_mobilester/
├── bridge/       Authenticated FastAPI bridge and Appium adapter
├── exporters/    Framework-native project generators
├── mobile/       Kivy application and screens
├── model.py      Framework-independent recording model
├── schema.py     Validation, serialization, and migration
└── storage.py    Encrypted local persistence
fixtures/         Android, iOS, React Native, and sample recordings
tests/            Function-based tests, fixtures, page objects, and E2E helpers
```

## Mobile packaging

Android packaging uses Buildozer on Linux or WSL:

```bash
buildozer android debug
```

For iOS, use macOS with the Kivy iOS toolchain and Xcode signing. See [mobile packaging](docs/mobile.md), [bridge connections](docs/connections.md), and [release validation](docs/release-validation.md).
