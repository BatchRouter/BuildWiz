#!/usr/bin/env python3
"""Collect the documents that go with a release: licenses, notices and the README. app.py runs it.

License texts that a crate leaves out are in third-party/ here, and in packaging/third-party/ of an
app for crates that only that app uses. sources.json says which text belongs to which revision.

Adapted from BatchRouter/ApiWiz, packaging/notices.py (Apache-2.0).
"""

import argparse
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path.cwd()
NAME = os.environ["APP_NAME"]
SUPPLEMENTS = [ROOT / "packaging/third-party", Path(__file__).resolve().parent / "third-party"]
REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"
# Libraries from Git: only from the repositories the app names, and only at a full commit.
GIT = re.compile(r"git\+https://github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?\?rev=([0-9a-f]{40})#\2\Z")
LIBRARIES = set(os.environ.get("APP_GIT_LIBRARIES", "").split())
LICENSE_NAME = re.compile(
    r"^(?:licen[cs]es?|copying|copyright|notice|unlicen[cs]e|ofl|ufl)(?:$|[-_.])",
    re.IGNORECASE,
)
TEXT_SUFFIXES = {"", ".txt", ".md", ".rst", ".adoc", ".markdown"}
PACKAGE_IDENTITY = re.compile(r"^([a-zA-Z0-9_-]+) v(\S+)")
FONT_NOTICES = {
    "fonts/emoji-icon-font-mit-license.txt": "emoji-icon-font.ttf",
    "fonts/Hack-Regular.txt": "Hack-Regular.ttf",
    "fonts/OFL.txt": "NotoEmoji-Regular.ttf",
    "fonts/UFL.txt": "Ubuntu-Light.ttf",
}


def cargo(command, args, offline):
    flags = ["--locked", "--color", "never"]
    if offline:
        flags.append("--offline")
    return subprocess.check_output(
        ["cargo", command, *flags, *args], cwd=ROOT, encoding="utf-8"
    )


def release_packages(target, features, offline):
    # Cargo metadata can resolve optional dependencies that the release feature
    # graph never builds. Cargo tree gives the target's active packages.
    feature_flags = ["--features", features] if features else []
    tree = cargo("tree", [
        "--target", target, "--edges", "normal,build", "--prefix", "none", "--format", "{p}",
        *feature_flags,
    ], offline)
    identities = set()
    for line in filter(str.strip, tree.splitlines()):
        identity = PACKAGE_IDENTITY.match(line)
        if not identity:
            raise ValueError("unexpected entry in the Cargo release tree")
        identities.add(identity.groups())
    metadata = json.loads(cargo("metadata", [
        "--format-version", "1", "--filter-platform", target,
        *feature_flags,
    ], offline))
    root_id = metadata["resolve"]["root"]
    if not root_id:
        raise ValueError("the Cargo manifest must select a release package")
    packages = {}
    for package in metadata["packages"]:
        identity = (package["name"], package["version"])
        if identity not in identities:
            continue
        if identity in packages:
            raise ValueError(f"multiple Cargo sources match {identity[0]} {identity[1]}")
        packages[identity] = package
    if missing := identities.difference(packages):
        raise ValueError(f"Cargo metadata has no entries for {sorted(missing)}")
    return [
        packages[identity] for identity in sorted(packages)
        if packages[identity]["id"] != root_id
    ]


def packaged_notice(path):
    if not (
        LICENSE_NAME.match(path.name)
        or path.parent.name.lower() in {"licenses", "notices"}
    ):
        return False
    # Some archives use LICENSE.APACHE, LICENSE.MIT or LICENSE.chromium.
    suffix = path.suffix.lower()
    text = suffix in TEXT_SUFFIXES or (
        path.name.lower().startswith("license.")
        and suffix in {".apache", ".mit", ".chromium", ".bsd", ".zlib"}
    )
    return text and path.is_file()


def read_text(path):
    try:
        return path.read_text(encoding="utf-8-sig").strip("\n")
    except UnicodeDecodeError:
        return path.read_text(encoding="cp1252").strip("\n")


def github_repository(package):
    url = urlsplit(package["repository"] or "")
    if url.hostname != "github.com":
        return None
    parts = url.path.strip("/").split("/")
    if len(parts) < 2:
        return None
    return f"{parts[0]}/{parts[1].removesuffix('.git')}".lower()


def package_notices(package, sources):
    directory = Path(package["manifest_path"]).resolve().parent
    git = GIT.fullmatch(package["source"] or "")
    if package["source"] != REGISTRY and not (git and git[1] in LIBRARIES):
        raise ValueError(f"{package['name']} is not from crates.io, and not pinned from a repository in git-libraries")
    files = {path for path in directory.rglob("*") if packaged_notice(path)}
    # The main folder of the repository, for a library from Git.
    top = next(folder for folder in (directory, *directory.parents) if (folder / ".cargo-ok").is_file())
    if git:  # It can bring fonts, with licenses such as Inter-LICENSE.txt.
        files |= {path for path in directory.rglob("*LICENSE*") if path.is_file()}
    declared = package["license_file"]
    declared_path = (directory / declared).resolve() if declared else None
    if declared_path is not None:
        if not declared_path.is_relative_to(top):
            raise ValueError(f"License path outside the dependency source: {declared_path}")
        files.add(declared_path)
    if package["name"] == "epaint_default_fonts":
        fonts = {
            path.name for path in (directory / "fonts").iterdir()
            if path.suffix.lower() in {".ttf", ".otf", ".woff", ".woff2"}
        }
        if fonts != set(FONT_NOTICES.values()):
            raise ValueError("epaint's bundled font list differs from the verified notices")
        files.update(directory / path for path in FONT_NOTICES)

    documents = []
    for path in sorted(files):
        # Cargo can inherit a license file above this crate in its workspace.
        relative = (Path(declared) if path == declared_path else path.resolve().relative_to(directory)).as_posix()
        label = f"{relative} (bundled font: {FONT_NOTICES[relative]})" if relative in FONT_NOTICES else relative
        documents.append((label, read_text(path)))

    if git and not documents:
        documents = [(path.name, read_text(path)) for path in sorted(top.glob("LICENSE*"))]

    # Crates from upstream workspaces sometimes omit the repository's license
    # when published. Only add checked-in copies for reviewed source revisions.
    vcs_file = directory / ".cargo_vcs_info.json"
    commit = json.loads(vcs_file.read_text(encoding="utf-8"))["git"]["sha1"] if vcs_file.is_file() else None
    repository = github_repository(package)
    rule = next((rule for rule in sources.get(repository, []) if commit in rule["revisions"]), None)
    if rule:
        for upstream, snapshot in rule["files"].items():
            # A few packages name their license and have no copy of it anywhere.
            url = f"https://github.com/{repository}/blob/{commit}/{upstream}" if upstream else "standard text"
            documents.append((url, read_text(rule["folder"] / snapshot)))
    if package["name"] == "khronos_api":
        # These registry XML copyright blocks are used to generate GL bindings.
        for path in ("api/xml/gl.xml", "api/xml/glx.xml", "api/xml/wgl.xml", "api_egl/api/egl.xml"):
            registry = read_text(directory / path)
            comment = next((
                left or right
                for left, right in re.findall(r"<comment>(.*?)</comment>|<!--(.*?)-->", registry, re.DOTALL)
                if "Copyright" in (left or right)
            ), None)
            if not comment:
                raise ValueError(f"expected a Khronos registry copyright block in {path}")
            documents.append((f"{path} (registry notice)", comment.strip("\n")))
    if not documents:
        if rule and "note" in rule:
            return [], rule["note"]
        raise ValueError(f"no license text found for {package['name']} {package['version']}")
    return documents, rule.get("note") if rule else None


def rust_standard_library_notice():
    version = subprocess.check_output(
        [os.environ.get("RUSTC", "rustc"), "--version", "--verbose"],
        cwd=ROOT, encoding="utf-8",
    )
    fields = dict(line.split(": ", 1) for line in version.splitlines() if ": " in line)
    release = fields["release"]
    commit = fields["commit-hash"]
    ref = commit if re.fullmatch(r"[a-f0-9]{40}", commit) else release
    notice = [
        f"Rust Standard Library {release}",
        "  Copyright The Rust Project Developers and contributors.",
        "  Apache-2.0 OR MIT, with exceptions described by the Rust Project.",
        f"  Source notice: https://github.com/rust-lang/rust/blob/{ref}/COPYRIGHT",
        "  Detailed attributions: RUST-COPYRIGHT.html, packaged from the build toolchain.",
    ]
    if re.fullmatch(r"\d+\.\d+\.\d+", release):
        notice.append(f"  Release manifest: https://static.rust-lang.org/dist/channel-rust-{release}.toml")
    return notice


def checked_sources():
    """The rules of the app come first, then the shared ones."""
    sources = {}
    for folder in SUPPLEMENTS:
        if (folder / "sources.json").is_file():
            for repository, rules in json.loads((folder / "sources.json").read_text(encoding="utf-8")).items():
                sources.setdefault(repository, []).extend(rule | {"folder": folder} for rule in rules)
    return sources


def render(target, packages):
    sources = checked_sources()
    lines = [
        f"{NAME} third-party notices",
        f"Release target: {target}",
        "",
        "Third-party components retain the licenses stated by their authors.",
        f"{NAME}'s own license does not alter those licenses.",
        "This inventory covers the locked Cargo release build, including build tools",
        "and code generators. Identical notice texts are listed once.",
        "",
        *rust_standard_library_notice(),
        "",
    ]
    documents = {}
    for package in packages:
        license_expression = package["license"]
        if not (license_expression or package["license_file"]):
            raise ValueError(f"no license metadata for {package['name']} {package['version']}")
        lines += [
            f"{package['name']} {package['version']}",
            f"  Published license: {license_expression or 'see the declared license file'}",
        ]
        repository = package["repository"]
        if repository and urlsplit(repository).scheme in {"https", "http"}:
            lines.append(f"  Project: {repository}")
        if git := GIT.fullmatch(package["source"] or ""):
            lines.append(f"  Source revision: https://github.com/{git[1]}/tree/{git[2]}")
        notices, note = package_notices(package, sources)
        if note:
            lines.append(f"  {note}")
        for label, notice in notices:
            number = documents.setdefault(notice, len(documents) + 1)
            lines.append(f"  Text {number}: {label}")
        lines.append("")

    for notice, number in documents.items():
        lines.extend([f"=== Text {number} ===", notice, ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="Rust target of the build")
    parser.add_argument("folder", type=Path, help="gets the documents")
    parser.add_argument("--offline", action="store_true", help="use only what Cargo has already")
    args = parser.parse_args()
    try:
        args.folder.mkdir(parents=True, exist_ok=True)
        notices = render(args.target, release_packages(args.target, os.environ.get("APP_FEATURES", ""), args.offline))
        with (args.folder / "THIRD-PARTY-NOTICES.txt").open("w", encoding="utf-8", newline="\n") as out:
            out.write(notices)
        sysroot = subprocess.check_output(["rustc", "--print", "sysroot"], cwd=ROOT, encoding="utf-8")
        rust = Path(sysroot.strip()) / "share/doc/rust/COPYRIGHT-library.html"
        shutil.copyfile(rust, args.folder / "RUST-COPYRIGHT.html")
        for name in ("LICENSE", "NOTICE", "README.md"):
            shutil.copyfile(ROOT / name, args.folder / name)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Could not collect the documents: {error}\n")


if __name__ == "__main__":
    main()
