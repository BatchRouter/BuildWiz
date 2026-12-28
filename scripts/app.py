#!/usr/bin/env python3
"""Tests, builds, packs and checks one Rust desktop app. Run it in the app's own checkout.

    app.py plan                    what the workflow has to run, as GitHub outputs
    app.py downloads [latest]      the table with every file, with links to this release or to the newest one
    app.py test                    formatting, lints, tests and the app's own checks
    app.py build <system> <kind>   the program and its documents
    app.py pack <system> <kind>    the files people download, in dist
    app.py check <system> <kind>   opens, installs and removes those files
    app.py all <system> <kind>     build, pack and check, for a Mac outside GitHub
    app.py finish                  the .ewz package and SHA256SUMS
    app.py scripts <folder>        install.sh and install.ps1 in that folder, for the app's website

Everything an app decides itself is in its packaging/app.toml. README.md lists the settings.
"""

import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path, PureWindowsPath

HERE = Path(__file__).resolve().parent
ROOT = Path.cwd()
# Raise it here, so the same source gives the same program until an app takes a new setup version.
RUST = "1.101.0"
# The oldest systems that still get updates, so the programs run on newer ones.
SYSTEMS = {
    "linux-x64": ("ubuntu-22.04", "x86_64-unknown-linux-gnu"),
    "linux-arm64": ("ubuntu-22.04-arm", "aarch64-unknown-linux-gnu"),
    "macos-apple-silicon": ("macos-15", "aarch64-apple-darwin"),
    "macos-intel": ("macos-15-intel", "x86_64-apple-darwin"),
    "windows-x64": ("windows-2022", "x86_64-pc-windows-msvc"),
    "windows-arm64": ("windows-11-arm", "aarch64-pc-windows-msvc"),
}
# The tests run on the newest ones.
NEWEST = {"linux": ("Linux", "ubuntu-24.04"), "windows": ("Windows", "windows-latest"), "macos": ("macOS", "macos-latest")}
LINUX_BUILD = """build-essential pkg-config libxkbcommon-dev libwayland-dev libx11-dev libxcursor-dev libxi-dev
    libxrandr-dev libgl1-mesa-dev libegl1-mesa-dev""".split()
LINUX_PACK = """libgl1-mesa-dri libxkbcommon-x11-0 rpm squashfs-tools zsync fuse3 desktop-file-utils xvfb xauth
    xdotool python3-gi""".split()
# Setting: (type, needed, or the kind of system that needs it). A name that is not here is a typing mistake.
SETTINGS = {
    "name": (str, True), "id": (str, True), "publisher": (str, True), "publisher-url": (str, False),
    "summary": (str, True), "description": (str, True), "systems": (list, False), "git-libraries": (list, False),
    "commands": (list, False), "window": (str, False), "archives": (str, False), "preview": (bool, False),
    "appimages": (str, False), "mcpb": (str, False), "leave-out": (list, False), "ewz-id": (str, False),
    "checksums": (str, False), "release-key": (str, False), "aliases": (dict, False),
    "macos.app-in-archive": (bool, False), "macos.each-processor": (list, False),
    "linux.comment": (str, False), "linux.categories": (str, "linux"), "linux.section": (str, False),
    "linux.needs": (list, False), "linux.build": (list, False), "linux.commands": (list, False),
    "linux.features": (list, False), "linux.replaces": (list, False), "linux.ubuntu": (str, False),
    "windows.id": (str, "windows"), "windows.after-install": (str, False), "windows.after-install-text": (str, False),
    "windows.archives": (str, False), "windows.program": (str, False), "windows.ewz-program": (str, False), "windows.registry-key": (str, False), "windows.shortcut-id": (str, False),
    "test.linux": (list, False), "test.windows": (list, False), "test.macos": (list, False), "test.also": (list, False),
    "test.install": (list, False), "test.files": (list, False), "test.installer-uses-network": (bool, False),
    "test.desktop-command": (str, False), "test.install-restores": (list, False),
    "own.linux": (list, False), "own.macos": (list, False), "own.windows": (list, False), "own.universal": (list, False),
    "own.files": (list, False), "more-jobs": (bool, False), "website": (list, False),
    "install.portable": (bool, False), "install.path": (bool, False), "install.menu-entry": (bool, False),
    "install.macos": (str, False), "install.optional": (list, False), "install.oldest": (str, False),
    "install.shortcut-minimized": (bool, False), "install.shortcut-in-home": (bool, False),
    "install.after": (str, False), "install.after-failed": (str, False), "install.website": (bool, False),
}


def settings(root=ROOT):
    """packaging/app.toml as one flat table, with every setting checked."""
    found = {}
    for key, value in tomllib.loads((root / "packaging/app.toml").read_text(encoding="utf-8")).items():
        table = isinstance(value, dict) and key not in SETTINGS
        found |= {f"{key}.{name}": inner for name, inner in value.items()} if table else {key: value}
    if wrong := sorted(found.keys() - SETTINGS.keys()):
        raise ValueError(f"packaging/app.toml has unknown settings: {', '.join(wrong)}")
    systems = found.setdefault("systems", list(SYSTEMS))
    for key, (kind, needed) in SETTINGS.items():
        if key not in found and (needed is True or needed and not own(found) and any(str(name).startswith(needed) for name in systems)):
            raise ValueError(f"packaging/app.toml needs {key}")
        if key in found and not isinstance(found[key], kind):
            raise ValueError(f"{key} in packaging/app.toml must be a {kind.__name__}")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", found["name"]):
        raise ValueError("name can have letters and digits only, because file names come from it")
    if not re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+){2,}", found["id"]):
        raise ValueError("id must look like com.example.App")
    if not re.fullmatch(r"[^<>\n]+ <[^<>\s]+@[^<>\s]+>", found["publisher"]):
        raise ValueError("publisher must look like Example <hello@example.com>")
    if "windows.id" in found and not re.fullmatch(r"[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}", found["windows.id"]):
        raise ValueError("windows.id must be a GUID in capitals, without braces")
    if unknown := set(systems) - SYSTEMS.keys():
        raise ValueError(f"unknown systems: {', '.join(sorted(unknown))}")
    if own(found):
        kinds = {system.split("-")[0] for system in systems} | ({"universal"} if universal(found) else set())
        if missing := sorted(kinds - {key.removeprefix("own.") for key in found if found[key]}):
            raise ValueError(f"packaging/app.toml needs own.{missing[0]}")
    older = found.get("aliases", {})
    if wrong := sorted(name for name, program in older.items() if name in programs(found, "linux") or program not in programs(found, "linux")):
        raise ValueError(f"aliases needs an older name and the program it stands for: {', '.join(wrong)}")
    for program in [*programs(found, "linux"), *older]:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", program):
            raise ValueError(f"{program} is not a program name in small letters")
    for key in "archives", "appimages", "windows.archives":
        if not re.fullmatch(r"([A-Za-z0-9._-]|\{version\})*\{(target|system)\}([A-Za-z0-9._-]|\{version\})*", found.get(key, "{target}")):
            raise ValueError(f"{key} must be a file name with {{target}} or {{system}} in it, and {{version}} when you want that")
    if not re.fullmatch(r"SHA256SUMS[A-Za-z0-9.]*", found.get("checksums", "SHA256SUMS")):
        raise ValueError("checksums must start with SHA256SUMS")
    if not re.fullmatch(r"[0-9a-f]{64}", found.get("release-key", "0" * 64)):
        raise ValueError("release-key must be the public key that sign.py new-key shows")
    if set(found.get("macos.each-processor", [])) - {".dmg", ".pkg"}:
        raise ValueError('macos.each-processor can have ".dmg" and ".pkg"')
    if found.get("linux.ubuntu", "22.04") not in ("22.04", "24.04"):
        raise ValueError('linux.ubuntu can be "22.04" or "24.04"')
    if set(found.get("test.also", [])) - NEWEST.keys():
        raise ValueError(f"test.also can have {', '.join(NEWEST)}")
    for path in found.get("website", []):
        # The same setting is consumed on Unix and Windows. A rooted
        # Windows path can have an anchor even without a drive letter.
        target = PureWindowsPath(path) if isinstance(path, str) else None
        if (target is None or target.anchor or not target.parts
                or any(part.casefold() in {"..", ".git", ".github", "packaging"} for part in target.parts)):
            raise ValueError(f"website can only have folders and files of the website, not {path}")
    for key in "windows.program", "windows.ewz-program":
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*\.exe", found.get(key, "a.exe")):
            raise ValueError(f"{key} must be the name of an .exe file")
    if found.get("test.desktop-command", window(found)).split()[0] not in programs(found):
        raise ValueError("test.desktop-command must start with one of the commands")
    # The rest goes into install scripts, so only plain words and text can be in it.
    if any(not re.fullmatch(r"[A-Za-z0-9._=-]+", word) for word in found.get("test.desktop-command", "").split()):
        raise ValueError("test.desktop-command can only have plain words")
    if found.get("install.macos", "dmg") not in ("dmg", "universal"):
        raise ValueError('install.macos can be "dmg" or "universal"')
    if set(found.get("install.optional", [])) - {*programs(found, "linux"), *programs(found, "windows"), *programs(found, "macos")}:
        raise ValueError("install.optional can only name commands of the app")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", found.get("install.oldest", "1.0.0")):
        raise ValueError("install.oldest must be a version like 1.2.3")
    if not re.fullmatch(r"--[a-z0-9][a-z0-9-]*", found.get("install.after", "--step")):
        raise ValueError("install.after must be one option, such as --get-helper")
    if not re.fullmatch(r"[A-Za-z0-9 .,:;!?()-]+", found.get("install.after-failed", "Text.")):
        raise ValueError("install.after-failed can only have letters, digits, spaces and . , : ; ! ? ( ) -")
    return found


def here():
    """The kind of system this runs on."""
    return {"Linux": "linux", "Darwin": "macos", "Windows": "windows"}[platform.system()]


def programs(app, kind=""):
    """Every program of an app on that kind of system. The first has the app's name, unless the app builds them itself."""
    return list(dict.fromkeys([*([] if own(app) else [app["name"].lower()]), *app.get("commands", []), *app.get(f"{kind}.commands", []), window(app)]))


def aliases(app, kind):
    """The older names of programs, and the program each one starts."""
    return {name: program for name, program in app.get("aliases", {}).items() if program in programs(app, kind)}


def window(app):
    """The program that opens the window."""
    return app.get("window", app["name"].lower())


def flat(app):
    """The macOS archives hold the programs themselves, so an install script can take them out."""
    return bool(app.get("commands")) and not app.get("macos.app-in-archive")


def file_name(app, kind, system):
    name = app.get(f"{system.split('-')[0]}.{kind}") or app.get(kind, f"{app['name'].lower()}-{system}")
    if "{version}" in name:
        name = name.replace("{version}", version())
    return name.replace("{target}", SYSTEMS[system][1]).replace("{system}", system)


def archive(app, system):
    """The portable archive for one system."""
    return file_name(app, "archives", system) + (".zip" if system.startswith("windows") else ".tar.gz")


def appimage(app, system):
    return file_name(app, "appimages", system) + ".AppImage"


def own(app):
    """Whether the app builds, packs and tests its files with scripts of its own."""
    return any(key.startswith("own.") for key in app)


def cargo(root=ROOT):
    """What Cargo.toml says about the app, or about all packages of a workspace."""
    whole = tomllib.loads((root / "Cargo.toml").read_text(encoding="utf-8"))
    mine = {key: value for key, value in whole.get("package", {}).items() if not isinstance(value, dict)}
    return whole.get("workspace", {}).get("package", {}) | mine


def repository(root=ROOT):
    """Where the releases are, from Cargo.toml."""
    address = cargo(root).get("repository", "").removesuffix("/").removesuffix(".git")
    if not re.fullmatch(r"https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+", address):
        raise ValueError("Cargo.toml needs repository, with the address on GitHub")
    return address


def version(root=ROOT):
    number = cargo(root)["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", number):
        raise ValueError(f"{number} is not a version like 1.2.3")
    if os.environ.get("GITHUB_REF_TYPE") == "tag" and os.environ["GITHUB_REF_NAME"] != f"v{number}":
        raise ValueError(f"The tag {os.environ['GITHUB_REF_NAME']} is not version {number}")
    return number


def environment(app, number):
    """What the scripts for each system read."""
    import installs  # It reads this module, so it comes in late.

    slug, kind = app["name"].lower(), here()
    return {
        "BUILDWIZ": str(HERE), "APP_ROOT": str(ROOT), "APP_NAME": app["name"], "APP_SLUG": slug, "APP_VERSION": number,
        "APP_PROGRAMS": " ".join(programs(app, kind)), "APP_WINDOW": window(app),
        "APP_ALIASES": " ".join(map("=".join, aliases(app, kind).items())),
        "APP_FEATURES": ",".join(app.get(f"{kind}.features", [])), "APP_CHECKSUMS": checksums(app),
        "APP_EACH_PROCESSOR": " ".join(app.get("macos.each-processor", [])),
        "APP_HAS_COMMANDS": "1" if app.get("commands") else "", "APP_HAS_FLAT_ARCHIVES": "1" if flat(app) else "",
        **{f"APP_APPIMAGE_{kind}": appimage(app, f"linux-{kind}") for kind in ("x64", "arm64")},
        **{f"APP_ARCHIVE_{system.replace('-', '_')}": archive(app, system) for system in SYSTEMS},
        "APP_ID": app["id"], "APP_REPOSITORY": repository(), "APP_LICENSE": cargo()["license"],
        "APP_MAINTAINER": app["publisher"], "APP_PUBLISHER": app["publisher"].split(" <")[0],
        "APP_PUBLISHER_URL": app.get("publisher-url", repository()),
        "APP_GIT_LIBRARIES": " ".join(app.get("git-libraries", [])),
        "APP_SUMMARY": app["summary"], "APP_DESCRIPTION": app["description"].strip(),
        "APP_COMMENT": app.get("linux.comment", app["summary"]), "APP_CATEGORIES": app.get("linux.categories", ""),
        "APP_SECTION": app.get("linux.section", "utils"),
        "APP_NEEDS": "".join(f"{name}, " for name in app.get("linux.needs", [])),
        "APP_REPLACES": " ".join(app.get("linux.replaces", [])),
        "APP_REGISTRY_KEY": app.get("windows.registry-key", app["name"]), "APP_SHORTCUT_ID": app.get("windows.shortcut-id", ""),
        "APP_GUID": app.get("windows.id", ""), "APP_AFTER_INSTALL": app.get("windows.after-install", ""),
        "APP_AFTER_INSTALL_TEXT": app.get("windows.after-install-text", ""),
        "APP_INSTALLER_USES_NETWORK": "1" if app.get("test.installer-uses-network") else "",
        "APP_HAS_INSTALL_TEST": "1" if app.get("test.install") or app.get("test.desktop-command") else "",
        # The install scripts that are checked: the app's own, or the ones made from the templates.
        **{f"APP_INSTALL_{name.split('.')[1].upper()}": str(installs.script(app, name, ROOT)) for name in scripts(app)},
        "MACOSX_DEPLOYMENT_TARGET": "11.0", "RUSTUP_TOOLCHAIN": RUST, "CARGO_TERM_COLOR": "always",
        "PYTHONDONTWRITEBYTECODE": "1",
        # The programs then bring the Visual C++ runtime along.
        **({"RUSTFLAGS": "-C target-feature=+crt-static"} if platform.system() == "Windows" else {}),
    }


def checksums(app):
    return app.get("checksums", "SHA256SUMS")


def scripts(app):
    """The install scripts for the systems of an app."""
    found = {"install.ps1" if system.startswith("windows") else "install.sh" for system in app["systems"]}
    return {name for name in found if not left_out(app, name)}


def files(app):
    """Every file of a release that this setup makes, without the install scripts and the checksums."""
    slug, found = app["name"].lower(), {f"{app['name']}-Setup.ewz"}
    for system in app["systems"]:
        endings = {"linux": (".deb", ".rpm"), "macos": app.get("macos.each-processor", ()), "windows": ("-setup.exe",)}[system.split("-")[0]]
        found |= {archive(app, system), *(f"{slug}-{system}{ending}" for ending in endings)}
        if system.startswith("linux"):
            found |= {appimage(app, system), appimage(app, system) + ".zsync"}
    if universal(app):
        found |= {f"{slug}-macos-universal.dmg", f"{slug}-macos-universal.pkg"}
    if app.get("mcpb"):
        found.add(f"{slug}-{version()}.mcpb")
    found |= set(app.get("own.files", []))
    for ending in app.get("leave-out", []):
        if not any(name.endswith(ending) for name in {*found, "install.sh", "install.ps1"}):
            raise ValueError(f"leave-out names {ending}, but no file ends with that")
    return {name for name in found if not left_out(app, name)}


def files_of(app, system):
    """The files that one machine makes. macos-universal is the step for every Mac."""
    slug, named = app["name"].lower(), set()
    if system != "macos-universal":
        named = {archive(app, system), appimage(app, system), appimage(app, system) + ".zsync"}
    return sorted(name for name in files(app) if name in named or name.startswith((f"{slug}-{system}.", f"{slug}-{system}-")))


def left_out(app, name):
    """An AppImage takes its .zsync along."""
    endings = tuple(app.get("leave-out", []))
    return name.endswith(endings) or name.removesuffix(".zsync").endswith(endings)


def universal(app):
    return {"macos-apple-silicon", "macos-intel"} <= set(app["systems"])


def run(*words, **more):
    print("+", shlex.join(map(str, words)), flush=True)
    subprocess.run(words, check=True, **more)


def bash(script, *words):
    run("bash", HERE / script, *words)


def powershell(script, *words):
    run("pwsh", "-NoProfile", "-File", HERE / script, *words)


def apt(*packages):
    run("sudo", "apt-get", "update", "-qq")
    run("sudo", "apt-get", "install", "-y", "--no-install-recommends", *packages)


def rust(*more):
    run("rustup", "toolchain", "install", RUST, "--profile", "minimal", *more)


def source(app):
    """The id of this source: git's id of the whole tree, or a hash over all files except the website."""
    def git(*words):
        return subprocess.run(["git", *words], check=True, capture_output=True, text=True).stdout

    if not app.get("website"):
        return git("rev-parse", "HEAD^{tree}").strip()
    # Each entry is "<mode> <type> <id>\t<path>".
    kept = [entry for entry in git("ls-tree", "-r", "-z", "--full-tree", "HEAD").split("\0") if entry]
    for path in app["website"]:
        rest = [entry for entry in kept if not Path(entry.split("\t", 1)[1]).is_relative_to(path)]
        if len(rest) == len(kept):
            raise ValueError(f"website names {path}, which has no file of its own")
        kept = rest
    return hashlib.sha256("\0".join(kept).encode()).hexdigest()


def without_website(app):
    """Deletes the website on a build machine, so a build that needs it fails instead of using an old one."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    for path in app.get("website", []):
        place = ROOT / path
        if place.is_dir():
            shutil.rmtree(place)
        else:
            place.unlink(missing_ok=True)


def passed_run(tree):
    """The run that passed with exactly this source, or nothing.

    A release pull request and its tag hold the same source as the change before them, so they take
    those files. A fork can upload a file with the same name, but not from a branch of ours. The whole
    run has to pass, because an app can check the files in more jobs of its own.
    """
    if os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch":
        return ""  # Started by hand: build it again.

    def ask(what):
        return json.loads(subprocess.run(["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/{what}"],
                                         check=True, capture_output=True, text=True).stdout)

    for artifact in ask(f"artifacts?name=release-{tree}&per_page=100")["artifacts"]:
        source = artifact["workflow_run"]
        if not artifact["expired"] and source["head_repository_id"] == source["repository_id"] \
                and ask(f"runs/{source['id']}")["conclusion"] == "success":
            return str(source["id"])
    return ""


def jobs(app):
    """The test and build jobs of an app, for each kind of system."""
    tests, builds = {kind: [] for kind in NEWEST}, {kind: [] for kind in NEWEST}
    for system in app["systems"]:
        kind, processor = system.split("-", 1)
        builds[kind].append({"system": kind, "kind": processor, "runner": SYSTEMS[system][0].replace("22.04", app.get("linux.ubuntu", "22.04"))})
    for kind, (name, runner) in NEWEST.items():
        if app.get(f"test.{kind}") if own(app) else builds[kind] or kind in app.get("test.also", []):
            tests[kind] = [{"name": name, "runner": runner}]
    return tests, builds


def plan(app):
    files(app)  # Finds mistakes in the version and the names before anything is built.
    preview = json.dumps(app.get("preview", False))
    tree = source(app)
    tests, builds = jobs(app)
    passed = passed_run(tree)
    if app.get("more-jobs") and not passed and os.environ.get("GITHUB_REF_TYPE") == "tag":
        raise ValueError("No run has passed with this source yet, and more jobs have to check its files before a release. "
                         "Run the checks of a pull request with it first, then start this again")
    outputs = {
        "test": json.dumps(tests["linux"] + tests["windows"]), "build": json.dumps(builds["linux"] + builds["windows"]),
        "mac-test": json.dumps(tests["macos"]), "mac-build": json.dumps(builds["macos"]),
        "universal": json.dumps(universal(app)), "tree": tree, "passed": passed,
        "preview": preview, "signed": json.dumps("release-key" in app),
    }
    return "".join(f"{key}={value}\n" for key, value in outputs.items())


def features():
    return ["--features", os.environ["APP_FEATURES"]] if os.environ["APP_FEATURES"] else []


def test(app):
    kind = here()
    if kind == "linux":
        apt(*LINUX_BUILD, *app.get("linux.build", []))
    rust("--component", "rustfmt", "--component", "clippy")
    if own(app):
        own_commands(app[f"test.{kind}"])
        return
    run("cargo", "fmt", "--all", "--", "--check")
    run("cargo", "clippy", "--locked", "--all-targets", *features(), "--", "-D", "warnings")
    run("cargo", "test", "--locked", *features())
    own_commands(app.get(f"test.{kind}", []), timeout=600)


def own_commands(commands, timeout=None, **values):
    """The app's own commands. A word such as {system} stands for what the machine works on."""
    for command in commands:
        words = [values.get(word.strip("{}"), word) if re.fullmatch(r"\{\w+\}", word) else word for word in shlex.split(command)]
        run(*([sys.executable] if words[0] == "python3" else words[:1]), *words[1:], timeout=timeout)


def built(system, kind):
    """The folder with the programs."""
    return ROOT / "target" / SYSTEMS[f"{system}-{kind}"][1] / "release"


def build(app, system, kind):
    target = SYSTEMS[f"{system}-{kind}"][1]
    if system == "linux":
        apt(*LINUX_BUILD, *LINUX_PACK, *app.get("linux.build", []))
    rust("--target", target)
    if own(app):
        Path("dist").mkdir(exist_ok=True)
        own_commands(app[f"own.{system}"], system=f"{system}-{kind}", kind=kind, target=target, version=os.environ["APP_VERSION"])
        return
    run("cargo", "build", "--locked", "--release", "--target", target, *features())
    run(sys.executable, "-B", HERE / "notices.py", target, "target/documents")


def pack(app, system, kind):
    number = os.environ["APP_VERSION"]
    if own(app):
        if kind == "universal":
            own_commands(app["own.universal"], version=number)
    elif system == "windows":
        powershell("windows/package.ps1", "-Architecture", kind, "-Programs", built(system, kind),
                   "-Documents", "target/documents", "-Output", "dist")
    elif kind == "universal":
        bash("macos/package.sh", number, kind, "dist")
    else:
        bash(f"{system}/package.sh", number, kind, built(system, kind), "target/documents", "dist")


def need_runtime(folder):
    """The Windows programs that need the Visual C++ runtime. A fresh Windows does not have it, so they would not start."""
    def programs():
        for path in sorted(Path(folder).iterdir()):
            if path.suffix == ".zip":
                with zipfile.ZipFile(path) as archive:
                    yield from ((f"{path.name}/{name}", archive.read(name)) for name in archive.namelist())
            elif path.is_file():
                yield path.name, path.read_bytes()
    return [name for name, data in programs()
            if name.lower().endswith((".exe", ".dll")) and re.search(rb"vcruntime140|msvcp140", data, re.IGNORECASE)]


def check(app, system, kind):
    if own(app):
        if missing := [name for name in files_of(app, f"{system}-{kind}") if not Path("dist", name).is_file()]:
            raise ValueError(f"The app's own commands did not make {', '.join(missing)}")
    elif system == "windows":
        powershell("windows/test.ps1", "-Architecture", kind, "-Files", "dist")
    else:
        bash(f"{system}/test.sh", os.environ["APP_VERSION"], kind, "dist")
    if system == "windows" and (found := need_runtime("dist")):
        raise ValueError(f"A fresh Windows cannot start these, they need the Visual C++ runtime: {', '.join(found)}")
    name = f"{system}-{kind}"
    own_commands(app.get("test.files", []), timeout=600, system=name)
    if kind != "universal":
        if app.get("test.desktop-command"):
            run(sys.executable, "-B", HERE / "check_commands.py", name)
        own_commands(app.get("test.install", []), timeout=600, target=SYSTEMS[name][1],
                     archive=str(Path("dist", archive(app, name))))


def main():
    command, *rest = sys.argv[1:] or [""]
    commands = {"build": [build], "pack": [pack], "check": [check], "all": [build, pack, check]}
    try:
        app = settings()
        if command == "plan" and not rest:
            sys.stdout.write(plan(app))
            return
        if command == "scripts" and len(rest) == 1:
            import installs

            for path in installs.write_all(app, Path(rest[0]), ROOT):
                print(path)
            return
        if command == "downloads" and rest in ([], ["latest"]):
            subprocess.run([sys.executable, "-B", HERE / "downloads.py", *rest], check=True)
            return
        os.environ.update(environment(app, version()))
        without_website(app)
        if command == "test" and not rest:
            test(app)
        elif command == "finish" and not rest:
            run(sys.executable, "-B", HERE / "files.py")
        elif command in commands and len(rest) == 2 and "-".join(rest) in {*app["systems"], "macos-universal"}:
            for step in commands[command]:
                step(app, *rest)
        else:
            sys.exit(__doc__)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"::error::{error}")


if __name__ == "__main__":
    main()
