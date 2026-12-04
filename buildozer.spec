[app]
title = QA Mobilester
package.name = qamobilester
package.domain = com.qamobilester
source.dir = .
source.include_exts = py,kv,png,jpg,json
version = 1.0.0
requirements = python3,kivy,cryptography,httpx,pillow
orientation = portrait
fullscreen = 0
android.permissions = INTERNET
android.api = 35
android.minapi = 26
android.ndk = 26b
ios.kivy_ios_url = https://github.com/kivy/kivy-ios
ios.kivy_ios_branch = master

[buildozer]
log_level = 2
warn_on_root = 1
