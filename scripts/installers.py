#!/usr/bin/env python3
"""Builds, checks and publishes the installers of a private app. installers.yml runs it in the app's checkout.

    installers.py plan             what there is to build, as GitHub outputs
    installers.py draft            a draft release for this version (PUBLISH=true)
    installers.py build <system>   the app's own commands, and whether they made every file
    installers.py attach <system>  puts those files on the draft
    installers.py publish          the checksums, when every file is there, and the release itself

packaging/app.toml says what to build. README.md lists the settings.
"""

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tomllib
from pathlib import Path

NAMES = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}
NUMBER = r"(?:0|[1-9][0-9]*)"
IDENTIFIER = rf"(?:{NUMBER}|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
PREVIEW = re.compile(rf"{NUMBER}\.{NUMBER}\.{NUMBER}-{IDENTIFIER}(?:\.{IDENTIFIER})*(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?")


def settings(root=Path()):
    """packaging/app.toml, with the version filled in."""
    app = tomllib.loads((root / "packaging/app.toml").read_text(encoding="utf-8"))
    needed, systems = {"name": str, "checksums": str}, {name: app[name] for name in NAMES if name in app}
    if wrong := sorted(app.keys() - needed.keys() - NAMES.keys()):
        raise ValueError(f"packaging/app.toml has unknown settings: {', '.join(wrong)}")
    if wrong := [key for key, kind in needed.items() if not isinstance(app.get(key), kind)] or not systems:
        raise ValueError(f"packaging/app.toml needs {'a system' if wrong is True else ', '.join(wrong)}")
    version = json.loads((root / "package.json").read_text(encoding="utf-8"))["version"]
    for name, system in systems.items():
        if system.keys() != {"run", "files"} or not all(isinstance(value, list) and value for value in system.values()):
            raise ValueError(f"[{name}] in packaging/app.toml needs the lists run and files, and nothing else")
        system["files"] = [file.replace("{version}", version) for file in system["files"]]
    return {"name": app["name"], "checksums": app["checksums"], "version": version, "systems": systems}


def gh(*words):
    return subprocess.run(["gh", *words], check=True, text=True, stdout=subprocess.PIPE).stdout


def plan(app):
    """Linux machines also build for Windows. A Mac builds only when the app has one of ours."""
    runners = {"linux": os.environ["LINUX"], "windows": os.environ["LINUX"], "macos": os.environ["MAC"]}
    if os.environ["PUBLISH"] == "true":
        if os.environ["GITHUB_REF"] != "refs/heads/dev":
            raise ValueError("Publish a preview from dev")
        if not PREVIEW.fullmatch(app["version"]):
            raise ValueError(f"{app['version']} is not a preview version")
    left_out = [NAMES[system] for system in app["systems"] if not runners[system]]
    if left_out:
        print(f"::notice::{', '.join(left_out)} is left out, because no machine is set for it", file=sys.stderr)
    builds = [{"system": system, "name": NAMES[system], "runner": runners[system]}
              for system in app["systems"] if runners[system]]
    if not builds:
        raise ValueError("No machine is set for any requested system")
    return f"builds={json.dumps(builds)}\n"


def notes(app, root=Path()):
    """The changelog's section for this version."""
    text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    found = re.search(rf"^## \[{re.escape(app['version'])}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.M | re.S)
    if not found or not found[1].strip():
        raise ValueError(f"CHANGELOG.md has no section for {app['version']}")
    return found[1].strip() + "\n"


def draft(app):
    """A draft that a run before this one left is used again, for the commit of this run."""
    tag, text = f"v{app['version']}", notes(app)
    known = json.loads(gh("release", "list", "--limit", "100", "--json", "tagName,isDraft"))
    state = {release["tagName"]: release["isDraft"] for release in known}.get(tag)
    if state is False:
        raise ValueError(f"{tag} is already published. Raise the version first")
    gh("release", "edit" if state else "create", tag, "--draft", "--prerelease", "--target", os.environ["GITHUB_SHA"],
       "--title", f"{app['name']} {app['version']}", "--notes", text)


def paths(app, system):
    """The files of one system, wherever the app's own build put them."""
    folder = Path(os.environ["FILES"])
    found = [folder / name for name in app["systems"][system]["files"]]
    if missing := [path.name for path in found if not path.is_file() or not path.stat().st_size]:
        raise ValueError(f"The build did not make {', '.join(missing)}")
    return found


def build(app, system):
    for command in app["systems"][system]["run"]:
        print("+", command, flush=True)
        subprocess.run(shlex.split(command), check=True)
    paths(app, system)


def assets(app):
    found = json.loads(gh("release", "view", f"v{app['version']}", "--json", "assets"))["assets"]
    return {asset["name"]: asset["digest"].removeprefix("sha256:") for asset in found}


def attach(app, system):
    files = paths(app, system)
    gh("release", "upload", f"v{app['version']}", *map(str, files), "--clobber")
    there = assets(app)
    for path in files:
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != there.get(path.name):
                raise ValueError(f"{path.name} arrived damaged")


def publish(app):
    """GitHub hashed every file when it arrived, and attach compared that, so nothing is downloaded here."""
    there = assets(app)
    there.pop(app["checksums"], None)
    wanted = {name for job in json.loads(os.environ["BUILDS"]) for name in app["systems"][job["system"]]["files"]}
    if there.keys() != wanted:
        raise ValueError(f"The draft must have {', '.join(sorted(wanted))}, and has {', '.join(sorted(there)) or 'nothing'}")
    sums = Path(app["checksums"])
    sums.write_text("".join(f"{there[name]}  {name}\n" for name in sorted(there)), encoding="ascii")
    gh("release", "upload", f"v{app['version']}", str(sums), "--clobber")
    gh("release", "edit", f"v{app['version']}", "--draft=false", "--prerelease", "--latest=false")


def main():
    commands = {("plan", 0): plan, ("draft", 0): draft, ("build", 1): build, ("attach", 1): attach, ("publish", 0): publish}
    command, *rest = sys.argv[1:] or [""]
    if (command, len(rest)) not in commands or not set(rest) <= NAMES.keys():
        sys.exit(__doc__)
    try:
        print(commands[command, len(rest)](settings(), *rest) or "", end="")
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f"::error::{error}")


if __name__ == "__main__":
    main()
