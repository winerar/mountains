#!/usr/bin/env bash
# Installs the Android SDK pieces this project builds with, into $ANDROID_HOME
# (default /opt/android-sdk), and writes local.properties. Safe to run again.
set -euo pipefail
SDK="${ANDROID_HOME:-/opt/android-sdk}"
TOOLS="commandlinetools-linux-17093898_latest.zip"
if [ ! -x "$SDK/cmdline-tools/latest/bin/sdkmanager" ]; then
	mkdir -p "$SDK/cmdline-tools"
	tmp="$(mktemp -d)"
	curl -sSL -o "$tmp/tools.zip" "https://dl.google.com/android/repository/$TOOLS"
	unzip -q "$tmp/tools.zip" -d "$tmp"
	mv "$tmp/cmdline-tools" "$SDK/cmdline-tools/latest"
	rm -rf "$tmp"
fi
yes | "$SDK/cmdline-tools/latest/bin/sdkmanager" --licenses >/dev/null 2>&1 || true
"$SDK/cmdline-tools/latest/bin/sdkmanager" "platforms;android-36" "build-tools;36.0.0" "platform-tools" >/dev/null
cd "$(dirname "$0")/.."
echo "sdk.dir=$SDK" > local.properties
echo "android sdk ready in $SDK"
