#!/bin/sh
# Creates the release signing key once (SEC-14). The keystore lives outside the repo and its
# password only in the macOS Keychain; neither is ever printed.
set -eu
keystore="${ANIMUX_KEYSTORE:-$HOME/.android/animux-release.jks}"
service="animux-release-keystore"

if [ -e "$keystore" ]; then
    printf 'ya existe %s: no se sobrescribe\n' "$keystore" >&2
    exit 1
fi
if security find-generic-password -a "$USER" -s "$service" >/dev/null 2>&1; then
    printf 'ya hay una contraseña "%s" en el Llavero: bórrala a mano si quieres empezar de cero\n' "$service" >&2
    exit 1
fi

mkdir -p "$(dirname "$keystore")"
ANIMUX_KEYSTORE_PASSWORD=$(openssl rand -base64 24)
export ANIMUX_KEYSTORE_PASSWORD
umask 077
keytool -genkeypair -keystore "$keystore" -storetype PKCS12 -alias animux \
    -keyalg RSA -keysize 4096 -validity 10000 -dname "CN=animux" \
    -storepass:env ANIMUX_KEYSTORE_PASSWORD -keypass:env ANIMUX_KEYSTORE_PASSWORD >/dev/null
chmod 600 "$keystore"
# `security` takes the secret as an argument; it is visible to this user's processes for an instant.
security add-generic-password -a "$USER" -s "$service" -w "$ANIMUX_KEYSTORE_PASSWORD"
unset ANIMUX_KEYSTORE_PASSWORD
printf 'llave creada en %s (contraseña en el Llavero: %s)\n' "$keystore" "$service"
