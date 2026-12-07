[app]
title = Sky Fighter 2
package.name = skyfighter2
package.domain = org.kilonova
source.dir = .
source.include_exts = py,png
source.exclude_dirs = screenshots,screenshots_v200,screenshots_v210,difftest,difftest22,bin,.buildozer,__pycache__,tools
source.exclude_patterns = *.apk,*.zip,icon_512.png,*.json,*.log,*.txt,main_v200_backup.py,main_v210_backup.py
version = 2.1.0
requirements = python3==3.10.14,hostpython3==3.10.14,pygame
orientation = portrait
fullscreen = 1
icon.filename = icon.png
presplash.filename = presplash.png
android.api = 34
android.minapi = 24
android.ndk = 25b
android.accept_sdk_license = True
android.archs = arm64-v8a,armeabi-v7a
android.wakelock = True
android.numeric_version = 20100
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 0
