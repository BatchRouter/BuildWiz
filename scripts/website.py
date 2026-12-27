#!/usr/bin/env python3
"""Build and check an app's website, for .github/workflows/pages.yml. Run it in the app's checkout.

    website.py <DesignWiz checkout> <output folder>

DesignWiz adds the shared files, header and footer to the app's pages. The result is checked as
a whole, so nothing is published with a broken link or a missing file.

PRODUCT is the repository's name. FILES are files of the app that the website serves from its main
folder, separated by spaces or lines. CHECK is a script of the app for what only that website needs.
It gets the built website in SITE, may change it, and keeps it from being published for now by
writing to the file HOLD. PUBLISH says whether this run publishes.

With `website = true` under [install] in packaging/app.toml, the website also serves the app's
install.sh and install.ps1: its own ones, or the ones that BuildWiz makes.
"""

from html.parser import HTMLParser
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree


PAGES = "https://batchrouter.github.io"
CSS_URL = re.compile(r"url\(\s*['\"]?([^)'\"\s]+)['\"]?\s*\)")
LINKS = {"a": "href", "link": "href", "img": "src", "script": "src", "source": "src", "video": "src", "iframe": "src"}
RUNNERS = {".py": [sys.executable, "-B"], ".sh": ["bash"], ".mjs": ["node"], ".js": ["node"]}
# A path reaches PowerShell as data, never as part of the command.
POWERSHELL_PARSE = """$errors = $null
$null = [System.Management.Automation.Language.Parser]::ParseFile($env:SCRIPT, [ref]$null, [ref]$errors)
if ($errors) { $errors | Out-String | Write-Host; exit 1 }"""


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.ids, self.names, self.links, self.canonicals = [], set(), [], []
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, values):
        attrs = dict(values)
        if attrs.get("id"):
            self.ids.append(attrs["id"])
        if tag == "a" and attrs.get("name"):
            self.names.add(attrs["name"])
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonicals.append(attrs.get("href"))
        elif reference := attrs.get(LINKS.get(tag, "")):
            self.links.append(reference)
        if tag == "meta" and (attrs.get("property") == "og:image" or attrs.get("name") == "twitter:image"):
            self.links.append(attrs.get("content") or "")


def resolve(site, name, source, reference):
    """The file and fragment that a reference in `source` means, or None when it leaves this website."""
    parent = source.parent
    for own in (f"{PAGES}/{name}/", f"/{name}/"):
        if reference.startswith(own):
            reference, parent = "./" + reference.removeprefix(own), site
    url = urlsplit(reference)
    if url.scheme or url.netloc or url.path.startswith("/"):
        return None
    target = (parent / unquote(url.path)).resolve() if url.path else source
    if target.is_dir():
        target /= "index.html"
    return target, unquote(url.fragment)


def check_site(site, name):
    """Every mistake in the built website, as a list of lines."""
    site = site.resolve()
    index = site / "index.html"
    if not index.is_file():
        return ["index.html is missing"]
    canonical = f"{PAGES}/{name}/"
    errors = []
    pages = {path: Page(path) for path in sorted(site.rglob("*.html"))}
    references = {path: page.links for path, page in pages.items()}
    for path in sorted(site.rglob("*.css")):
        references[path] = CSS_URL.findall(path.read_text(encoding="utf-8"))

    for path, page in pages.items():
        for identifier in sorted({value for value in page.ids if page.ids.count(value) > 1}):
            errors.append(f"{path.relative_to(site).as_posix()}: the id {identifier} is used twice")
    for path, links in references.items():
        where = path.relative_to(site).as_posix()
        for reference in links:
            if not (found := resolve(site, name, path, reference)):
                continue
            target, fragment = found
            if not target.is_relative_to(site) or not target.is_file():
                errors.append(f"{where}: nothing is at {reference}")
            # "#program=7-Zip" is a setting that the page's own script reads, not an element.
            elif target in pages and "=" not in fragment and fragment not in (
                    "", "top", *pages[target].ids, *pages[target].names):
                errors.append(f"{where}: no element has the id of {reference}")

    if pages[index].canonicals != [canonical]:
        errors.append(f"index.html: the canonical address must be {canonical}")
    try:
        sitemap = ElementTree.parse(site / "sitemap.xml")
        if canonical not in [entry.text for entry in sitemap.iterfind(".//{*}loc")]:
            errors.append(f"sitemap.xml does not list {canonical}")
    except (OSError, ElementTree.ParseError) as error:
        errors.append(f"sitemap.xml cannot be read: {error}")
    robots = site / "robots.txt"
    if robots.is_file() and f"Sitemap: {canonical}sitemap.xml" not in robots.read_text(encoding="utf-8"):
        errors.append(f"robots.txt must name {canonical}sitemap.xml")
    card = site / "assets" / "social-card.png"
    if card.is_file():
        head = card.read_bytes()[:24]
        if head[:8] != b"\x89PNG\r\n\x1a\n" or head[16:24] != struct.pack(">II", 1200, 630):
            errors.append("assets/social-card.png must be a PNG of 1200 by 630 pixels")
    for asset in (f"{name.lower()}.svg", "wiz-shell.css", "wiz-inter.woff2", "Inter-LICENSE.txt",
                  "wiz-analytics.css", "wiz-analytics.js"):
        path = site / "assets" / asset
        if not path.is_file() or not path.stat().st_size:
            errors.append(f"assets/{asset} is missing or empty")
    return errors


def check_syntax(site, files):
    for file in files:
        if file.endswith(".sh"):
            subprocess.run(["sh", "-n", file], check=True)
        elif file.endswith(".ps1"):
            subprocess.run(["pwsh", "-NoProfile", "-Command", POWERSHELL_PARSE], check=True,
                           env={**os.environ, "SCRIPT": str(Path(file).resolve())})
    for script in sorted(site.rglob("*.js")):
        subprocess.run(["node", "--check", str(script)], check=True)


def run_check(script, site, hold):
    """Run the app's own script, from its checkout."""
    path = Path(script).resolve()
    if not path.is_relative_to(Path.cwd().resolve()) or not path.is_file():
        raise ValueError(f"check: {script} is not a file of the app")
    if path.suffix not in RUNNERS:
        raise ValueError(f"check: {script} must end in {', '.join(RUNNERS)}")
    subprocess.run([*RUNNERS[path.suffix], str(path)], check=True,
                   env={**os.environ, "SITE": str(site), "HOLD": str(hold)})


def install_scripts(folder, named):
    """Write the install scripts that packaging/app.toml asks the website to have, except those in `named`."""
    settings = Path("packaging/app.toml")
    if not settings.is_file() or not tomllib.loads(settings.read_text(encoding="utf-8")).get("install", {}).get("website"):
        return []
    import app
    import installs

    root = Path.cwd()
    found = app.settings(root)
    wanted = sorted(app.scripts(found) - {Path(file).name for file in named})
    return [installs.write(found, name, folder, root) for name in wanted]


def build(design, out, product, files, check, publish):
    """Build the website into `out` and say whether to publish it."""
    out = out.resolve()
    command = [sys.executable, "-B", str(design / "website" / "apply.py"), ".", "--out", str(out),
               "--name", product, "--no-ignore-file"]
    # DesignWiz takes only files from inside the checkout. They are gone again before the app's check runs.
    with TemporaryDirectory(prefix=".install-scripts-", dir=".") as folder:
        made = install_scripts(Path(folder), files)
        for file in [*files, *(Path(os.path.relpath(path)).as_posix() for path in made)]:
            command += ["--file", file]
        subprocess.run(command, check=True)
    check_syntax(out, [*files, *(str(out / path.name) for path in made)])
    with TemporaryDirectory() as folder:
        hold = Path(folder) / "hold"
        if check:
            run_check(check, out, hold)
        held = hold.exists()
    if errors := check_site(out, product):
        raise ValueError("\n".join(errors))
    if held:
        print("::notice::The app's check keeps this website from being published for now.")
    return publish and not held


def main():
    design, out = (Path(argument) for argument in sys.argv[1:3])
    publish = build(design, out, os.environ["PRODUCT"], os.environ.get("FILES", "").split(),
                    os.environ.get("CHECK", ""), os.environ.get("PUBLISH") == "true")
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as stream:
            stream.write(f"publish={'true' if publish else 'false'}\n")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
    except (OSError, ValueError) as error:
        sys.exit(str(error))
