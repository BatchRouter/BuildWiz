#!/usr/bin/env bash
# Check an AppImage's update information, then its commands and window, both mounted and unpacked.
# APP_NAME, APP_PROGRAMS and APP_REPOSITORY come from app.py.
#   bash test-appimage.sh <AppImage> <version> <window title regex>
set -euo pipefail

here=$(cd -- "$(dirname -- "$0")" && pwd)
# shellcheck source=scripts/version.sh
source "$here/../version.sh"
image=$(realpath "$1")
version=$2
title=$3
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
mkdir "$stage/a folder"

file=${image##*/}
(cd "$stage" && "$image" --appimage-extract '*.desktop' >/dev/null)
entry=$(cat "$stage"/squashfs-root/*.desktop)
grep -Fxq "X-AppImage-Name=$APP_NAME" <<< "$entry"
grep -Fxq "Name=$APP_NAME" <<< "$entry"
grep -Fxq "X-AppImage-Version=$version" <<< "$entry"
grep -Fxq "X-AppImage-UpdateURL=$APP_REPOSITORY" <<< "$entry"
IFS='|' read -r kind owner name tag pattern < <("$image" --appimage-updateinformation)
[[ "$kind|https://github.com/$owner/$name|$tag" == "gh-releases-zsync|$APP_REPOSITORY|latest" ]]
# shellcheck disable=SC2053 # The pattern can contain a wildcard, so leave it unquoted.
[[ "$file.zsync" == $pattern ]]
header=$(sed '/^$/q' "$image.zsync" | tr -d '\0')
grep -Fxq "URL: $file" <<< "$header"
grep -Fxq "Length: $(stat -c %s "$image")" <<< "$header"
grep -Fxq "SHA-1: $(sha1sum "$image" | cut -d ' ' -f1)" <<< "$header"
echo 'Update information passed.'

# A path with a space also covers quoting in AppRun.
cp "$image" "$stage/a folder/App.AppImage"
image="$stage/a folder/App.AppImage"
for program in $APP_PROGRAMS; do ln -s "$image" "$stage/$program"; done

for unpack in '' 1; do
    if [[ -z "$unpack" ]] && { [[ ! -w /dev/fuse ]] || ! command -v fusermount3 >/dev/null; }; then
        echo 'Skipped the mounted check: FUSE is not available.'
        continue
    fi
    if [[ -n "$unpack" ]]; then export APPIMAGE_EXTRACT_AND_RUN=1; else unset APPIMAGE_EXTRACT_AND_RUN; fi
    for program in $APP_PROGRAMS; do
        right_version "$program" "$image" "$program"
        right_version "$program" "$stage/$program"
    done
    bash "$here/window.sh" "$title" "$image"
    printf 'Commands and window passed (%s).\n' "$([[ -n "$unpack" ]] && echo unpacked || echo mounted)"
done
