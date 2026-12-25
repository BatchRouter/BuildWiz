#!/usr/bin/env bash
# Checks the macOS app from its archive or disk image, and that it opens a window.
#   bash test.sh <version> <apple-silicon|intel|universal> <folder with the files>
set -euo pipefail
version=$1 platform=$2 files=$(cd -- "$3" && pwd)
here=$(cd -- "$(dirname -- "$0")" && pwd)
stage=$(mktemp -d)
mounted=
cleanup() {
    if [[ -n "$mounted" ]]; then hdiutil detach "$mounted" -force || return; fi
    rm -rf -- "$stage"
}
trap cleanup EXIT

if [[ "$platform" == universal ]]; then
    mkdir "$stage/image"
    for try in 1 2 3 4 5; do
        if hdiutil attach -nobrowse -readonly -mountpoint "$stage/image" "$files/$APP_SLUG-macos-universal.dmg"; then
            mounted=$stage/image
            break
        fi
        sleep $((try * 3))
    done
    [[ -n "$mounted" && "$(readlink "$mounted/Applications")" == /Applications ]]
    ditto "$mounted/$APP_NAME.app" "$stage/$APP_NAME.app"
else
    tar -xzf "$files/$APP_SLUG-macos-$platform.tar.gz" -C "$stage"
fi

contents=$stage/$APP_NAME.app/Contents
codesign --verify --deep --strict "$stage/$APP_NAME.app"
[[ "$(plutil -extract CFBundleIdentifier raw -o - "$contents/Info.plist")" == "$APP_ID" ]]
[[ "$(plutil -extract CFBundleShortVersionString raw -o - "$contents/Info.plist")" == "$version" ]]
[[ "$("$contents/MacOS/$APP_SLUG" --version)" == "$APP_SLUG $version" ]]
cmp "$APP_ROOT/assets/$APP_SLUG.icns" "$contents/Resources/$APP_SLUG.icns"
cmp "$APP_ROOT/LICENSE" "$contents/Resources/LICENSE"
swift "$here/window.swift" "$contents/MacOS/$APP_SLUG" "$stage/home"
if [[ "$platform" != universal ]]; then
    bash "$here/../test-install.sh" "$version" "$files" "$APP_SLUG-macos-$platform.tar.gz"
fi
