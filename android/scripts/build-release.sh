#!/bin/sh
# Builds and verifies the signed release APK; prints its path (SEC-14).
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
ANIMUX_KEYSTORE="${ANIMUX_KEYSTORE:-$HOME/.android/animux-release.jks}"
[ -f "$ANIMUX_KEYSTORE" ] || { printf 'no existe %s: corre scripts/create-release-key.sh\n' "$ANIMUX_KEYSTORE" >&2; exit 1; }
ANIMUX_KEYSTORE_PASSWORD=$(security find-generic-password -a "$USER" -s animux-release-keystore -w)
ANIMUX_KEY_ALIAS=animux
export ANIMUX_KEYSTORE ANIMUX_KEYSTORE_PASSWORD ANIMUX_KEY_ALIAS

: "${JAVA_HOME:=/Applications/Android Studio.app/Contents/jbr/Contents/Home}"
export JAVA_HOME
cd "$here"
./gradlew -q :app:assembleRelease
unset ANIMUX_KEYSTORE_PASSWORD

apk="$here/app/build/outputs/apk/release/app-release.apk"
sdk="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
tools=$(ls -d "$sdk"/build-tools/* | sort -V | tail -1)
"$tools/apksigner" verify --print-certs "$apk" | grep -q "CN=animux" || { echo "firma inesperada" >&2; exit 1; }
if "$tools/aapt" dump badging "$apk" | grep -q "application-debuggable"; then
    echo "el APK es depurable" >&2; exit 1
fi
printf '%s\n' "$apk"
