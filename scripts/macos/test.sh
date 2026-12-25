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
    archive=APP_ARCHIVE_macos_${platform//-/_}
    archive=${!archive}
    tar -xzf "$files/$archive" -C "$stage"
fi

if [[ "$platform" != universal && -n "$APP_HAS_COMMANDS" ]]; then
    programs=$stage documents=$stage
    for program in $APP_PROGRAMS; do codesign --verify --strict "$programs/$program"; done
else
    contents=$stage/$APP_NAME.app/Contents
    programs=$contents/MacOS documents=$contents/Resources
    codesign --verify --deep --strict "$stage/$APP_NAME.app"
    [[ "$(plutil -extract CFBundleIdentifier raw -o - "$contents/Info.plist")" == "$APP_ID" ]]
    [[ "$(plutil -extract CFBundleShortVersionString raw -o - "$contents/Info.plist")" == "$version" ]]
    [[ "$(plutil -extract CFBundleExecutable raw -o - "$contents/Info.plist")" == "$APP_WINDOW" ]]
    cmp "$APP_ROOT/assets/$APP_SLUG.icns" "$documents/$APP_SLUG.icns"
fi
for program in $APP_PROGRAMS; do [[ "$("$programs/$program" --version)" == "$program $version" ]]; done
cmp "$APP_ROOT/LICENSE" "$documents/LICENSE"
swift "$here/window.swift" "$programs/$APP_WINDOW" "$stage/home"
if [[ "$platform" != universal && -z "$APP_HAS_INSTALL_TEST" ]]; then
    bash "$here/../test-install.sh" "$version" "$files" "$archive"
fi
