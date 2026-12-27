#!/usr/bin/env python3
"""Finish a release: add the install scripts, the checksums and the .ewz, and check that nothing is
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
import installs
import mcpb



def script(name, root=setup.ROOT):
    """An install script of the app: its own one, or the one made from the templates."""
    return installs.script(setup.settings(root), name, root)


def problems(app, version, dist, root):
    """What is missing from the release or its documents, and what is too much."""
    found = {path.name for path in dist.iterdir()}
    wanted = setup.files(app) | setup.scripts(app) | {setup.checksums(app)}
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
    for name in setup.scripts(app):
        shutil.copyfile(script(name, root), dist / name)
    if app.get("mcpb"):
        mcpb.make(app, version, dist)
    if not setup.left_out(app, ".ewz"):
        ewz.make(app, version, dist)
    for path in list(dist.iterdir()):
        if setup.left_out(app, path.name):
            path.unlink()
    sums = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in dist.iterdir()}
    (dist / setup.checksums(app)).write_text("".join(f"{sums[name]}  {name}\n" for name in sorted(sums)), encoding="ascii")
    if wrong := problems(app, version, dist, root):
        sys.exit("\n".join(wrong))
    print(f"{len(sums) + 1} files of {app['name']} {version} are complete.")


if __name__ == "__main__":
    main()
