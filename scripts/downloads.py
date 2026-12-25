"""The table with every file of a release, for README.md and the release notes. `app.py downloads` prints it.
With `latest`, the links go to the newest release. That works for names without the version in them.
"""

import sys

import app as setup

NAMES = {"linux-x64": "Linux x64", "linux-arm64": "Linux ARM64", "windows-x64": "Windows x64", "windows-arm64": "Windows ARM64"}
MACS = {"Apple silicon": "macos-apple-silicon", "Intel": "macos-intel"}


def table(app, version, repository, latest=False):
    slug, scripts, sums = app["name"].lower(), sorted(setup.scripts(app), reverse=True), setup.checksums(app)
    names, place = setup.files(app) | {*scripts, sums}, "latest/download" if latest else f"download/v{version}"

    def links(*files):
        return ", ".join(f"[{text}]({repository}/releases/{place}/{name})" for text, name in files if name in names)

    def more(start):
        """The files that only this app makes, for one kind of system."""
        return [(name.removeprefix(start).lstrip("-."), name) for name in sorted(app.get("own.files", [])) if name.startswith(start)]

    ewz = f"{app['name']}-Setup.ewz"
    rows = [("Every system, with [ExeWiz](https://github.com/BatchRouter/ExeWiz)", links((ewz, ewz)), "")]
    for system in "windows-x64", "windows-arm64":
        if system in app["systems"]:
            rows.append((NAMES[system], links(("Setup", f"{slug}-{system}-setup.exe")), links(("ZIP", setup.archive(app, system)), *more(f"{slug}-{system}"))))
    macs = [(text, setup.archive(app, system)) for text, system in MACS.items() if system in app["systems"]]
    if macs:
        every, kinds = f"{slug}-macos-universal", (("Disk image", ".dmg"), ("Package", ".pkg"))
        single = [(f"{text} for {processor}", f"{slug}-{system}{ending}") for text, ending in kinds for processor, system in MACS.items()]
        rows.append(("macOS 11 or later", links(*((text, every + ending) for text, ending in kinds), *single), links(*macs, *more(f"{slug}-macos"))))
    for system in "linux-x64", "linux-arm64":
        if system in app["systems"]:
            rows.append((NAMES[system], links(("DEB", f"{slug}-{system}.deb"), ("RPM", f"{slug}-{system}.rpm")),
                         links(("AppImage", setup.appimage(app, system)), ("tar.gz", setup.archive(app, system)), *more(f"{slug}-{system}"))))
    bundle = f"{slug}-{version}.mcpb"
    rows.append(("AI clients that open MCP bundles", links((bundle, bundle)), ""))
    lines = ["| System | Installer | Without installing |", "| --- | --- | --- |"]
    lines += [f"| {' | '.join(row)} |" for row in rows if any(row[1:])]
    also = links(*((name, name) for name in (*scripts, sums)))
    return "\n".join([*lines, "", f"Also in the release: {also}.", ""])


if __name__ == "__main__":
    print(table(setup.settings(), setup.version(), setup.repository(), sys.argv[1:] == ["latest"]), end="")
