#!/bin/bash
# Builds, signs and packages the Mac app (no Python needed on the target Mac):
#   dist/Family Feudin.app   dist/FamilyFeudin-Mac.dmg   dist/FamilyFeudin-Mac.zip
# Usage (Terminal, from this folder):  ./build_mac.sh
# Mac counterpart of build_windows.ps1. Follows Apple's distribution guidance for apps outside the
# Mac App Store: hardened runtime, every binary signed inside-out (no --deep), secure timestamp,
# notarization, and a stapled ticket so Gatekeeper accepts the app even offline.
#
# Optional environment:
#   PYTHON               interpreter; a python.org "universal2" Python makes an Apple Silicon + Intel app
#   APP_VERSION          e.g. 1.2.0 (default: highest v* git tag, else 1.0.0)
#   BUILD_NUMBER         CFBundleVersion (default: 1)
#   SIGN_IDENTITY        "Developer ID Application: Name (TEAMID)". Unset = use the Developer ID Application
#                        certificate in your keychain (e.g. one Xcode created) if there is exactly one;
#                        "-" or none found = ad-hoc signature, which runs on this Mac but makes other
#                        Macs show the "Open Anyway" warning.
#   NOTARY_PROFILE       notarytool keychain profile, made once with `xcrun notarytool store-credentials`
#                        (easiest on your own Mac). Set = notarize + staple.
#   NOTARY_KEY_PATH, NOTARY_KEY_ID, NOTARY_ISSUER
#                        Or an App Store Connect API key (.p8), as used by GitHub Actions.
set -euo pipefail
cd "$(dirname "$0")"
PYTHON="${PYTHON:-python3}"
APP="Family Feudin"
BUNDLE_ID="com.justinpreston.familyfeudin"
MIN_MACOS="11.0"
ENTITLEMENTS="packaging/macos/entitlements.plist"
DIST="dist"
APP_PATH="$DIST/$APP.app"
DMG="$DIST/FamilyFeudin-Mac.dmg"
ZIP="$DIST/FamilyFeudin-Mac.zip"

if [ -z "${APP_VERSION:-}" ]; then
  APP_VERSION=$(git tag --list 'v[0-9]*' --sort=-v:refname 2>/dev/null | head -1 | sed 's/^v//' || true)
  APP_VERSION="${APP_VERSION:-1.0.0}"
fi
BUILD_NUMBER="${BUILD_NUMBER:-1}"
if [ -z "${SIGN_IDENTITY+set}" ]; then
  IDS=$(security find-identity -v -p codesigning 2>/dev/null | sed -n 's/.*"\(Developer ID Application: .*\)"/\1/p' | sort -u || true)
  if [ "$(printf '%s' "$IDS" | grep -c .)" = 1 ]; then SIGN_IDENTITY="$IDS"
  elif [ -n "$IDS" ]; then echo "Several Developer ID certificates found; set SIGN_IDENTITY to one of:"; echo "$IDS"; exit 1
  fi
fi
SIGN_IDENTITY="${SIGN_IDENTITY:-}"
[ "$SIGN_IDENTITY" = "-" ] && SIGN_IDENTITY=""
NOTARIZE=""
if [ -n "${NOTARY_PROFILE:-}" ]; then
  NOTARY_AUTH=(--keychain-profile "$NOTARY_PROFILE")
elif [ -n "${NOTARY_KEY_PATH:-}" ] && [ -n "${NOTARY_KEY_ID:-}" ] && [ -n "${NOTARY_ISSUER:-}" ]; then
  NOTARY_AUTH=(--key "$NOTARY_KEY_PATH" --key-id "$NOTARY_KEY_ID" --issuer "$NOTARY_ISSUER")
fi
if [ -n "${NOTARY_AUTH+set}" ]; then
  [ -n "$SIGN_IDENTITY" ] || { echo "Notarization needs SIGN_IDENTITY (a Developer ID certificate)."; exit 1; }
  NOTARIZE=1
fi
echo "Building $APP $APP_VERSION ($BUILD_NUMBER), signing: ${SIGN_IDENTITY:-ad-hoc}, notarize: ${NOTARIZE:-no}"

# --- 1. Tests and PyInstaller -------------------------------------------------------------
if [ ! -d .build-venv ]; then "$PYTHON" -m venv .build-venv; fi
.build-venv/bin/python -m pip install --quiet --upgrade pyinstaller
.build-venv/bin/python -m unittest discover -s tests

# Universal (Apple Silicon + Intel) when this Python supports it, otherwise this Mac's own chip.
ARCH=$(.build-venv/bin/python -c 'import sysconfig; print("universal2" if "universal2" in sysconfig.get_platform() else "")')

# App icon: a full .icns set (16 pt to 512 pt @2x) built with Apple's own tools.
ICONSET="build/AppIcon.iconset"
rm -rf build "$APP_PATH" "$DMG" "$ZIP"
mkdir -p "$ICONSET"
for size in 16 32 128 256 512; do
  sips -s format png -z $size $size public/icon.png --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
  sips -s format png -z $((size * 2)) $((size * 2)) public/icon.png --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o build/AppIcon.icns

.build-venv/bin/pyinstaller --noconfirm --onedir --windowed \
    --name "$APP" \
    --osx-bundle-identifier "$BUNDLE_ID" \
    ${ARCH:+--target-arch "$ARCH"} \
    --icon build/AppIcon.icns \
    --add-data "public:public" \
    --add-data "data/answer_key.json:data" \
    --add-data "data/editions:data/editions" \
    launcher.py

# --- 2. Info.plist ------------------------------------------------------------------------
PLIST="$APP_PATH/Contents/Info.plist"
setplist() { plutil -replace "$1" "-$2" "$3" "$PLIST"; }
setplist CFBundleName string "$APP"
setplist CFBundleDisplayName string "Family Feudin'"
setplist CFBundleShortVersionString string "$APP_VERSION"
setplist CFBundleVersion string "$BUILD_NUMBER"
setplist LSMinimumSystemVersion string "$MIN_MACOS"
setplist LSApplicationCategoryType string "public.app-category.board-games"
setplist NSHighResolutionCapable bool YES
setplist NSHumanReadableCopyright string "© $(date +%Y) Family Feudin'"
# Shown if macOS asks for Local Network access (macOS 15+), so the reason is clear to the player.
setplist NSLocalNetworkUsageDescription string "Family Feudin' runs the game on your home network so phones and the TV can connect to it."
plutil -lint "$PLIST" >/dev/null

# --- 3. Code signing ----------------------------------------------------------------------
# Inside-out: every dylib/.so/executable first, then the bundle itself. Apple recommends this
# over `codesign --deep`. Hardened runtime and a secure timestamp are required for notarization.
if [ -n "$SIGN_IDENTITY" ]; then
  SIGN=(codesign --force --options runtime --timestamp --sign "$SIGN_IDENTITY")
else
  # No hardened runtime for ad-hoc: its library validation rejects the bundled Python dylibs,
  # because ad-hoc signatures carry no Team ID, so the app would quit at launch.
  SIGN=(codesign --force --sign -)
fi
while IFS= read -r -d '' f; do
  if file -b "$f" | grep -q "Mach-O"; then "${SIGN[@]}" "$f"; fi
done < <(find "$APP_PATH/Contents" -type f ! -path "$APP_PATH/Contents/MacOS/$APP" -print0)
"${SIGN[@]}" --entitlements "$ENTITLEMENTS" "$APP_PATH"
codesign --verify --deep --strict --verbose=2 "$APP_PATH"

notarize() {  # $1 = file to submit (.zip or .dmg)
  xcrun notarytool submit "$1" "${NOTARY_AUTH[@]}" --wait --timeout 30m
}

# --- 4. Notarize and staple the app ---------------------------------------------------------
if [ -n "$NOTARIZE" ]; then
  ditto -c -k --sequesterRsrc --keepParent "$APP_PATH" build/notarize.zip
  notarize build/notarize.zip
  xcrun stapler staple "$APP_PATH"
  xcrun stapler validate "$APP_PATH"
  spctl --assess --type execute --verbose=2 "$APP_PATH"
fi

# --- 5. Disk image (drag-to-Applications) and zip --------------------------------------------
STAGE="build/dmg"
mkdir -p "$STAGE"
ditto "$APP_PATH" "$STAGE/$APP.app"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "$APP" -srcfolder "$STAGE" -fs HFS+ -format UDZO -ov "$DMG" >/dev/null
if [ -n "$SIGN_IDENTITY" ]; then
  codesign --force --timestamp --sign "$SIGN_IDENTITY" "$DMG"
fi
if [ -n "$NOTARIZE" ]; then
  notarize "$DMG"
  xcrun stapler staple "$DMG"
  spctl --assess --type open --context context:primary-signature --verbose=2 "$DMG"
fi
# ditto keeps the app's internal symlinks and signature intact (plain zip can break them).
ditto -c -k --sequesterRsrc --keepParent "$APP_PATH" "$ZIP"

echo
echo "Built: $(pwd)/$APP_PATH  $APP_VERSION ($BUILD_NUMBER), $(lipo -archs "$APP_PATH/Contents/MacOS/$APP")"
echo "Share: $(pwd)/$DMG"
echo "       $(pwd)/$ZIP"
