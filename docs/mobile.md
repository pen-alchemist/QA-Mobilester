# Mobile packaging

## Android

Install Buildozer in Linux or WSL and connect an emulator/device. From the repository root:

```bash
python -m pip install buildozer
buildozer android debug
buildozer android deploy run
```

The package includes Internet permission only for the authenticated host bridge. Android automation still requires Appium, UIAutomator2, adb, and a running device.

## iOS

Kivy iOS builds require macOS and Xcode. Bootstrap `kivy-ios`, create a Python 3.11-compatible build, and package the repository-root `main.py` with the `cryptography` and `httpx` dependencies. Use a development team and signing profile in Xcode.

The iOS app cannot independently control arbitrary applications. Run Appium with WebDriverAgent on a macOS host, sign both WebDriverAgent and the fixture/target application, and pair the mobile app to that host bridge.

## Fixture applications

- Android: open `fixtures/android` in Android Studio, or run `gradle assembleDebug` from that directory.
- iOS: `cd fixtures/ios && xcodegen generate`, then run the generated project in Xcode.
- React Native/Detox: complete the standard React Native native project setup in `fixtures/react-native`, install dependencies, build the selected configuration, and run `detox test --configuration android` or `ios`.

The React Native fixture uses Expo's native prebuild step for reproducible Android/iOS bootstrap projects. Run `npm install && npm run prebuild` before the Detox build commands. The resulting native directories are intentionally generated locally and excluded from source control.
