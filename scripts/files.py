#!/usr/bin/env python3
"""Finish a release: add the install scripts, SHA256SUMS and the .ewz, and check that nothing is
missing or too much. `app.py finish` runs it in the app's checkout, with all files in dist.
"""

import hashlib
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import app as setup
import ewz

LIST = "SHA256SUMS"
SCRIPTS = ("install.sh", "install.ps1")


def problems(app, version, dist, root):
    """What is missing from the release or its documents, and what is too much."""
    found = {path.name for path in dist.iterdir()}
    wanted = setup.files(app) | {*SCRIPTS, LIST, f"{app['name']}-Setup.ewz"}
    wrong = [f"{name} is missing" for name in sorted(wanted - found)]
    wrong += [f"{name} does not belong here" for name in sorted(found - wanted)]
    wrong += [f"{name} is empty" for name in sorted(wanted & found) if not (dist / name).stat().st_size]
    for guide in ("README.md", f"docs/releases/{version}.md"):
        path = root / guide
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        # Update tools find the .zsync files by themselves.
        names = {name for name in wanted if not name.endswith(".zsync")}
        wrong += [f"{guide} has no link to {name}" for name in sorted(names) if f"/{name})" not in text and f"/{name} " not in text]
    return wrong


def main():
    app, version, dist, root = setup.settings(), os.environ["APP_VERSION"], Path("dist").resolve(), Path.cwd()
    for name in SCRIPTS:
        shutil.copyfile(next(path for path in (root / name, root / "scripts" / name) if path.is_file()), dist / name)
    ewz.make(app, version, dist)
    sums = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in dist.iterdir()}
    (dist / LIST).write_text("".join(f"{sums[name]}  {name}\n" for name in sorted(sums)), encoding="ascii")
    if wrong := problems(app, version, dist, root):
        sys.exit("\n".join(wrong))
    print(f"{len(sums) + 1} files of {app['name']} {version} are complete.")


if __name__ == "__main__":
    main()
