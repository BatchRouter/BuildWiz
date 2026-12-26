"""Checks an archive with commands, and install scripts that take a version tag and put the commands in place.

app.py runs it for an app with test.desktop-command. The install scripts get this build's files in
place of a download, and folders of their own.
"""

import hashlib
import os
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

import app as setup
import files

CURL = """#!/bin/sh
set -eu
while [ "$1" != --output ]; do shift; done
shift
case "$2" in
    "$TEST_WEB/"*) cp "$TEST_FILES/${2##*/}" "$1" ;;
    *) exit 2 ;;
esac
"""
# Fails once for one program, as a full disk would.
MOVE = """#!/bin/sh
for last do :; done
if [ "$last" = "${TEST_LOCKED:-}" ] && mkdir "$TEST_FILES/moved" 2>/dev/null; then exit 1; fi
exec "$TEST_MOVE" "$@"
"""
WINDOWS = r"""
$ErrorActionPreference = 'Stop'
function curl.exe {
    $location = $args[-1]
    if (!$location.StartsWith($env:TEST_WEB + '/')) { throw "Unexpected address $location" }
    Copy-Item -LiteralPath (Join-Path $env:TEST_FILES ([uri] $location).Segments[-1]) -Destination $args[-2]
    $global:LASTEXITCODE = 0
}
$testMore = @{}
if ((Get-Command $env:TEST_SCRIPT).Parameters.ContainsKey('NoPath')) { $testMore.NoPath = $true }
$testLock = if ($env:TEST_LOCKED) { [IO.File]::Open($env:TEST_LOCKED, 'Open', 'Read', 'Read') }
try { & $env:TEST_SCRIPT $env:TEST_TAG @testMore } finally { if ($testLock) { $testLock.Dispose() } }
$testLink = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\$env:APP_NAME.lnk"
if (!(Test-Path -LiteralPath $testLink -PathType Leaf)) { throw 'The Start menu shortcut is missing.' }
$testLink = (New-Object -ComObject WScript.Shell).CreateShortcut($testLink)
if ("$($testLink.TargetPath) $($testLink.Arguments)" -cne $env:TEST_SHORTCUT) {
    throw "The Start menu opens $($testLink.TargetPath) $($testLink.Arguments)."
}
"""


def fits(program, target):
    """The program is for this system and processor."""
    arm = target.startswith("aarch64-")
    if "-windows-" in target:
        offset = struct.unpack_from("<I", program, 60)[0] if program.startswith(b"MZ") and len(program) > 64 else 0
        return program[offset:offset + 6] == b"PE\0\0" + (b"\x64\xaa" if arm else b"\x64\x86")
    if "-linux-" in target:
        return program.startswith(b"\x7fELF\x02\x01") and program[18:20] == (b"\xb7\x00" if arm else b"\x3e\x00")
    return program.startswith(struct.pack("<II", 0xFEEDFACF, 0x0100000C if arm else 0x01000007))


def content(path, programs, target, bundle=None):
    """What is in the archive: the programs and their documents, without folders or in an .app."""
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            found = {entry.filename: archive.read(entry) for entry in archive.infolist()}
    else:
        with tarfile.open(path) as archive:
            entries = [entry for entry in archive.getmembers() if not (bundle and entry.isdir())]
            if any(not entry.isfile() for entry in entries):
                raise ValueError(f"{path.name} can only have files")
            if any(stat.S_IMODE(entry.mode) != 0o755 for entry in entries if entry.name.split("/")[-1] in programs):
                raise ValueError(f"A program in {path.name} cannot run")
            found = {entry.name: archive.extractfile(entry).read() for entry in entries}
    if bundle:  # macos/test.sh checks the rest of the .app.
        inside = {name.removeprefix(f"{bundle}/Contents/"): body for name, body in found.items()}
        found = {name.split("/")[1]: body for name, body in inside.items() if name.startswith(("MacOS/", "Resources/"))}
    if missing := {*programs, "LICENSE", "THIRD-PARTY-NOTICES.txt"} - found.keys():
        raise ValueError(f"{path.name} does not have {', '.join(sorted(missing))}")
    if wrong := sorted(name for name, body in found.items() if "/" in name or "\\" in name or not body):
        raise ValueError(f"{path.name} has a folder or an empty file: {', '.join(wrong)}")
    if wrong := sorted(name for name in programs if not fits(found[name], target)):
        raise ValueError(f"{', '.join(wrong)} in {path.name} is not for {target}")
    return found


def install(app, system, work, inside):
    """Runs the install script for a new copy, an update, updates that fail and a damaged download."""
    kind, name = system.split("-")[0], setup.archive(app, system)
    ending = ".exe" if kind == "windows" else ""
    first, *more = app["test.desktop-command"].split()
    web, archive = work / "web files", work / "web files" / name
    web.mkdir()
    shutil.copyfile(Path("dist", name), archive)
    (web / setup.checksums(app)).write_text(f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {name}\n", newline="\n")
    tag = f"v{setup.version()}"
    place = work / "local data" / app["name"] if kind == "windows" else work / "user bin"
    env = os.environ | {"TEST_WEB": f"{setup.repository()}/releases/download/{tag}", "TEST_FILES": str(web)}
    if kind == "windows":
        script = work / "install.ps1"
        script.write_text(WINDOWS, encoding="ascii")
        env |= {"LOCALAPPDATA": str(place.parent), "APPDATA": str(work / "roaming data"), "USERPROFILE": str(work),
                "TEMP": str(work), "TMP": str(work), "TEST_SCRIPT": str(files.script("install.ps1")), "TEST_TAG": tag,
                "TEST_SHORTCUT": " ".join([str(place / f"{first}.exe"), *more])}
        command = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    else:
        for tool, text in ("curl", CURL), ("mv", MOVE):
            (work / tool).write_text(text, encoding="ascii")
            (work / tool).chmod(0o755)
        env |= {"PATH": f"{work}{os.pathsep}{env['PATH']}", "XDG_BIN_HOME": str(place), "HOME": str(work),
                "TEST_MOVE": shutil.which("mv")}
        env.pop("XDG_DATA_HOME", None)
        command = ["sh", str(files.script("install.sh")), tag]
    commands = {f"{program}{ending}": inside[f"{program}{ending}"] for program in setup.programs(app, kind)
                if program != app.get("window")}

    def holds(wanted, moment):
        for program, body in wanted.items():
            if (place / program).read_bytes() != body:
                raise ValueError(f"{program} is not right after {moment}")

    for moment in "the install", "an update":
        subprocess.run(command, env=env, check=True, timeout=300)
        holds(commands, moment)
        if moment == "an update":
            break
        for program in commands:
            (place / program).write_bytes(f"#!/bin/sh\necho '{program} 0.0.0'\n".encode())
    if kind != "windows" and Path("packaging/check-install.sh").is_file():
        subprocess.run(["bash", "packaging/check-install.sh", place / first, work], check=True, timeout=120)
    if kind == "linux":
        subprocess.run(["bash", setup.HERE / "linux/window.sh", f"^{app['name']}$", place / first, *more], check=True, timeout=120)

    # Stands for the earlier version. An install script replaces only programs that say they are this app's.
    old = {program: f"#!/bin/sh\necho '{program} 0.0.0'\n".encode() for program in commands}
    for program, body in old.items():
        (place / program).write_bytes(body)
    for program in commands if kind in app.get("test.install-restores", []) else []:
        shutil.rmtree(web / "moved", ignore_errors=True)
        failed = subprocess.run(command, env=env | {"TEST_LOCKED": str(place / program)}, capture_output=True, timeout=300)
        if failed.returncode == 0:
            raise ValueError(f"The install script did not notice that it could not replace {program}")
        holds(old, f"an update that could not replace {program}")
    archive.write_bytes(b"damaged")
    failed = subprocess.run(command, env=env, capture_output=True, text=True, timeout=300)
    if failed.returncode == 0 or f"Checksum mismatch for {name}" not in failed.stderr:
        raise ValueError(f"The install script did not refuse a damaged download: {failed.stderr}")
    holds(old, "a damaged download")


def main(system):
    app, target = setup.settings(), setup.SYSTEMS[system][1]
    ending = ".exe" if system.startswith("windows") else ""
    programs = {f"{program}{ending}" for program in setup.programs(app, system.split("-")[0])}
    bundle = f"{app['name']}.app" if system.startswith("macos") and not setup.flat(app) else None
    inside = content(Path("dist", setup.archive(app, system)), programs, target, bundle)
    if inside["LICENSE"].replace(b"\r\n", b"\n") != Path("LICENSE").read_bytes().replace(b"\r\n", b"\n"):
        raise ValueError("The archive has another license than the repository")
    # Windows writes the long form of a path in a shortcut, and RUNNER~1 is a short one.
    with tempfile.TemporaryDirectory(prefix="buildwiz-", ignore_cleanup_errors=True) as place:
        work = Path(place).resolve()
        for program in programs:
            (work / program).write_bytes(inside[program])
            (work / program).chmod(0o755)
        first, *more = app["test.desktop-command"].split()
        for words in [[program, "--help"] for program in programs] + [[first + ending, *more, "--help"]]:
            subprocess.run([str(work / words[0]), *words[1:]], stdout=subprocess.DEVNULL, check=True, timeout=60)
        install(app, system, work, inside)
    print(f"The commands and the install script passed on {system}.")


if __name__ == "__main__":
    main(*sys.argv[1:])
