#!/usr/bin/env bash
# Checks the Linux files. It installs packages, so run it only on a computer for tests.
#   bash test.sh <version> <x64|arm64> <folder with the files>
set -euo pipefail
version=$1 arch=$2 files=$(realpath "$3")
here=$(cd -- "$(dirname -- "$0")" && pwd)
icon=/usr/share/icons/hicolor/scalable/apps/$APP_ID.svg

installed() {
    [[ "$("/usr/bin/$APP_SLUG" --version)" == "$APP_SLUG $version" ]]
    desktop-file-validate "/usr/share/applications/$APP_ID.desktop"
    cmp "$APP_ROOT/assets/$APP_SLUG.svg" "$icon"
    test -s "/usr/share/doc/$APP_SLUG/THIRD-PARTY-NOTICES.txt"
}

bash "$here/test-appimage.sh" "$files/$APP_SLUG-linux-$arch.AppImage" "$APP_SLUG" \
    "$APP_SLUG $version" "^$APP_NAME\$"

sudo apt-get install -y --no-install-recommends "$files/$APP_SLUG-linux-$arch.deb"
installed
sudo dpkg -r "$APP_SLUG"
test ! -e "$icon"

# Ubuntu does not keep its own libraries in rpm's list.
sudo rpm -i --nodeps "$files/$APP_SLUG-linux-$arch.rpm"
installed
sudo rpm -e "$APP_SLUG"
test ! -e "$icon"

bash "$here/../test-install.sh" "$version" "$files" "$APP_SLUG-linux-$arch.tar.gz"
