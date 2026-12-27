#!/usr/bin/env bash
# Runs the app's install.sh against the files of this build, in a home folder of its own.
#   bash test-install.sh <version> <folder with the files>
# An app with more to check has a packaging/check-install.sh, which gets the program and that folder.
set -euo pipefail
version=$1 files=$(cd -- "$2" && pwd)
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
# A space and a sign that need care in a menu entry.
home="$stage/my \$home"
mkdir -p "$stage/web" "$stage/bin" "$home"
sum() { if command -v sha256sum >/dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }
(cd "$files" && sum -- *) > "$stage/web/$APP_CHECKSUMS"

# Gives install.sh this build's files. Only an app that says it needs the network gets anything else.
real_curl=$(command -v curl)
preview_api="https://api.github.com/repos/${APP_REPOSITORY#https://github.com/}/releases?per_page=1"
cat > "$stage/bin/curl" <<SH
#!/bin/sh
last= out= url=
for word do
    case "\$last" in -o | --output) out=\$word ;; esac
    case "\$word" in
        $APP_REPOSITORY/releases/* | "$preview_api") url=\$word ;;
    esac
    last=\$word
done
# Preview installers discover the version from the releases API first.
if [ "\$url" = "$preview_api" ]; then
    printf '%s\n' '[{"tag_name":"v$version","prerelease":true}]' > "\$out"
    exit 0
fi
if [ -z "\$url" ] && [ -n "$APP_INSTALLER_USES_NETWORK" ]; then exec '$real_curl' "\$@"; fi
case "\${url%/*}" in
    "$APP_REPOSITORY/releases/download/v$version" | "$APP_REPOSITORY/releases/latest/download") ;;
    *) exit 22 ;;
esac
name=\${url##*/}
if [ -f "$stage/web/\$name" ]; then exec cp "$stage/web/\$name" "\$out"; fi
cp "$files/\$name" "\$out"
if [ -e "$stage/damaged" ]; then echo damaged >> "\$out"; fi
SH
chmod +x "$stage/bin/curl"
# The app's own install.sh, or the one that BuildWiz made for it.
script=${APP_INSTALL_SH:?app.py sets this}
run() { env -u XDG_DATA_HOME HOME="$home" PATH="$stage/bin:/usr/bin:/bin:/usr/sbin:/sbin" sh "$script" "$@"; }
refuses() {
    touch "$stage/damaged"
    if run --version "v$version"; then
        echo 'install.sh accepted a damaged download.' >&2
        return 1
    fi
    rm "$stage/damaged"
}

# Half of the script does nothing, and a damaged download too.
lines=$(wc -l < "$script")
for part in $((lines / 2)) $((lines - 1)); do
    head -n "$part" "$script" | HOME="$home" PATH="$stage/bin:/usr/bin:/bin" sh -s -- --version "v$version" 2>/dev/null || true
    [[ -z "$(ls -A "$home")" ]]
done
refuses
[[ -z "$(ls -A "$home")" ]]

run --version "v$version"
if [[ "$(uname -s)" == Darwin ]]; then
    program="$home/Applications/$APP_NAME.app/Contents/MacOS/$APP_SLUG"
    codesign --verify --deep --strict "$home/Applications/$APP_NAME.app"
else
    program="$home/.local/bin/$APP_SLUG"
    entry="$home/.local/share/applications/$APP_ID.desktop"
    desktop-file-validate "$entry"
    # The menu must read the same path from it.
    [[ "$(/usr/bin/python3 -c '
import sys
from gi.repository import Gio, GLib
command = Gio.DesktopAppInfo.new_from_filename(sys.argv[1]).get_commandline()
print(GLib.shell_parse_argv(command)[1][0])' "$entry")" == "$program" ]]
fi
[[ "$("$program" --version)" == "$APP_SLUG $version" ]]
if [[ -f "$APP_ROOT/packaging/check-install.sh" ]]; then bash "$APP_ROOT/packaging/check-install.sh" "$program" "$home"; fi
# Without a version it takes the newest release. A second run updates in place, and a damaged download changes nothing.
run
refuses
[[ "$("$program" --version)" == "$APP_SLUG $version" ]]
echo 'install.sh passed.'
