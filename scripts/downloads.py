"""The table with every file of a release, for README.md and the release notes. `app.py downloads` prints it."""

import app as setup
import files

NAMES = {"linux-x64": "Linux x64", "linux-arm64": "Linux ARM64", "windows-x64": "Windows x64", "windows-arm64": "Windows ARM64"}


def table(app, version, repository):
    slug, names = app["name"].lower(), setup.files(app) | set(files.SCRIPTS) | {files.LIST}

    def links(*files):
        return ", ".join(f"[{text}]({repository}/releases/download/v{version}/{name})" for text, name in files if name in names)

    ewz = f"{app['name']}-Setup.ewz"
    rows = [("Every system, with [ExeWiz](https://github.com/BatchRouter/ExeWiz)", links((ewz, ewz)), "")]
    for system in "windows-x64", "windows-arm64":
        if system in app["systems"]:
            rows.append((NAMES[system], links(("Setup", f"{slug}-{system}-setup.exe")), links(("ZIP", setup.archive(app, system)))))
    macs = [(text, setup.archive(app, system)) for text, system in
            {"Apple silicon": "macos-apple-silicon", "Intel": "macos-intel"}.items() if system in app["systems"]]
    if macs:
        every = f"{slug}-macos-universal"
        rows.append(("macOS 11 or later", links(("Disk image", f"{every}.dmg"), ("Package", f"{every}.pkg")), links(*macs)))
    for system in "linux-x64", "linux-arm64":
        if system in app["systems"]:
            rows.append((NAMES[system], links(("DEB", f"{slug}-{system}.deb"), ("RPM", f"{slug}-{system}.rpm")),
                         links(("AppImage", setup.appimage(app, system)), ("tar.gz", setup.archive(app, system)))))
    bundle = f"{slug}-{version}.mcpb"
    rows.append(("AI clients that open MCP bundles", links((bundle, bundle)), ""))
    lines = ["| System | Installer | Without installing |", "| --- | --- | --- |"]
    lines += [f"| {' | '.join(row)} |" for row in rows if any(row[1:])]
    also = links(*((name, name) for name in (*files.SCRIPTS, files.LIST)))
    return "\n".join([*lines, "", f"Also in the release: {also}.", ""])


if __name__ == "__main__":
    print(table(setup.settings(), setup.version(), setup.repository()), end="")
