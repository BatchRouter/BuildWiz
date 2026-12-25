#!/usr/bin/env bash
# Checks what is in a package, then installs it, runs its programs and removes it again.
# The APP_ variables come from app.py. When there is a copy of the app, the package has to hold exactly that.
#   bash test-installer.sh <package> <Name.app>
set -euo pipefail
package=$1 app=$2
here=$(cd -- "$(dirname -- "$0")" && pwd)
# shellcheck source=scripts/version.sh
source "$here/../version.sh"
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
installed=/Applications/$APP_NAME.app

pkgutil --expand-full "$package" "$stage/package"
if [[ -d "$app" ]]; then diff -r "$app" "$stage/package/app.pkg/Payload$installed"; fi
# On a Mac in use, the app can be there already and sudo asks for a password.
if [[ -e "$installed" ]] || ! sudo -n true; then
    echo 'Compared what is in the package, but did not install it.'
    exit
fi
sudo installer -pkg "$package" -target /
diff -r "$stage/package/app.pkg/Payload$installed" "$installed"
codesign --verify --deep --strict "$installed"
for program in $APP_PROGRAMS; do right_version "$program" "$installed/Contents/MacOS/$program"; done
older_names same_program "$installed/Contents/MacOS"
if [[ -n "$APP_HAS_COMMANDS" ]]; then /usr/libexec/path_helper -s | grep -Fq "$installed/Contents/MacOS"; fi
sudo rm -rf -- "/Applications/${APP_NAME:?}.app" "/etc/paths.d/${APP_SLUG:?}"
sudo pkgutil --forget "$APP_ID"
