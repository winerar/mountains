#!/usr/bin/env bash
# Everything a change must pass before it is committed:
# strings in sync, Android lint, unit and screenshot tests, a release build.
set -euo pipefail
cd "$(dirname "$0")/.."
export ANDROID_HOME="${ANDROID_HOME:-/opt/android-sdk}"
python3 scripts/strings_check.py
./gradlew -q :app:lintDebug :app:testDebugUnitTest :app:assembleRelease
echo "check passed"
