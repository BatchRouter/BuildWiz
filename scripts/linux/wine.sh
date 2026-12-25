#!/usr/bin/env bash
# Installs Wine where it is missing. A Windows setup program is 32-bit, and building one runs it
# once to make the uninstaller. Use it on Linux runners that are containers, so this reaches no other job.
set -euo pipefail
if command -v wine >/dev/null && command -v xvfb-run >/dev/null; then exit 0; fi
sudo dpkg --add-architecture i386
for try in 1 2 3; do
    if sudo apt-get update -qq && sudo apt-get install -y --no-install-recommends wine wine32:i386 wine64 xvfb xauth; then exit 0; fi
    echo "::warning::apt-get failed (try $try of 3)"
    sleep $((try * 15))
done
exit 1
