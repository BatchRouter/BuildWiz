#!/usr/bin/env python3
"""Hands files from your own Macs to the public build of an app.

    own_macs.py start <repository> <system>...   says which files are coming
    own_macs.py send <repository> <system>       gives the files in dist, or says that there are none
    own_macs.py fetch <repository>               waits for those files, and names what GitHub's Macs have to do

A public repository never reaches your Macs, because anyone can open a pull request there. A private
one builds the same source and leaves the files in <repository>, on a release named after the app and
the source tree. `start` and `send` run there, on Linux, with a token for that repository alone.
`fetch` runs in the public build and only reads. Without files in time, GitHub's Macs do the work.

Run each in the app's checkout. A system is macos-intel, macos-apple-silicon or macos-universal.
"""

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import app as setup

# The private repository looks for work every 10 minutes, and then a build takes about 10.
PICKED_UP = 15 * 60
FINISHED = 50 * 60


def gh(*words, **more):
    return subprocess.run(["gh", *words], check=True, text=True, stdout=subprocess.PIPE, **more).stdout


def tag(app):
    tree = subprocess.run(["git", "rev-parse", "HEAD^{tree}"], check=True, capture_output=True, text=True).stdout.strip()
    return f"{app['name']}-{tree}"


def names(app, system):
    """The files of a release that come from one kind of Mac."""
    archive = "" if system == "macos-universal" else setup.archive(app, system)
    return sorted(name for name in setup.files(app) if name == archive or name.startswith(f"{app['name'].lower()}-{system}."))


def systems(app):
    """What a Mac makes for this app."""
    return [name for name in app["systems"] if name.startswith("macos")] + ["macos-universal"] * setup.universal(app)


def release(repository, name):
    """The systems that were promised and the files that are there, or nothing yet."""
    answer = subprocess.run(["gh", "api", f"repos/{repository}/releases/tags/{name}"], capture_output=True, text=True)
    if answer.returncode:
        if "HTTP 404" in answer.stderr:
            return None
        raise subprocess.CalledProcessError(answer.returncode, answer.args, stderr=answer.stderr)
    found = json.loads(answer.stdout)
    return (found["body"] or "").split(), {asset["name"]: asset["digest"] for asset in found["assets"]
                                           if asset["state"] == "uploaded"}


def start(app, repository, *promised):
    if wrong := set(promised) - set(systems(app)):
        raise ValueError(f"{app['name']} has no files for {', '.join(sorted(wrong))}")
    if release(repository, tag(app)):
        return  # A run before this one stopped half way. The files go in the same place.
    gh("release", "create", tag(app), "--repo", repository, "--prerelease", "--latest=false",
       "--title", f"{app['name']} Mac files", "--notes", " ".join(promised))


def send(app, repository, system):
    paths = [Path("dist") / name for name in names(app, system)]
    if not all(path.is_file() for path in paths):
        paths = [Path(f"{system}.failed")]
        paths[0].write_text("The build or a test failed.\n", encoding="utf-8")
    gh("release", "upload", tag(app), *map(str, paths), "--repo", repository, "--clobber")


def wait(app, look, now=time.monotonic, sleep=time.sleep):
    """The systems whose files are all there, each with their hashes. Stops when no other one can still come."""
    wanted, name, began = systems(app), tag(app), now()
    while True:
        there = look(name)
        promised, files = there or (wanted, {})
        ready = {system: {name: files[name] for name in names(app, system)} for system in wanted
                 if files.keys() >= set(names(app, system))}
        coming = [system for system in wanted if system in promised and system not in ready and f"{system}.failed" not in files]
        if not coming or now() - began > (FINISHED if there else PICKED_UP):
            return ready
        sleep(30)


def fetch(app, repository):
    """Downloads what is ready to dist and writes the jobs that are left for GitHub's Macs."""
    ready = wait(app, lambda name: release(repository, name))
    for name, digest in [pair for found in ready.values() for pair in found.items()]:
        gh("release", "download", tag(app), "--repo", repository, "--pattern", name, "--dir", "dist", "--clobber")
        if "sha256:" + hashlib.sha256((Path("dist") / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name} is damaged")
    tests, builds = setup.jobs(app)
    outputs = {
        "ready": json.dumps(sorted(ready)),
        # Your own Macs run the tests before they build. Only an Apple silicon one is as new as GitHub's test machine.
        "test": json.dumps([] if "macos-apple-silicon" in ready else tests["macos"]),
        "build": json.dumps([job for job in builds["macos"] if f"macos-{job['kind']}" not in ready]),
        "universal": json.dumps(setup.universal(app) and "macos-universal" not in ready),
    }
    return "".join(f"{key}={value}\n" for key, value in outputs.items())


def main():
    commands = {"start": start, "send": send, "fetch": fetch}
    if len(sys.argv) < 3 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    try:
        print(commands[sys.argv[1]](setup.settings(), *sys.argv[2:]) or "", end="")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"::error::{error}\n{getattr(error, 'stderr', None) or ''}")


if __name__ == "__main__":
    main()
