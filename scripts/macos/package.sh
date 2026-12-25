#!/usr/bin/env bash
# Makes the macOS app, its archive and its disk image. app.py runs it.
#   bash package.sh <version> <apple-silicon|intel> <folder with the programs> <documents> <output folder>
#   bash package.sh <version> universal <folder with both archives>
# The archive holds the app, or the programs themselves for an app with commands.
# The app has a local signature only. Apple has not checked it.
set -euo pipefail
version=$1 platform=$2
here=$(cd -- "$(dirname -- "$0")" && pwd)
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
app=$stage/image/$APP_NAME.app
contents=$app/Contents
mkdir "$stage/image"

archive() {
    local name=APP_ARCHIVE_macos_${1//-/_}
    printf '%s' "${!name}"
}
# copy <programs> <documents> <folder for the programs> <folder for the documents>
copy() {
    local file
    mkdir -p "$3" "$4"
    for file in $APP_PROGRAMS; do install -m 755 "$1/$file" "$3/"; done
    for file in "$2"/*; do
        if [[ " $APP_PROGRAMS " != *" ${file##*/} "* ]]; then install -m 644 "$file" "$4/"; fi
    done
}
# make_app <programs> <documents> <app>
make_app() {
    copy "$1" "$2" "$3/Contents/MacOS" "$3/Contents/Resources"
    install -m 644 "$APP_ROOT/assets/$APP_SLUG.icns" "$3/Contents/Resources/"
    sed "s/@VERSION@/$version/; s/@NAME@/$APP_NAME/; s/@SLUG@/$APP_SLUG/; s/@WINDOW@/$APP_WINDOW/; s/@ID@/$APP_ID/; s/@MINIMUM@/$MACOSX_DEPLOYMENT_TARGET/" \
        "$here/Info.plist" > "$3/Contents/Info.plist"
    plutil -lint "$3/Contents/Info.plist"
}
sign() { codesign --force --sign - --timestamp=none "$1"; }

if [[ "$platform" == universal ]]; then
    output=$(cd -- "$3" && pwd)
    for half in apple-silicon intel; do
        mkdir "$stage/$half"
        tar -xzf "$output/$(archive "$half")" -C "$stage/$half"
        if [[ -n "$APP_HAS_COMMANDS" ]]; then make_app "$stage/$half" "$stage/$half" "$stage/$half/$APP_NAME.app"; fi
    done
    ditto "$stage/apple-silicon/$APP_NAME.app" "$app"
    for program in $APP_PROGRAMS; do
        lipo -create "$stage/apple-silicon/$APP_NAME.app/Contents/MacOS/$program" \
            "$stage/intel/$APP_NAME.app/Contents/MacOS/$program" -output "$contents/MacOS/$program"
        lipo "$contents/MacOS/$program" -verify_arch arm64 x86_64
    done
    # Each half has libraries of its own, so both lists stay.
    for half in apple-silicon intel; do
        ditto "$stage/$half/$APP_NAME.app/Contents/Resources/THIRD-PARTY-NOTICES.txt" \
            "$contents/Resources/THIRD-PARTY-NOTICES-$half.txt"
    done
    rm "$contents/Resources/THIRD-PARTY-NOTICES.txt"
else
    mkdir -p "$5"
    output=$(cd -- "$5" && pwd)
    if [[ -n "$APP_HAS_COMMANDS" ]]; then
        copy "$3" "$4" "$stage/flat" "$stage/flat"
        for program in $APP_PROGRAMS; do sign "$stage/flat/$program"; done
        (cd "$stage/flat" && tar -czf "$output/$(archive "$platform")" *)
        exit
    fi
    make_app "$3" "$4" "$app"
fi
# The app's own signature covers only the program that opens the window.
for program in $APP_PROGRAMS; do
    if [[ "$program" != "$APP_WINDOW" ]]; then sign "$contents/MacOS/$program"; fi
done
sign "$app"
codesign --verify --deep --strict "$app"

if [[ "$platform" != universal ]]; then
    tar -C "$stage/image" -czf "$output/$(archive "$platform")" "$APP_NAME.app"
    exit
fi
ln -s /Applications "$stage/image/Applications"
# The disk system of a hosted Mac is sometimes busy.
for try in 1 2 3 4; do
    if hdiutil create -ov -volname "$APP_NAME" -srcfolder "$stage/image" -fs HFS+ -format UDZO \
        "$output/$APP_SLUG-macos-universal.dmg"; then
        exit
    fi
    sleep $((try * 3))
done
exit 1
