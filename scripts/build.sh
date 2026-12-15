#!/usr/bin/env bash
# Builds the release APK (signed with the debug key unless KEYSTORE_FILE is set)
# and prints where it is. Usage: scripts/build.sh [debug|release]
set -euo pipefail
cd "$(dirname "$0")/.."
export ANDROID_HOME="${ANDROID_HOME:-/opt/android-sdk}"
type="${1:-release}"
task="assemble${type^}"
./gradlew -q "$task"
apk="$(ls app/build/outputs/apk/$type/*.apk)"
echo "$apk ($(du -h "$apk" | cut -f1))"
