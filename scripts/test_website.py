import os
from pathlib import Path
import shutil
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from importlib.util import module_from_spec, spec_from_file_location

import test_installs


SPEC = spec_from_file_location("wiz_website", Path(__file__).with_name("website.py"))
wiz = module_from_spec(SPEC)
SPEC.loader.exec_module(wiz)

URL = "https://batchrouter.github.io/HashWiz/"
INDEX = f"""<!doctype html>
<link rel="canonical" href="{URL}">
<link rel="stylesheet" href="./assets/wiz-shell.css?v=1">
<meta property="og:image" content="{URL}assets/social-card.png">
<main id="main"><a href="#main">Skip</a> <a href="./">Home</a> <a href="guide.html#start">Guide</a>
<a href="https://example.org/absent">Other</a> <a href="/DocWiz/">Docs</a></main>
"""
# Stands in for DesignWiz: copies the pages and the named files.
APPLY = """import pathlib, shutil, sys
args = sys.argv[1:]
out = pathlib.Path(args[args.index("--out") + 1])
shutil.copytree("docs", out)
for name, value in zip(args, args[1:]):
    if name == "--file":
        shutil.copy(value, out)
"""


def card(width=1200, height=630):
    return b"\x89PNG\r\n\x1a\n" + bytes(8) + struct.pack(">II", width, height)


class WebsiteTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.app = self.root / "app"
        self.site = self.app / "docs"
        self.write("index.html", INDEX)
        self.write("guide.html", '<h1 id="start">Guide</h1>')
        self.write("sitemap.xml", f"<urlset><url><loc>{URL}</loc></url></urlset>")
        self.write("robots.txt", f"Sitemap: {URL}sitemap.xml\n")
        self.write("assets/social-card.png", card())
        for asset in ("hashwiz.svg", "wiz-shell.css", "wiz-inter.woff2", "Inter-LICENSE.txt",
                      "wiz-analytics.css", "wiz-analytics.js"):
            self.write(f"assets/{asset}", "/* */")
        (self.root / "design/website").mkdir(parents=True)
        (self.root / "design/website/apply.py").write_text(APPLY, encoding="utf-8")
        previous = os.getcwd()
        os.chdir(self.app)
        self.addCleanup(os.chdir, previous)

    def write(self, path, data):
        target = self.site / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data.encode() if isinstance(data, str) else data)

    def errors(self):
        return wiz.check_site(self.site, "HashWiz")

    def assert_error(self, text):
        errors = self.errors()
        self.assertTrue(any(text in error for error in errors), errors)

    def build(self, check="", files=(), publish=True):
        out = self.root / "out"
        shutil.rmtree(out, ignore_errors=True)
        return wiz.build(self.root / "design", out, "HashWiz", list(files), check, publish)

    def test_good_website_passes(self):
        self.assertEqual(self.errors(), [])
        self.write("index.html", INDEX + '<a href="guide.html#program=7-Zip">Filtered</a>')
        self.assertEqual(self.errors(), [])

    def test_broken_links_anchors_and_ids(self):
        for markup, text in (
            ('<a href="absent.html">x</a>', "nothing is at absent.html"),
            ('<img src="../outside.png">', "nothing is at ../outside.png"),
            ('<a href="#absent">x</a>', "no element has the id of #absent"),
            (f'<a href="{URL}absent.ps1">x</a>', "nothing is at"),
            ('<a href="/HashWiz/absent">x</a>', "nothing is at"),
            ('<p id="a"></p><p id="a"></p>', "the id a is used twice"),
        ):
            self.write("index.html", INDEX + markup)
            self.assert_error(text)

    def test_stylesheet_files_must_exist(self):
        self.write("assets/wiz-shell.css", 'a { background: url("absent.png") }')
        self.assert_error("assets/wiz-shell.css: nothing is at absent.png")

    def test_canonical_sitemap_robots_and_social_image(self):
        for path, data, text in (
            ("index.html", INDEX.replace('rel="canonical"', 'rel="other"'), "canonical address"),
            ("sitemap.xml", "<urlset/>", "does not list"),
            ("sitemap.xml", "<urlset>", "cannot be read"),
            ("robots.txt", "User-agent: *\n", "robots.txt must name"),
            ("assets/social-card.png", card(600, 315), "1200 by 630"),
            ("assets/wiz-analytics.js", "", "missing or empty"),
        ):
            before = (self.site / path).read_bytes()
            self.write(path, data)
            self.assert_error(text)
            self.write(path, before)

    def test_robots_and_social_image_are_not_required(self):
        (self.site / "robots.txt").unlink()
        (self.site / "assets/social-card.png").unlink()
        self.write("index.html", INDEX.replace('property="og:image"', 'property="none"'))
        self.assertEqual(self.errors(), [])

    def test_publishes_only_when_the_run_does(self):
        self.assertTrue(self.build())
        self.assertFalse(self.build(publish=False))

    def test_install_scripts_when_the_app_asks_for_them(self):
        test_installs.make(self.app)
        settings = self.app / "packaging/app.toml"
        out = self.root / "out"
        with mock.patch.object(wiz, "check_syntax") as syntax:
            self.build()
            self.assertFalse((out / "install.sh").exists())
            settings.write_text(settings.read_text(encoding="utf-8") + "[install]\nwebsite = true\n", encoding="utf-8")
            self.build()
            for name in "install.sh", "install.ps1":
                self.assertIn(b"BuildWiz makes this file", (out / name).read_bytes())
            self.assertEqual(syntax.call_args.args[1], [str(out.resolve() / name) for name in ("install.ps1", "install.sh")])
            # The app's own script wins, also one that `files` already names.
            (self.app / "scripts").mkdir()
            (self.app / "scripts/install.sh").write_bytes(b"own\n")
            for files in (), ("scripts/install.sh",):
                self.build(files=files)
                self.assertEqual((out / "install.sh").read_bytes(), b"own\n")
                self.assertTrue((out / "install.ps1").is_file())
        self.assertEqual(list(self.app.glob(".install-scripts-*")), [])

    def test_a_mistake_stops_the_build(self):
        self.write("index.html", INDEX + '<a href="absent">x</a>')
        with self.assertRaisesRegex(ValueError, "nothing is at absent"):
            self.build()

    def test_app_check_changes_the_website_and_can_hold_it(self):
        (self.app / "check.py").write_text(
            "import os, pathlib\n"
            "pathlib.Path(os.environ['SITE'], 'added.txt').write_text('x')\n", encoding="utf-8")
        self.assertTrue(self.build("check.py"))
        self.assertTrue((self.root / "out/added.txt").is_file())
        (self.app / "hold.py").write_text(
            "import os, pathlib\npathlib.Path(os.environ['HOLD']).write_text('wait')\n", encoding="utf-8")
        self.assertFalse(self.build("hold.py"))

    def test_app_check_must_be_a_script_of_the_app(self):
        (self.root / "outside.py").write_text("", encoding="utf-8")
        (self.app / "notes.txt").write_text("", encoding="utf-8")
        for check in ("../outside.py", "absent.py", "notes.txt", "check.py; echo no"):
            with self.assertRaises(ValueError, msg=check):
                self.build(check)

    @unittest.skipUnless(shutil.which("sh") and shutil.which("node"), "needs sh and node")
    def test_installer_and_script_syntax(self):
        (self.app / "install.sh").write_text("if\n", encoding="utf-8", newline="\n")
        with self.assertRaises(wiz.subprocess.CalledProcessError):
            self.build(files=["install.sh"])
        self.write("assets/site.js", "function (")
        with self.assertRaises(wiz.subprocess.CalledProcessError):
            self.build()

    def test_main_writes_the_answer_for_the_workflow(self):
        output = self.root / "output"
        environment = {"PRODUCT": "HashWiz", "PUBLISH": "true", "FILES": "", "CHECK": "",
                       "GITHUB_OUTPUT": str(output)}
        with mock.patch.dict(os.environ, environment), \
                mock.patch.object(wiz.sys, "argv", ["website.py", str(self.root / "design"), str(self.root / "out")]):
            wiz.main()
        self.assertEqual(output.read_text(encoding="utf-8"), "publish=true\n")


if __name__ == "__main__":
    unittest.main()
