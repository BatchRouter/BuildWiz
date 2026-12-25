#!/usr/bin/env bash
# Makes a package that installs a finished app for every user of the Mac, and puts its commands on their PATH.
# The APP_ variables come from app.py.
#   bash installer.sh <Name.app> <output .pkg>
set -euo pipefail
app=$(cd -- "$1" && pwd) output=$2
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
root=$stage/root
mkdir -p "$root/Applications"
ditto "$app" "$root/Applications/$APP_NAME.app"
if [[ -n "$APP_HAS_COMMANDS" ]]; then
    mkdir -p "$root/private/etc/paths.d"
    echo "/Applications/$APP_NAME.app/Contents/MacOS" > "$root/private/etc/paths.d/$APP_SLUG"
fi
processors=$(lipo -archs "$app/Contents/MacOS/$APP_WINDOW")
pkgbuild --analyze --root "$root" "$stage/parts.plist"
# Otherwise the installer looks for another copy of the app on the Mac and replaces that one.
/usr/libexec/PlistBuddy -c 'Set :0:BundleIsRelocatable false' "$stage/parts.plist"
pkgbuild --root "$root" --component-plist "$stage/parts.plist" --identifier "$APP_ID" --version "$APP_VERSION" \
    --install-location / "$stage/app.pkg"
cat > "$stage/Distribution" <<DISTRIBUTION
<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2">
    <title>$APP_NAME</title>
    <options customize="never" hostArchitectures="${processors// /,}"/>
    <domains enable_anywhere="false" enable_currentUserHome="false" enable_localSystem="true"/>
    <volume-check><allowed-os-versions><os-version min="$MACOSX_DEPLOYMENT_TARGET"/></allowed-os-versions></volume-check>
    <choices-outline><line choice="app"/></choices-outline>
    <choice id="app" visible="false"><pkg-ref id="$APP_ID"/></choice>
    <pkg-ref id="$APP_ID">app.pkg</pkg-ref>
</installer-gui-script>
DISTRIBUTION
productbuild --distribution "$stage/Distribution" --package-path "$stage" "$output"
