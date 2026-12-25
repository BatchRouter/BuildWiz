"""Makes the .mcpb, one file that adds the app as an MCP server to an AI client.

It holds everything in the app's folder, which has at least manifest.json, and the program for each
system under server/<Rust target>. https://github.com/modelcontextprotocol/mcpb
"""

import json
import subprocess
import tempfile
import zipfile
from pathlib import Path

import app as setup
import ewz

TOOL = "@anthropic-ai/mcpb@2.1.2"
DOCUMENTS = ("THIRD-PARTY-NOTICES.txt", "RUST-COPYRIGHT.html")


def content(app, version, dist):
    """Each path in the bundle, with its bytes and whether it can run."""
    folder, slug = setup.ROOT / app["mcpb"], app["name"].lower()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if (manifest.get("name"), manifest.get("version")) != (slug, version):
        raise ValueError(f"{app['mcpb']}/manifest.json must name {slug} {version}")
    found = {path.relative_to(folder).as_posix(): (path.read_bytes(), path.suffix == ".sh")
             for path in folder.rglob("*") if path.is_file()}
    found["LICENSE"] = (setup.ROOT / "LICENSE").read_bytes(), False
    for system in app["systems"]:
        if system == "windows-arm64" and "windows-x64" in app["systems"]:
            continue  # A manifest can name one program for Windows, and Windows on ARM also runs the x64 one.
        program = slug + ".exe" * system.startswith("windows")
        with tempfile.TemporaryDirectory() as place:
            ewz.unpack(dist / setup.archive(app, system), Path(place))
            for name in (program, *DOCUMENTS):
                path = next(path for path in Path(place).rglob(name) if path.is_file())
                found[f"server/{setup.SYSTEMS[system][1]}/{name}"] = path.read_bytes(), name == program
    return found


def make(app, version, dist):
    path = dist / f"{app['name'].lower()}-{version}.mcpb"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for name, (body, runs) in sorted(content(app, version, dist).items()):
            member = zipfile.ZipInfo(name)  # Without the time, so the same source gives the same file.
            member.create_system, member.external_attr = 3, (0o100755 if runs else 0o100644) << 16
            bundle.writestr(member, body, zipfile.ZIP_DEFLATED, 9)
    with tempfile.TemporaryDirectory() as place:
        subprocess.run(["npx", "--yes", TOOL, "unpack", path, place], check=True)
        subprocess.run(["npx", "--yes", TOOL, "validate", f"{place}/manifest.json"], check=True)
