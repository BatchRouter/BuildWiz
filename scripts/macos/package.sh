#!/usr/bin/env bash
# Makes the macOS app, its archive and its disk image. app.py runs it.
#   bash package.sh <version> <apple-silicon|intel> <program> <documents> <output folder>
#   bash package.sh <version> universal <folder with both archives>
# The app has a local signature only. Apple has not checked it.
set -euo pipefail
version=$1 platform=$2
here=$(cd -- "$(dirname -- "$0")" && pwd)
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
app=$stage/image/$APP_NAME.app
contents=$app/Contents
mkdir "$stage/image"

if [[ "$platform" == universal ]]; then
    output=$(cd -- "$3" && pwd)
    for half in apple-silicon intel; do
        mkdir "$stage/$half"
        tar -xzf "$output/$APP_SLUG-macos-$half.tar.gz" -C "$stage/$half"
    done
    ditto "$stage/apple-silicon/$APP_NAME.app" "$app"
    lipo -create "$stage/apple-silicon/$APP_NAME.app/Contents/MacOS/$APP_SLUG" \
        "$stage/intel/$APP_NAME.app/Contents/MacOS/$APP_SLUG" -output "$contents/MacOS/$APP_SLUG"
    lipo "$contents/MacOS/$APP_SLUG" -verify_arch arm64 x86_64
    # Each half has libraries of its own, so both lists stay.
    for half in apple-silicon intel; do
        ditto "$stage/$half/$APP_NAME.app/Contents/Resources/THIRD-PARTY-NOTICES.txt" \
            "$contents/Resources/THIRD-PARTY-NOTICES-$half.txt"
    done
    rm "$contents/Resources/THIRD-PARTY-NOTICES.txt"
else
    program=$3 documents=$4
    mkdir -p "$5" "$contents/MacOS" "$contents/Resources"
    output=$(cd -- "$5" && pwd)
    install -m 755 "$program" "$contents/MacOS/$APP_SLUG"
    install -m 644 "$documents"/* "$APP_ROOT/assets/$APP_SLUG.icns" "$contents/Resources/"
    sed "s/@VERSION@/$version/; s/@NAME@/$APP_NAME/; s/@SLUG@/$APP_SLUG/; s/@ID@/$APP_ID/; s/@MINIMUM@/$MACOSX_DEPLOYMENT_TARGET/" \
        "$here/Info.plist" > "$contents/Info.plist"
    plutil -lint "$contents/Info.plist"
fi
codesign --force --sign - --timestamp=none "$app"
codesign --verify --deep --strict "$app"

if [[ "$platform" != universal ]]; then
    tar -C "$stage/image" -czf "$output/$APP_SLUG-macos-$platform.tar.gz" "$APP_NAME.app"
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
