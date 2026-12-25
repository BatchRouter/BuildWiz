"""Makes the .ewz package with ExeWiz's own `ewiz pack`, from the archives of a release."""

import hashlib
import json
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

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


def recipe(app, version, dist, work):
    """What ewiz pack reads: one folder and one program for each system."""
    slug, sources = app["name"].lower(), []
    for system in sorted(app["systems"], key=TARGETS.get):
        target, windows = TARGETS[system], system.startswith("windows")
        unpack(dist / f"{slug}-{system}{'.zip' if windows else '.tar.gz'}", work / target)
        entry = f"{app['name']}.app" if system.startswith("macos") else slug + ".exe" * windows
        if entry.endswith(".exe"):
            (work / target / entry).chmod(0o755)
        sources.append({"target": target, "root": target, "entry": entry})
    return {"id": app["id"].lower(), "name": app["name"], "version": version, "mode": "install", "sources": sources}


def make(app, version, dist):
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        (work / "recipe.json").write_text(json.dumps(recipe(app, version, dist, work)), encoding="utf-8")
        some = ["--platform-specific"] if set(app["systems"]) != set(TARGETS) else []
        subprocess.run([exewiz(work), "pack", work / "recipe.json", "--output", dist / f"{app['name']}-Setup.ewz", "--test", *some], check=True)
