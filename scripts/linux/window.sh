#!/usr/bin/env bash
# Starts a program on a display of its own and waits for its window.
#   bash window.sh <window title regex> <program> [arguments]
set -euo pipefail
stage=$(mktemp -d)
# The app can still be saving a file while it ends.
trap 'rm -rf -- "$stage" 2>/dev/null || { sleep 3; rm -rf -- "$stage"; }' EXIT
mkdir -m 700 "$stage/runtime"
# A number of its own, because a display from the check before can still be going away and take this one with it.
# Without -noreset the display starts over whenever xdotool was its only visitor, and refuses the app at that moment.
env -u WAYLAND_DISPLAY HOME="$stage" XDG_RUNTIME_DIR="$stage/runtime" LIBGL_ALWAYS_SOFTWARE=1 \
    xvfb-run -a -n $((100 + RANDOM)) -s '-screen 0 1280x1024x24 -noreset' bash -se -- "$@" <<'LAUNCH'
title=$1
shift
"$@" &
app=$!
trap 'kill "$app" 2>/dev/null || true; wait "$app" 2>/dev/null || true' EXIT
for ((attempt = 0; attempt < 120; attempt++)); do
    kill -0 "$app"
    # The display is private to this check, so any window with the title belongs to the program.
    if xdotool search --onlyvisible --name "$title" >/dev/null 2>&1; then exit 0; fi
    sleep 0.25
done
echo 'The program did not display a window.' >&2
exit 1
LAUNCH
