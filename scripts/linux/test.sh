#!/usr/bin/env bash
# Checks the Linux files. It installs packages, so run it only on a computer for tests.
#   bash test.sh <version> <x64|arm64> <folder with the files>
set -euo pipefail
version=$1 arch=$2 files=$(realpath "$3")
here=$(cd -- "$(dirname -- "$0")" && pwd)
# shellcheck source=scripts/version.sh
source "$here/../version.sh"
icon=/usr/share/icons/hicolor/scalable/apps/$APP_ID.svg

share=$APP_ROOT/packaging/linux/share
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT

same_program() { [[ "/usr/bin/$1" -ef "/usr/bin/$2" ]]; }
installed() {
    for program in $APP_PROGRAMS; do right_version "$program" "/usr/bin/$program"; done
    older_names same_program
    if [[ -d "$share" ]]; then (cd "$share" && find . -type f -exec cmp {} /usr/share/{} \;) > "$stage/differences" 2>&1; fi
    if [[ -s "$stage/differences" ]]; then cat "$stage/differences" >&2; return 1; fi
    desktop-file-validate "/usr/share/applications/$APP_ID.desktop"
    cmp "$APP_ROOT/assets/$APP_SLUG.svg" "$icon"
    test -s "/usr/share/doc/$APP_SLUG/THIRD-PARTY-NOTICES.txt"
}

appimage=APP_APPIMAGE_$arch
bash "$here/test-appimage.sh" "$files/${!appimage}" "$version" "^$APP_NAME\$"

sudo apt-get install -y --no-install-recommends "$files/$APP_SLUG-linux-$arch.deb"
installed
sudo dpkg -r "$APP_SLUG"
test ! -e "$icon"

# Ubuntu does not keep its own libraries in rpm's list.
sudo rpm -i --nodeps "$files/$APP_SLUG-linux-$arch.rpm"
installed
sudo rpm -e "$APP_SLUG"
test ! -e "$icon"

archive=APP_ARCHIVE_linux_$arch
if [[ -z "$APP_HAS_INSTALL_TEST" ]]; then bash "$here/../test-install.sh" "$version" "$files" "${!archive}"; fi
