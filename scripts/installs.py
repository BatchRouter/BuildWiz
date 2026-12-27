#!/usr/bin/env python3
"""Makes install.sh and install.ps1 for an app from the templates in install/ and its packaging/app.toml.

An app that keeps a script of its own, in its main folder or in scripts/, gets that one instead.
`app.py scripts <folder>` writes the scripts of the app in the current folder, for its website.

In a template, a line "#:if name", "#:elif name", "#:else" or "#:end" keeps or drops lines, and
@@name@@ is a value. Every value from app.toml was checked before and is quoted here.
"""

import re
from pathlib import Path

import app as setup

TEMPLATES = Path(__file__).resolve().parent / "install"
ARCHITECTURES = {"x64": "AMD64", "arm64": "ARM64"}
UNAME = {
    "linux-x64": "Linux:x86_64", "linux-arm64": "Linux:aarch64 | Linux:arm64",
    "macos-apple-silicon": "Darwin:arm64", "macos-intel": "Darwin:x86_64",
}


def sh(text):
    """A word that a POSIX shell reads as exactly this text."""
    return "'" + text.replace("'", "'\\''") + "'"


def ps(text):
    """A PowerShell string with exactly this text. PowerShell ends one at typographic quotes too."""
    if not text.isascii():
        raise ValueError(f"an install script can only hold plain ASCII, not {text}")
    return "'" + text.replace("'", "''") + "'"


def render(template, flags, values):
    """The template with the lines that belong to these flags, and with the values filled in."""
    kept, open_blocks = [], []  # One entry per open "if": [the part around it is kept, a branch was kept, this one is].
    for line in template.splitlines():
        word, _, condition = line.strip().partition(" ")
        if word in ("#:if", "#:elif"):
            true = flags[condition]
            if word == "#:if":
                around = all(block[2] for block in open_blocks)
                open_blocks.append([around, true, around and true])
            else:
                block = open_blocks[-1]
                block[2] = block[0] and not block[1] and true
                block[1] = block[1] or true
        elif word == "#:else":
            block = open_blocks[-1]
            block[2] = block[0] and not block[1]
        elif word == "#:end":
            open_blocks.pop()
        elif all(block[2] for block in open_blocks):
            kept.append(re.sub(r"@@(\w+)@@", lambda found: values[found[1]], line))
    if open_blocks:
        raise ValueError("a template has an #:if without #:end")
    return "\n".join(kept) + "\n"


def asset(app, setting, system):
    """The name of an archive in the release, with {version} where the version goes."""
    kind = system.split("-")[0]
    name = app.get(f"{kind}.{setting}") or app.get(setting, f"{app['name'].lower()}-{system}")
    return name.replace("{target}", setup.SYSTEMS[system][1]).replace("{system}", system)


def installed(app, kind):
    """The commands that a script puts in place on that kind of system."""
    programs = setup.programs(app, kind)
    # A script that takes a version tag leaves a program that only opens the window out.
    if app.get("test.desktop-command") and app.get("window"):
        programs = [name for name in programs if name != app["window"]]
    return programs


def short_commands(app, kind):
    """The commands to suggest in a terminal, the shortest first."""
    return sorted((name for name in setup.programs(app, kind) if name != setup.window(app)), key=len)


def common(app, repository):
    """What both templates read."""
    name, slug = app["name"], app["name"].lower()
    oldest = app.get("install.oldest", "")
    return {
        "name": name, "repository": repository, "env": slug.upper(), "oldest_text": oldest,
    }, {
        "tag": bool(app.get("test.desktop-command")), "portable": bool(app.get("install.portable")),
        "preview": bool(app.get("preview")) and not app.get("test.desktop-command"),
        "optional": bool(app.get("install.optional")), "oldest": bool(oldest),
    }


def shell(app, repository):
    """install.sh for an app."""
    values, flags = common(app, repository)
    name, slug, tag, portable = app["name"], app["name"].lower(), flags["tag"], flags["portable"]
    systems = [system for system in app["systems"] if not system.startswith("windows")]
    mac, linux = ([system for system in systems if system.startswith(kind)] for kind in ("macos", "linux"))
    bundle = bool(mac) and not setup.flat(app) and not portable
    # Better no script than one that leaves a part out. Such an app keeps an install.sh of its own.
    if app.get("aliases"):
        raise ValueError("there is no install.sh template for older program names, so keep install.sh in the app")
    if portable and mac and not setup.flat(app) and app.get("install.macos") != "universal":
        raise ValueError("there is no install.sh template for a portable app with an .app, so keep install.sh in the app")
    source = app.get("install.macos")
    if source == "universal" and not portable:
        raise ValueError('install.macos = "universal" is for an app with install.portable')
    files, lines = {}, []
    for system in systems:
        if system.startswith("macos") and source == "universal":
            files[system] = f"{slug}-macos-universal.tar.gz"
        elif system.startswith("macos") and source == "dmg":
            files[system] = f"{slug}-{system}.dmg"
        else:
            files[system] = asset(app, "archives", system) + ".tar.gz"
    versioned = any("{version}" in file for file in files.values())
    if versioned and not tag:
        raise ValueError("install.sh can only find an archive with {version} in its name when it takes a version tag")
    for system, file in files.items():
        # Every other character of the name was checked, so only the version is filled in by the shell.
        word = '"' + file.replace("{version}", "${version}") + '"' if "{version}" in file else sh(file)
        lines.append(f"        {UNAME[system]}) file={word} ;;")

    def commands(kind):
        names = installed(app, kind)
        if kind == "macos" and bundle:
            names = [program for program in names if program != setup.window(app)]
        return names

    first = "linux" if linux else "macos"
    words = app.get("test.desktop-command", "").split()[1:] if app.get("install.menu-entry") else []
    every = dict.fromkeys([*setup.programs(app, "linux"), *setup.programs(app, "macos"), slug])
    menu = bool(linux) and not portable and (not tag or bool(app.get("install.menu-entry")))
    short = short_commands(app, first)
    values |= {
        "app": sh(name), "slug": sh(slug), "releases": sh(f"{repository}/releases"),
        "checksums": sh(setup.checksums(app)), "platforms": "\n".join(lines), "oldest": sh(values["oldest_text"]),
        "api": sh(repository.replace("https://github.com/", "https://api.github.com/repos/") + "/releases?per_page=1"),
        "id": sh(app["id"]), "window": setup.window(app),
        # What the menu entry and the message at the end run.
        "menu_program": app["test.desktop-command"].split()[0] if tag else setup.window(app),
        "commands": sh(" ".join(commands(first))), "mac_commands": sh(" ".join(commands("macos"))),
        "optional": sh(" ".join(app.get("install.optional", []))), "menu_words": "".join(f" {word}" for word in words),
        "ours": sh(f"^({'|'.join(every)}) "), "short": " ".join(short),
        "after": app.get("install.after", ""), "after_failed": sh(app.get("install.after-failed", "That step failed.")),
    }
    flags |= {
        "bundle": bundle, "dmg": bundle and source == "dmg", "menu": menu,
        "documents": menu and not tag, "rosetta": len(mac) == 2 and source != "universal",
        "mac_commands": bool(linux and mac) and commands("macos") != commands(first),
        "short": bool(short), "after": bool(app.get("install.after")),
    }
    return render((TEMPLATES / "install.sh.in").read_text(encoding="utf-8"), flags, values)


def powershell(app, repository):
    """install.ps1 for an app."""
    values, flags = common(app, repository)
    name, slug, tag, portable = app["name"], app["name"].lower(), flags["tag"], flags["portable"]
    zipped = tag or portable
    lines, versioned = [], False
    for system in app["systems"]:
        if system.startswith("windows"):
            file = asset(app, "archives", system) + ".zip" if zipped else f"{slug}-{system}-setup.exe"
            versioned = versioned or "{version}" in file
            lines.append(f"        {ps(ARCHITECTURES[system.split('-')[1]])} {{ {ps(file)} }}")
    if versioned and not tag:
        raise ValueError("install.ps1 can only find an archive with {version} in its name when it takes a version tag")
    commands = installed(app, "windows")
    first, *words = app.get("test.desktop-command", name.lower()).split()
    short = short_commands(app, "windows")
    every = dict.fromkeys([*setup.programs(app, "windows"), slug])
    values |= {
        "app": ps(name), "slug": ps(slug), "releases": ps(f"{repository}/releases"),
        "checksums": ps(setup.checksums(app)), "platforms": "\n".join(lines), "oldest": ps(values["oldest_text"]),
        "api": ps(repository.replace("https://github.com/", "https://api.github.com/repos/") + "/releases?per_page=1"),
        "uninstall_key": ps("HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{"
                            + app.get("windows.id", "") + "}_is1"),
        "short": ", ".join(map(ps, short)), "commands": ", ".join(map(ps, commands)),
        "optional": ", ".join(map(ps, app.get("install.optional", []))), "ours": ps(f"^({'|'.join(every)}) "),
        "shortcut_program": ps(first), "shortcut_file": ps(f"{first}.exe"), "shortcut_arguments": ps(" ".join(words)),
        "no_path": "$NoPathUpdate" if portable else "$NoPath",
    }
    flags |= {
        "zip": zipped, "setup": not zipped, "versioned": versioned, "shortcut": tag,
        "path": portable or bool(app.get("install.path")), "short": bool(app.get("commands")) and bool(short),
        "home": bool(app.get("install.shortcut-in-home")), "minimized": bool(app.get("install.shortcut-minimized")),
    }
    return render((TEMPLATES / "install.ps1.in").read_text(encoding="utf-8"), flags, values)


MAKERS = {"install.sh": shell, "install.ps1": powershell}


def own_script(name, root):
    """The app's own install script, or nothing."""
    return next((path for path in (root / name, root / "scripts" / name) if path.is_file()), None)


def write(app, name, folder, root=None):
    """Puts that install script of the app in the folder, and returns where it is."""
    root = root or setup.ROOT
    path = Path(folder, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    kept = own_script(name, root)
    text = kept.read_bytes() if kept else MAKERS[name](app, setup.repository(root)).encode("ascii")
    path.write_bytes(text)
    return path


def script(app, name, root=None):
    """The install script that is checked and published: the app's own, or the one made from the templates."""
    root = root or setup.ROOT
    return own_script(name, root) or write(app, name, root / "target/install-scripts", root)


def write_all(app, folder, root=None):
    """Every install script of the app's systems, for its website."""
    return [write(app, name, folder, root) for name in sorted(setup.scripts(app))]
