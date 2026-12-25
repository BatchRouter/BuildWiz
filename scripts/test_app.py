import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import app
import ewz
import files

SETTINGS = """name = "TestWiz"
id = "com.example.TestWiz"
publisher = "Example <hello@example.com>"
summary = "Test"
description = "Test."
[linux]
categories = "Utility;"
[windows]
id = "00000000-0000-0000-0000-00000000ABCD"
"""


class AppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "packaging").mkdir()
        self.write(SETTINGS)
        (self.root / "Cargo.toml").write_text('[package]\nversion = "1.2.3"\n')

    def write(self, text):
        (self.root / "packaging/app.toml").write_text(text)

    def test_settings_refuse_typing_mistakes(self):
        self.assertEqual(app.settings(self.root)["systems"], list(app.SYSTEMS))
        for text, message in {
            'sumary = "x"\n' + SETTINGS: "unknown settings: sumary",
            SETTINGS.replace('summary = "Test"\n', ""): "needs summary",
            SETTINGS.replace("ABCD", "abcd"): "GUID",
            'systems = ["linux-x86"]\n' + SETTINGS: "unknown systems",
            'systems = "linux-x64"\n' + SETTINGS: "must be a list",
            SETTINGS.replace("com.example.TestWiz", "TestWiz"): "id must look like",
            SETTINGS.replace(" <hello@example.com>", ""): "publisher must look like",
            SETTINGS.replace('name = "TestWiz"', 'name = "Test Wiz"'): "letters and digits",
        }.items():
            self.write(text)
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                app.settings(self.root)

    def test_the_releases_are_where_cargo_says(self):
        manifest = self.root / "Cargo.toml"
        for address, found in {"https://github.com/example/testwiz.git": "https://github.com/example/testwiz",
                               "https://github.com/example/testwiz/": "https://github.com/example/testwiz"}.items():
            manifest.write_text(f'[package]\nrepository = "{address}"\n')
            self.assertEqual(app.repository(self.root), found)
        for address in "https://example.com/testwiz", "https://github.com/example", "":
            manifest.write_text(f'[package]\nrepository = "{address}"\n')
            with self.subTest(address=address), self.assertRaisesRegex(ValueError, "needs repository"):
                app.repository(self.root)

    def test_the_ewz_has_one_program_for_each_system(self):
        found = app.settings(self.root)
        dist, work = self.root / "dist", self.root / "work"
        dist.mkdir()
        for system in app.SYSTEMS:
            kind = system.split("-")[0]
            inside = {"linux": "testwiz", "macos": "TestWiz.app/Contents/MacOS/testwiz", "windows": "testwiz.exe"}[kind]
            if kind == "windows":
                with zipfile.ZipFile(dist / f"testwiz-{system}.zip", "w") as file:
                    file.writestr(inside, system)
            else:
                with tarfile.open(dist / f"testwiz-{system}.tar.gz", "w:gz") as file:
                    member = tarfile.TarInfo(inside)
                    member.size, member.mode = len(system), 0o755
                    file.addfile(member, io.BytesIO(system.encode()))
        recipe = ewz.recipe(found, "1.2.3", dist, work)
        self.assertEqual(recipe["id"], "com.example.testwiz")
        self.assertEqual({source["target"]: source["entry"] for source in recipe["sources"]}, {
            "linux-x64": "testwiz", "linux-arm64": "testwiz", "macos-arm64": "TestWiz.app", "macos-x64": "TestWiz.app",
            "windows-x64": "testwiz.exe", "windows-arm64": "testwiz.exe"})
        for source in recipe["sources"]:
            self.assertTrue((work / source["root"] / source["entry"]).exists())

    def test_the_tag_is_the_version(self):
        with patch.dict(os.environ, {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v1.2.3"}):
            self.assertEqual(app.version(self.root), "1.2.3")
        with patch.dict(os.environ, {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v1.2.4"}):
            with self.assertRaisesRegex(ValueError, "not version"):
                app.version(self.root)

    def test_only_our_own_unexpired_files_are_used_again(self):
        def artifact(run, head, expired=False):
            return {"expired": expired, "workflow_run": {"id": run, "repository_id": 1, "head_repository_id": head}}

        def found(event, *artifacts):
            answer = SimpleNamespace(stdout=json.dumps({"artifacts": artifacts}))
            with patch.dict(os.environ, {"GITHUB_EVENT_NAME": event, "GITHUB_REPOSITORY": "a/b"}), \
                    patch.object(app.subprocess, "run", return_value=answer):
                return app.passed_run("abc")

        self.assertEqual(found("push", artifact(7, 1)), "7")
        self.assertEqual(found("push", artifact(5, 2), artifact(6, 1, True), artifact(7, 1)), "7")
        self.assertEqual(found("push", artifact(5, 2)), "")
        self.assertEqual(found("push"), "")
        self.assertEqual(found("workflow_dispatch", artifact(7, 1)), "")

    def test_a_release_is_complete_and_linked(self):
        self.write('systems = ["linux-x64", "windows-x64"]\n' + SETTINGS)
        settings = app.settings(self.root)
        dist = self.root / "dist"
        dist.mkdir()
        names = {"testwiz-linux-x64.tar.gz", "testwiz-linux-x64.AppImage", "testwiz-linux-x64.AppImage.zsync",
                 "testwiz-linux-x64.deb", "testwiz-linux-x64.rpm", "testwiz-windows-x64.zip",
                 "testwiz-windows-x64-setup.exe", "TestWiz-Setup.ewz", "install.sh", "install.ps1", "SHA256SUMS"}
        for name in names:
            (dist / name).write_text("x")
        guide = "".join(f"[x](https://example.com/{name})\n" for name in names)
        (self.root / "README.md").write_text(guide)
        (self.root / "docs/releases").mkdir(parents=True)
        (self.root / "docs/releases/1.2.3.md").write_text(guide)
        self.assertEqual(files.problems(settings, "1.2.3", dist, self.root), [])
        (dist / "testwiz-linux-x64.deb").unlink()
        (dist / "extra").write_text("x")
        (dist / "install.sh").write_text("")
        (self.root / "README.md").write_text("")
        wrong = files.problems(settings, "1.2.3", dist, self.root)
        for problem in ("testwiz-linux-x64.deb is missing", "extra does not belong here", "install.sh is empty",
                        "README.md has no link to TestWiz-Setup.ewz"):
            self.assertIn(problem, wrong)


if __name__ == "__main__":
    unittest.main()
