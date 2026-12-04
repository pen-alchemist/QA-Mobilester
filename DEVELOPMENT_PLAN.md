# QA Mobilester — Development Plan

## Document purpose

This document defines the product scope, architecture, delivery phases, quality gates, and major risks for QA Mobilester. It is a living document and should be updated when feasibility research or implementation decisions change the plan.

## 1. Product vision

**QA Mobilester** is a mobile-first, record-and-playback testing tool. A user records interactions with an Android or iOS application, edits the resulting flow, adds assertions, replays it, and exports the test to a preferred automation framework.

The core product promise is:

> **Record once, maintain one test flow, and export to multiple mobile testing frameworks and languages.**

The user experience should combine:

- Maestro Studio's simplicity and readable output.
- Appium Inspector's cross-platform reach.
- Espresso Test Recorder's native code generation.
- Katalon Studio's visual test management, without introducing unnecessary enterprise complexity.

## 2. Goals and non-goals

### Goals

- Provide a mobile application for Android and iOS.
- Support visual recording, editing, replay, and export.
- Use stable semantic element locators whenever possible.
- Generate runnable, maintainable tests rather than disconnected code snippets.
- Keep recordings independent from any single target framework.
- Explain unsupported operations clearly instead of silently losing test logic.
- Protect credentials, screenshots, and other sensitive test data.

### Non-goals for version 1.0

- AI-based test generation or autonomous self-healing.
- Visual-regression testing.
- Cloud device-farm integrations.
- Hosted collaboration or reporting dashboards.
- Automatic conversion of arbitrary existing test projects.
- Supporting every feature of every target framework.

## 3. Feasibility constraints and product boundary

These constraints must shape the architecture from the beginning:

1. **iOS does not allow one standalone application to freely record or control arbitrary other applications.** Recording and replay generally require XCUITest or Appium, a development-signed target, and often a macOS host.
2. Maestro, Detox, Espresso, and XCUITest runners normally execute through command-line or build tools. QA Mobilester therefore needs a **mobile application plus a lightweight desktop/CI bridge** rather than promising that every runner works entirely on-device.
3. **Detox is primarily intended for React Native applications** and requires the target application to be configured for Detox.
4. **XCUITest generates Swift or Objective-C code.** Swift must be added to the export-language requirements for XCUITest.
5. Go support requires an early Appium client-library evaluation. If no suitably maintained client meets project requirements, the limitation must be documented rather than hidden behind unmaintainable generated code.

### Recommended product boundary

- Mobile applications provide recording, visual editing, project management, replay control, and export.
- A lightweight host bridge provides Appium/XCUITest connectivity and optional local execution.
- Espresso, Detox, and XCUITest exports can also run directly in Android Studio, Xcode, or CI without the bridge.
- Frameworks that require desktop build tools are not presented as fully standalone on-device runners.

## 4. Supported output matrix

| Target framework | Export formats | Platform and applicability |
| --- | --- | --- |
| Maestro | YAML | Android and iOS |
| Appium | Python, Java, TypeScript, JavaScript, C#, Go | Android and iOS |
| Detox | TypeScript, JavaScript | Android and iOS with a compatible React Native/Detox setup |
| Espresso | Kotlin, Java | Android |
| XCUITest | Swift | iOS |

Each advertised combination must have generated output that is compiled or parsed, executed against a fixture application, and covered by automated tests.

## 5. Release scope

### 5.1 Minimum viable product

Deliver one complete, reliable workflow before implementing every exporter:

1. Connect an Android or iOS test device through the host bridge.
2. Select a target application and start recording.
3. Record taps, text entry, scrolling, swipes, back navigation, and explicit waits.
4. Add visibility, text, and element-state assertions.
5. Display steps with screenshots and human-readable descriptions.
6. Edit, reorder, disable, duplicate, and delete steps.
7. Replay the flow and identify the failing step.
8. Export Maestro YAML, Appium Python, and Appium TypeScript.
9. Execute the generated output against sample Android and iOS applications.

Android should be implemented first, but the MVP is complete only when the same core workflow is demonstrated on iOS.

### 5.2 Version 1.0

Version 1.0 adds the complete requested compatibility matrix, including:

- Appium: Python, Java, TypeScript, JavaScript, C#, and Go.
- Maestro: YAML.
- Detox: TypeScript and JavaScript.
- Espresso: Kotlin and Java.
- XCUITest: Swift.

Generated tests should be supplied as runnable projects or clearly documented source files with dependency and execution instructions.

## 6. Primary user workflow

1. Create a project and choose the target platform and application.
2. Pair with a device or emulator through the host bridge.
3. Start a recording session.
4. Interact with the target application while QA Mobilester captures actions and element metadata.
5. Add assertions and adjust fragile locators.
6. Review the test as a sequence of readable steps and screenshots.
7. Replay the recording and inspect any failing step.
8. Choose a target framework and language.
9. Review compatibility warnings and export.
10. Run the generated project locally or in CI.

## 7. Technical architecture

### 7.1 Recommended technology baseline

A practical starting stack is:

- **Python/Kivy** for the shared mobile interface and application logic, packaged with Buildozer and kivy-ios.
- **Python/FastAPI** for the authenticated host bridge and **httpx** for Appium connectivity.
- Native Kotlin, Swift, and React Native fixture applications for target-platform validation.
- Local AES-GCM encrypted storage for projects, recordings, bridge credentials, and settings.

The implementation uses Python throughout, as required by the product owner. Generated framework source remains in its advertised target language. Appium-driven semantic actions provide the recording vertical slice without claiming prohibited standalone cross-application capture on iOS.

### 7.2 Core components

#### Recorder service

- Captures user actions, screenshots, view hierarchies, and available accessibility metadata.
- Normalizes platform-specific events into common test steps.
- Avoids coordinate-only recording when a semantic element can be identified.

#### Versioned intermediate representation

- All recordings use one internal test model.
- A step contains its action, target locator, arguments, assertions, platform metadata, and optional screenshot reference.
- The schema has explicit versioning and migrations.
- Exporters consume this model and do not contain recording logic.

#### Locator engine

- Preferred locator order: accessibility identifier, Android resource ID, platform-specific semantic identifier, role/text combination, then structural or coordinate fallback.
- Stores alternative locators and a confidence score.
- Shows weak or fragile locators before replay or export.

#### Replay adapters

- Implements the Appium adapter first.
- Adds framework-specific execution adapters where practical.
- Reports action execution, assertion results, screenshots, and errors through a common result model.

#### Exporter plug-ins

- Separates Maestro, Appium, Detox, Espresso, and XCUITest exporters.
- Uses shared Appium language templates to avoid duplicating flow conversion across six languages.
- Versions generated-code templates alongside the intermediate representation.
- Produces explicit warnings for unsupported operations; unsupported steps are never silently omitted.

#### Host bridge

- Discovers devices and sessions.
- Connects the mobile application to Appium and XCUITest tooling.
- Can invoke supported command-line runners.
- Uses authenticated local connections and does not expose an unauthenticated network service.

## 8. Development phases

The estimate below assumes a team of approximately four to five engineers. A reasonable planning target is **six to eight months for a polished version 1.0**. Feasibility findings may change this estimate.

### Phase 0 — Feasibility and specification, weeks 1–3

- Prove Android event capture and semantic locator extraction.
- Prove iOS recording through Appium/XCUITest with the host bridge.
- Verify communication, signing, developer-mode, and device-discovery requirements.
- Evaluate Appium clients for all six languages, especially Go.
- Review Android accessibility-service and application-distribution policy implications.
- Create native Android, native iOS, and Detox-enabled React Native fixture applications.
- Define the intermediate representation and locator rules.
- Define twenty representative flows covering forms, lists, dialogs, gestures, delays, and error states.

**Exit criterion:** one tap-and-text flow is recorded and exported on both platforms, with all major platform restrictions documented.

### Phase 1 — Foundation, weeks 4–7

- Implement project and test-suite storage.
- Implement the versioned step model and migrations.
- Build the recorder plug-in interface and Appium session adapter.
- Build the visual step editor and screenshot viewer.
- Add variables and secret references to the model.
- Create exporter interfaces, template versioning, and golden-file testing.
- Set up continuous integration for Android, iOS, and generated-code validation.

**Exit criterion:** a manually constructed test can be saved, reopened, replayed through Appium, and exported without losing information.

### Phase 2 — Android recorder and initial exporters, weeks 8–13

- Implement action capture, locator ranking, and screenshot association.
- Support taps, text, scrolling, swipes, navigation, waits, and basic assertions.
- Add replay diagnostics and per-step failure screenshots.
- Implement Maestro YAML and Appium Python/TypeScript exporters.
- Generate dependency and execution instructions.
- Test against applications with dynamic lists, delayed content, and WebViews where supported.

**Exit criterion:** a user can record, edit, replay, export, and execute the standard Android regression suite.

### Phase 3 — iOS and host bridge, weeks 14–20

- Implement the production host bridge and secure pairing.
- Add iOS session setup, recording, element inspection, and replay.
- Handle application installation, signing requirements, permissions, and session recovery.
- Match iOS behavior to the Android step model.
- Validate Maestro and Appium exports on physical iOS devices and simulators.

**Exit criterion:** shared core flows produce equivalent recordings and passing exports on Android and iOS. This is the MVP release candidate.

### Phase 4 — Complete exporter matrix, weeks 21–27

- Add Appium Java, JavaScript, C#, and Go.
- Add Espresso Kotlin and Java.
- Add Detox TypeScript and JavaScript.
- Add XCUITest Swift.
- Implement framework-specific waits and assertions instead of arbitrary fixed delays.
- Detect unsupported steps before export and suggest compatible alternatives.
- Compile every generated language target in CI.
- Execute representative generated tests against fixture applications.

**Exit criterion:** every advertised framework/language combination has at least one generated test that compiles or parses and passes on its supported platform.

### Phase 5 — Beta hardening and version 1.0, weeks 28–32

- Improve flaky locator diagnostics and replay error messages.
- Add project import/export and backup.
- Complete secret redaction and screenshot-privacy controls.
- Test application updates, interrupted sessions, device disconnects, and corrupted projects.
- Run usability testing with QA engineers who did not participate in development.
- Publish installation, connection, generated-project, and troubleshooting guides.
- Freeze exporter schemas and establish backward-compatibility rules.

## 9. Testing strategy

### Unit tests

- Intermediate-representation validation and migrations.
- Locator ranking and fallback selection.
- Step editing and ordering.
- Exporter conversion and compatibility detection.
- Secret handling and redaction.

### Golden-file tests

- Maintain representative recordings for every exporter.
- Compare generated files against reviewed expected output.
- Review template changes explicitly to prevent accidental output drift.

### Integration tests

- Parse YAML and compile every generated programming-language target.
- Run generated tests against the fixture applications.
- Exercise Android and iOS recording and replay through real toolchains.
- Test interruption, reconnection, application restart, and missing-element behavior.

### Device coverage

Define minimum supported operating-system versions during Phase 0. The regular test matrix should include:

- At least two supported Android OS versions and both emulator and physical-device coverage.
- At least two supported iOS versions and both simulator and physical-device coverage.
- Native Android, native iOS, and compatible React Native/Detox targets.
- Phones first; tablet-specific layouts can follow after the core workflow is stable.

## 10. Quality and release gates

Version 1.0 should not ship until:

- All supported exporters compile or parse in CI using pinned, documented dependency versions.
- Every exporter has golden-file tests and executable integration tests.
- Unsupported actions always produce visible warnings.
- Core regression flows pass reliably in three consecutive clean runs.
- Recordings survive application restart and project-schema migration.
- Passwords and marked secrets are not stored as plain text or exposed where masking is supported.
- Generated projects include clear setup and execution commands.
- No critical issue remains in recording, project persistence, export, or replay.
- Installation and device-connection workflows have passed independent usability testing.

Performance and reliability should be measured using a fixed regression corpus, not judged only through manual demonstrations.

## 11. Security and privacy

Recording can capture credentials, personal information, and proprietary screens, so privacy is a core feature:

- Keep projects local by default.
- Encrypt stored secrets and require explicit opt-in for synchronization or telemetry.
- Support password-field detection and manual sensitive-region masking.
- Avoid embedding credentials in generated source; export environment-variable or secret references instead.
- Provide project deletion and export without screenshots.
- Authenticate host-bridge pairing and minimize requested device permissions.

## 12. Main risks and mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| iOS automation restrictions | Standalone cross-app recording is not feasible | Validate the host bridge first and communicate requirements clearly |
| Fragile element locators | Recorded tests fail after UI changes | Prefer semantic locators, retain fallbacks, and expose confidence warnings |
| Different framework capabilities | Exports lose behavior or become unreliable | Use a common capability model and fail visibly on unsupported steps |
| Many generated languages | High maintenance and dependency drift | Share Appium conversion logic, version templates, and compile outputs in CI |
| Mobile background/permission restrictions | Interrupted or incomplete recordings | Test lifecycle behavior early and persist recordings incrementally |
| Sensitive data captured during recording | Privacy or credential exposure | Use secret references, redaction, local storage, and explicit telemetry consent |
| Scope expands across five frameworks | Core recorder remains immature | Deliver the vertical MVP before implementing the full exporter matrix |

## 13. Team recommendation

- One shared mobile/UI engineer.
- One Android automation engineer.
- One iOS automation engineer.
- One test-framework/exporter engineer.
- Part-time product designer and technical writer.
- QA ownership shared by the team, with a dedicated QA engineer preferred for beta.

## 14. Deferred features

The following features should remain outside the MVP and probably outside version 1.0:

- AI-based test generation or autonomous self-healing.
- Visual-regression testing.
- Cloud device-farm integrations.
- Team collaboration and hosted dashboards.
- Visual drag-and-drop orchestration of large test suites.
- Automatic conversion between arbitrary existing framework projects.

The initial focus should be recording reliability and trustworthy exports, not the breadth of surrounding platform features.

## 15. Immediate next steps

1. Approve the **mobile application plus host bridge** product boundary.
2. Add **Swift** to the export-language requirements.
3. Confirm that Detox support is limited to compatible application setups.
4. Build the two native fixture applications and one React Native fixture application.
5. Run the Android and iOS feasibility spikes before committing to a release date.
6. Freeze the first version of the intermediate representation and the twenty core regression flows.
7. Begin the Android vertical slice: record, edit, replay, export, and execute.

## 16. Guiding development rule

> **Prove record → edit → replay → export → execute as one vertical slice before adding more frameworks or languages.**
