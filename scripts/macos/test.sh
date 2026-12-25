#!/usr/bin/env bash
# Checks the macOS app from its archive, or from the disk image for every Mac, and that it opens a window.
# Then it checks the disk image and the package against that app.
#   bash test.sh <version> <apple-silicon|intel|universal> <folder with the files>
set -euo pipefail
version=$1 platform=$2 files=$(cd -- "$3" && pwd)
here=$(cd -- "$(dirname -- "$0")" && pwd)
# shellcheck source=scripts/version.sh
source "$here/../version.sh"
stage=$(mktemp -d)
mounted=
cleanup() {
    if [[ -n "$mounted" ]]; then hdiutil detach "$mounted" -force || return; fi
    rm -rf -- "$stage"
}
trap cleanup EXIT
name=$APP_SLUG-macos-$platform
installed=/Applications/$APP_NAME.app

# from_image <folder>: puts the app from the disk image there.
from_image() {
    local try
    mkdir -p "$stage/image" "$1"
    for try in 1 2 3 4 5; do
        if hdiutil attach -nobrowse -readonly -mountpoint "$stage/image" "$files/$name.dmg"; then
            mounted=$stage/image
            break
        fi
        sleep $((try * 3))
    done
    [[ -n "$mounted" && "$(readlink "$mounted/Applications")" == /Applications ]]
    ditto "$mounted/$APP_NAME.app" "$1/$APP_NAME.app"
    hdiutil detach "$mounted" -force
    mounted=
}
# check_app <app>
check_app() {
    local contents=$1/Contents
    codesign --verify --deep --strict "$1"
    [[ "$(plutil -extract CFBundleIdentifier raw -o - "$contents/Info.plist")" == "$APP_ID" ]]
    [[ "$(plutil -extract CFBundleShortVersionString raw -o - "$contents/Info.plist")" == "$version" ]]
    [[ "$(plutil -extract CFBundleExecutable raw -o - "$contents/Info.plist")" == "$APP_WINDOW" ]]
    cmp "$APP_ROOT/assets/$APP_SLUG.icns" "$contents/Resources/$APP_SLUG.icns"
    check_programs "$contents/MacOS" "$contents/Resources"
}
# check_programs <folder with the programs> <folder with the documents>
check_programs() {
    local program
    for program in $APP_PROGRAMS; do right_version "$program" "$1/$program"; done
    older_names same_program "$1"
    cmp "$APP_ROOT/LICENSE" "$2/LICENSE"
}
same_program() { [[ "$1/$2" -ef "$1/$3" ]]; }

if [[ "$platform" == universal ]]; then
    from_image "$stage"
    app=$stage/$APP_NAME.app programs=$app/Contents/MacOS kinds=.pkg
    check_app "$app"
else
    archive=APP_ARCHIVE_macos_${platform//-/_}
    archive=${!archive}
    tar -xzf "$files/$archive" -C "$stage"
    app=$stage/$APP_NAME.app programs=$app/Contents/MacOS kinds=$APP_EACH_PROCESSOR
    if [[ -n "$APP_HAS_FLAT_ARCHIVES" ]]; then
        programs=$stage
        for program in $APP_PROGRAMS; do codesign --verify --strict "$programs/$program"; done
        check_programs "$stage" "$stage"
    else
        check_app "$app"
    fi
fi
swift "$here/window.swift" "$programs/$APP_WINDOW" "$stage/home"
if [[ "$platform" != universal && -z "$APP_HAS_INSTALL_TEST" ]]; then
    bash "$here/../test-install.sh" "$version" "$files" "$archive"
fi

if [[ " $kinds " == *' .dmg '* ]]; then
    from_image "$stage/copy"
    if [[ -n "$APP_HAS_FLAT_ARCHIVES" ]]; then
        app=$stage/copy/$APP_NAME.app
        check_app "$app"
    else
        diff -r "$app" "$stage/copy/$APP_NAME.app"
    fi
fi
if [[ " $kinds " != *' .pkg '* ]]; then exit; fi
pkgutil --expand-full "$files/$name.pkg" "$stage/package"
if [[ -d "$app" ]]; then diff -r "$app" "$stage/package/app.pkg/Payload$installed"; fi
# On a Mac in use, the app can be there already and sudo asks for a password.
if [[ -e "$installed" ]] || ! sudo -n true; then
    echo 'Compared what is in the package, but did not install it.'
    exit
fi
sudo installer -pkg "$files/$name.pkg" -target /
check_app "$installed"
if [[ -n "$APP_HAS_COMMANDS" ]]; then /usr/libexec/path_helper -s | grep -Fq "$installed/Contents/MacOS"; fi
sudo rm -rf -- "/Applications/${APP_NAME:?}.app" "/etc/paths.d/${APP_SLUG:?}"
sudo pkgutil --forget "$APP_ID"
