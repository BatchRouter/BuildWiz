import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import installers

SETTINGS = """name = "Test App"
checksums = "test-SHA256SUMS"
[linux]
run = ["true"]
files = ["Test-{version}.deb"]
[macos]
run = ["true"]
files = ["Test-{version}.dmg"]
"""


class InstallersTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)
        Path("packaging").mkdir()
        Path("out").mkdir()
        Path("package.json").write_text('{"version": "1.2.0-preview.3"}')
        Path("CHANGELOG.md").write_text("## [Unreleased]\n\n## [1.2.0-preview.3] - today\n\n- New.\n\n## [1.2.0-preview.30]\n\n- Old.\n")
        self.write(SETTINGS)
        self.calls, self.releases, self.assets = [], [], {}
        environment = {"LINUX": "ours", "MAC": "", "PUBLISH": "true", "GITHUB_REF": "refs/heads/dev", "GITHUB_SHA": "abc", "FILES": "out"}
        for change in (patch.dict(os.environ, environment), patch.object(installers, "gh", self.gh)):
            change.start()
            self.addCleanup(change.stop)

    def write(self, text):
        Path("packaging/app.toml").write_text(text)

    def gh(self, *words):
        self.calls.append(words)
        if words[1] == "list":
            return json.dumps(self.releases)
        if words[1] == "view":
            return json.dumps({"assets": [{"name": name, "digest": f"sha256:{sum}"} for name, sum in self.assets.items()]})
        return ""

    def test_settings_refuse_typing_mistakes(self):
        self.assertEqual(installers.settings()["systems"]["linux"]["files"], ["Test-1.2.0-preview.3.deb"])
        for text, message in {
            "[linx]\n": "unknown settings: linx",
            'name = "x"\n': "needs checksums",
            'name = "x"\nchecksums = "y"\n': "needs a system",
            SETTINGS + "extra = 1\n": "needs the lists run and files",
        }.items():
            self.write(text)
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                installers.settings()

    def builds(self):
        return json.loads(installers.plan(installers.settings()).removeprefix("builds="))

    def test_a_mac_builds_only_when_we_have_one(self):
        self.assertEqual([(job["system"], job["runner"]) for job in self.builds()], [("linux", "ours")])
        with patch.dict(os.environ, {"MAC": "our-mac"}):
            self.assertEqual([(job["system"], job["runner"]) for job in self.builds()], [("linux", "ours"), ("macos", "our-mac")])

    def test_a_preview_comes_from_dev(self):
        with patch.dict(os.environ, {"GITHUB_REF": "refs/heads/x"}):
            with self.assertRaisesRegex(ValueError, "from dev"):
                self.builds()
            with patch.dict(os.environ, {"PUBLISH": "false"}):
                self.assertTrue(self.builds())
        for version in ("1.2.0", "1.2.0+build-3", "1.2.0-", "1.2.0-rc.01", "v1.2.0-rc", "not-a-version"):
            Path("package.json").write_text(json.dumps({"version": version}))
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "not a preview"):
                self.builds()
        Path("package.json").write_text('{"version": "1.2.0-rc.0+build-3"}')
        self.assertEqual(self.builds()[0]["system"], "linux")

    def test_no_empty_preview(self):
        with patch.dict(os.environ, {"LINUX": "", "MAC": ""}):
            with self.assertRaisesRegex(ValueError, "No machine"):
                self.builds()

    def test_a_draft_is_used_again_and_a_release_is_not(self):
        installers.draft(installers.settings())
        self.assertEqual(self.calls[-1][1], "create")
        self.assertEqual(self.calls[-1][-1], "- New.\n")
        self.releases = [{"tagName": "v1.2.0-preview.3", "isDraft": True}]
        installers.draft(installers.settings())
        self.assertEqual(self.calls[-1][1], "edit")
        self.assertIn("abc", self.calls[-1])
        self.releases[0]["isDraft"] = False
        with self.assertRaisesRegex(ValueError, "already published"):
            installers.draft(installers.settings())

    def test_every_file_must_be_made_and_arrive(self):
        app = installers.settings()
        with self.assertRaisesRegex(ValueError, "did not make Test-1.2.0-preview.3.deb"):
            installers.build(app, "linux")
        Path("out/Test-1.2.0-preview.3.deb").write_text("x")
        installers.build(app, "linux")
        with self.assertRaisesRegex(ValueError, "damaged"):
            installers.attach(app, "linux")
        self.assets = {"Test-1.2.0-preview.3.deb": hashlib.sha256(b"x").hexdigest()}
        installers.attach(app, "linux")

    def test_only_a_complete_draft_is_published(self):
        app = installers.settings()
        deb, dmg = "Test-1.2.0-preview.3.deb", "Test-1.2.0-preview.3.dmg"
        with patch.dict(os.environ, {"BUILDS": '[{"system": "linux"}, {"system": "macos"}]'}):
            for self.assets in ({deb: "1"}, {deb: "1", dmg: "2", "extra": "3"}, {}):
                with self.subTest(assets=self.assets), self.assertRaisesRegex(ValueError, "must have"):
                    installers.publish(app)
            self.assertFalse([call for call in self.calls if call[1] == "edit"])
            self.assets = {dmg: "2", deb: "1", "test-SHA256SUMS": "old"}
            installers.publish(app)
        self.assertEqual(Path("test-SHA256SUMS").read_text(), f"1  {deb}\n2  {dmg}\n")
        self.assertIn("--draft=false", self.calls[-1])


if __name__ == "__main__":
    unittest.main()
