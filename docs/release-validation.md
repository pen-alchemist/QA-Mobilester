# Release validation

Version 1.0 is releasable only when both repository automation and physical-toolchain validation pass.

## Automated on every change

- Python 3.11 and 3.13 unit, integration, migration, security, and golden-file tests.
- Ruff static analysis and Python wheel/sdist build.
- Appium TypeScript and Detox TypeScript type checking; JavaScript syntax checks.
- Appium Go, Java, and C# compilation.
- Maestro YAML and generated Python parsing in pytest.
- Espresso Kotlin/Java test APK compilation and the Android fixture build.
- XCUITest Swift parsing and the iOS fixture simulator build on macOS.

## Required device run before release

1. Build and install all three fixture applications.
2. Start Appium and the bridge; pair the mobile app.
3. Record and edit the core form flow independently on Android and iOS.
4. Replay three times from clean application state on each platform.
5. Generate every supported target and run it against the matching fixture.
6. Repeat on at least two supported OS versions, including a physical device and an emulator/simulator.
7. Interrupt and restore an Appium session, disconnect a device, restart the app, import a backup, and load a migrated recording.
8. Confirm secrets do not appear in exports, screenshots metadata, console output, or CI logs.

Local unit tests do not certify these device gates. Record actual device/OS/tool versions and results in release evidence rather than treating generated-code compilation as a successful mobile test run.
