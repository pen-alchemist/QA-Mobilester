# Connection and troubleshooting

## Bridge pairing

1. Start Appium on the desktop host and confirm it listens on port 4723.
2. Run `qa-mobilester-bridge --show-token`.
3. On a desktop UI use `http://127.0.0.1:8765`; on a phone use the host's LAN address and start the bridge with `--host 0.0.0.0`.
4. Paste the token into the application. It is stored in the encrypted settings file, not in project recordings.

Only expose the bridge on a trusted network. There is no unauthenticated pairing endpoint. Firewall rules should limit access to trusted devices.

## Android

- `adb devices` must report `device`, not `unauthorized` or `offline`.
- Install and launch the target application once.
- Use the application package and, where needed, the fully qualified or relative launcher activity.
- Appium normally installs UIAutomator2 server components on first use.

## iOS

- Use a macOS host with Xcode and a development-signed WebDriverAgent.
- The target must be signed and installed on the simulator/device.
- Physical devices require developer mode and appropriate provisioning.
- A Windows/Linux bridge can serve Android sessions, but cannot provide local XCUITest execution without a macOS Appium host.

## Replay failures

The replay view stops on the first failed step and retains a failure screenshot. Fragile XPath and coordinate locators are flagged. Prefer accessibility identifiers or native resource IDs, retain a fallback, and use a condition-based wait instead of a fixed delay for delayed content.

## Secrets

A secret step contains only a reference such as `PASSWORD`. Enter its value when replaying. For generated projects, set `QA_PASSWORD` in the environment; Espresso reads an instrumentation argument instead. Secrets are not included in recordings, ZIP exports, screenshots metadata, or bridge logs.

## Corrupted projects

The dashboard reports unreadable encrypted project files individually without blocking other projects. Restore from an explicit JSON backup using **Import**. Keep the application private data directory and its storage key together when moving an encrypted project manually; normally use backup/export instead.
