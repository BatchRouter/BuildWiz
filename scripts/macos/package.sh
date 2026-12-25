#!/usr/bin/env bash
# Makes the macOS app, its archive, its disk image and its installer package. app.py runs it.
#   bash package.sh <version> <apple-silicon|intel> <folder with the programs> <documents> <output folder>
#   bash package.sh <version> universal <folder with both archives>
# The image and the package are for every Mac, and also for one processor when the app asks for that.
# The archive holds the app, or the programs themselves for most apps with commands.
# The app has a local signature only. Apple has not checked it.
set -euo pipefail
version=$1 platform=$2
here=$(cd -- "$(dirname -- "$0")" && pwd)
# shellcheck source=scripts/version.sh
source "$here/../version.sh"
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
app=$stage/image/$APP_NAME.app
contents=$app/Contents
mkdir "$stage/image"

archive() {
    local name=APP_ARCHIVE_macos_${1//-/_}
    printf '%s' "${!name}"
}
link() { ln -s "$3" "$1/$2"; }
# copy <programs> <documents> <folder for the programs> <folder for the documents>
copy() {
    local file
    mkdir -p "$3" "$4"
    for file in $APP_PROGRAMS; do install -m 755 "$1/$file" "$3/"; done
    older_names link "$3"
    for file in "$2"/*; do
        if [[ " $APP_PROGRAMS " != *" ${file##*/} "* && ! -L "$file" ]]; then install -m 644 "$file" "$4/"; fi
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
        parts=$stage/$half
        if [[ -n "$APP_HAS_FLAT_ARCHIVES" ]]; then parts=$stage/parts-$half; fi
        mkdir "$parts"
        tar -xzf "$output/$(archive "$half")" -C "$parts"
        if [[ -n "$APP_HAS_FLAT_ARCHIVES" ]]; then make_app "$parts" "$parts" "$stage/$half/$APP_NAME.app"; fi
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
    if [[ -n "$APP_HAS_FLAT_ARCHIVES" ]]; then
        copy "$3" "$4" "$stage/flat" "$stage/flat"
        for program in $APP_PROGRAMS; do sign "$stage/flat/$program"; done
        (cd "$stage/flat" && tar -czf "$output/$(archive "$platform")" *)
        if [[ -z "$APP_EACH_PROCESSOR" ]]; then exit; fi
    fi
    make_app "$3" "$4" "$app"
fi
# The app's own signature covers only the program that opens the window.
for program in $APP_PROGRAMS; do
    if [[ "$program" != "$APP_WINDOW" ]]; then sign "$contents/MacOS/$program"; fi
done
sign "$app"
codesign --verify --deep --strict "$app"

if [[ "$platform" != universal && -z "$APP_HAS_FLAT_ARCHIVES" ]]; then
    tar -C "$stage/image" -czf "$output/$(archive "$platform")" "$APP_NAME.app"
fi
case "$platform" in
    universal) kinds='.dmg .pkg' processors=arm64,x86_64 ;;
    apple-silicon) kinds=$APP_EACH_PROCESSOR processors=arm64 ;;
    intel) kinds=$APP_EACH_PROCESSOR processors=x86_64 ;;
esac

# The package installs for every user of the Mac, and puts the commands on their PATH.
make_package() {
    local root=$stage/root
    mkdir -p "$root/Applications"
    ditto "$app" "$root/Applications/$APP_NAME.app"
    if [[ -n "$APP_HAS_COMMANDS" ]]; then
        mkdir -p "$root/private/etc/paths.d"
        echo "/Applications/$APP_NAME.app/Contents/MacOS" > "$root/private/etc/paths.d/$APP_SLUG"
    fi
    pkgbuild --analyze --root "$root" "$stage/parts.plist"
    # Otherwise the installer looks for another copy of the app on the Mac and replaces that one.
    /usr/libexec/PlistBuddy -c 'Set :0:BundleIsRelocatable false' "$stage/parts.plist"
    pkgbuild --root "$root" --component-plist "$stage/parts.plist" --identifier "$APP_ID" --version "$version" \
        --install-location / "$stage/app.pkg"
    cat > "$stage/Distribution" <<DISTRIBUTION
<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2">
    <title>$APP_NAME</title>
    <options customize="never" hostArchitectures="$processors"/>
    <domains enable_anywhere="false" enable_currentUserHome="false" enable_localSystem="true"/>
    <volume-check><allowed-os-versions><os-version min="$MACOSX_DEPLOYMENT_TARGET"/></allowed-os-versions></volume-check>
    <choices-outline><line choice="app"/></choices-outline>
    <choice id="app" visible="false"><pkg-ref id="$APP_ID"/></choice>
    <pkg-ref id="$APP_ID">app.pkg</pkg-ref>
</installer-gui-script>
DISTRIBUTION
    productbuild --distribution "$stage/Distribution" --package-path "$stage" "$output/$APP_SLUG-macos-$platform.pkg"
}
# The disk system of a hosted Mac is sometimes busy.
make_image() {
    local try
    ln -s /Applications "$stage/image/Applications"
    for try in 1 2 3 4; do
        if hdiutil create -ov -volname "$APP_NAME" -srcfolder "$stage/image" -fs HFS+ -format UDZO \
            "$output/$APP_SLUG-macos-$platform.dmg"; then
            return
        fi
        sleep $((try * 3))
    done
    return 1
}
case " $kinds " in *' .pkg '*) make_package ;; esac
case " $kinds " in *' .dmg '*) make_image ;; esac
