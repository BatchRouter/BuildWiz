"""Makes the .ewz package with ExeWiz's own `ewiz pack`, from the archives of a release."""

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

import app as setup

# https://github.com/BatchRouter/ExeWiz/releases. Raise both together.
EXEWIZ = "0.5.1"
DIGEST = "d89ccaf3c4ce8f83b382f46fc315fcf27bf950ad2a00bf07ad5f885f22b5f989"
# ExeWiz's names for the systems of app.py.
TARGETS = {"linux-x64": "linux-x64", "linux-arm64": "linux-arm64", "macos-apple-silicon": "macos-arm64",
           "macos-intel": "macos-x64", "windows-x64": "windows-x64", "windows-arm64": "windows-arm64"}


def unpack(archive, folder):
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as file:
            file.extractall(folder)
    else:
        with tarfile.open(archive) as file:
            file.extractall(folder, filter="data")


def exewiz(folder):
    """The pinned ExeWiz for the Linux machine that finishes a release."""
    archive = folder / "exewiz.tar.gz"
    subprocess.run(["curl", "--proto", "=https", "--retry", "4", "-fLsS", "-o", archive,
                    f"https://github.com/BatchRouter/ExeWiz/releases/download/v{EXEWIZ}/ExeWiz-{EXEWIZ}-linux-x64.tar.gz"], check=True)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("The download of ExeWiz is damaged")
    unpack(archive, folder / "exewiz")
    return folder / "exewiz/ewiz"


def add_commands(app, version, folder, system):
    """ExeWiz looks for ewz-cli when someone uses a package in a terminal, and opens only an .app on a Mac."""
    ending, contents = ".exe" * system.startswith("windows"), folder / f"{app['name']}.app/Contents"
    files = list(folder.iterdir())
    programs = contents / "MacOS" if system.startswith("macos") and not setup.flat(app) else folder
    shutil.copy(programs / (app["commands"][0] + ending), folder / f"ewz-cli{ending}")
    if system.startswith("macos") and setup.flat(app):
        for name in ("MacOS", "Resources"):
            (contents / name).mkdir(parents=True)
        inside = {*setup.programs(app, "macos"), *setup.aliases(app, "macos")}
        for file in files:
            file.rename(contents / ("MacOS" if file.name in inside else "Resources") / file.name)
        icon = f"{app['name'].lower()}.icns"
        shutil.copy(setup.ROOT / "assets" / icon, contents / "Resources" / icon)
        text = (setup.HERE / "macos/Info.plist").read_text(encoding="utf-8")
        for key, value in {"VERSION": version, "NAME": app["name"], "SLUG": app["name"].lower(), "ID": app["id"],
                           "WINDOW": setup.window(app), "MINIMUM": os.environ["MACOSX_DEPLOYMENT_TARGET"]}.items():
            text = text.replace(f"@{key}@", value)
        (contents / "Info.plist").write_text(text, encoding="utf-8")


def recipe(app, version, dist, work):
    """What ewiz pack reads: one folder and one program for each system that has an archive."""
    sources = []
    for system in sorted(app["systems"], key=TARGETS.get):
        # An app with packaging of its own can leave out the archive of a system and not make it either.
        if setup.left_out(app, setup.archive(app, system)) and not (dist / setup.archive(app, system)).exists():
            continue
        target, windows = TARGETS[system], system.startswith("windows")
        unpack(dist / setup.archive(app, system), work / target)
        # A package cannot have links, so an older name of a program becomes a copy.
        for link in [path for path in (work / target).rglob("*") if path.is_symlink()]:
            program = link.resolve()
            link.unlink()
            shutil.copy(program, link)
        if windows:
            for program in (work / target).glob("*.exe"):
                program.chmod(0o755)
        if app.get("commands"):
            add_commands(app, version, work / target, system)
        entry = f"{app['name']}.app" if system.startswith("macos") else setup.window(app) + ".exe" * windows
        if windows:
            entry = app.get("windows.program", entry)
            if name := app.get("windows.ewz-program"):
                (work / target / entry).rename(work / target / name)
                entry = name
        sources.append({"target": target, "root": target, "entry": entry})
    return {"id": app.get("ewz-id", app["id"].lower()), "name": app["name"], "version": version, "mode": "install", "sources": sources}


def make(app, version, dist):
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        contents = recipe(app, version, dist, work)
        (work / "recipe.json").write_text(json.dumps(contents), encoding="utf-8")
        some = ["--platform-specific"] if len(contents["sources"]) < len(TARGETS) else []
        subprocess.run([exewiz(work), "pack", work / "recipe.json", "--output", dist / f"{app['name']}-Setup.ewz", "--test", *some], check=True)
