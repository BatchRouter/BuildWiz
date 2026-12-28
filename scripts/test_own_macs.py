import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import app as setup
import own_macs

APP = {"name": "TestWiz", "systems": list(setup.SYSTEMS)}
INTEL, APPLE = "testwiz-macos-intel.tar.gz", "testwiz-macos-apple-silicon.tar.gz"
IMAGE, PACKAGE = "testwiz-macos-universal.dmg", "testwiz-macos-universal.pkg"


class OwnMacsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)
        Path("dist").mkdir()
        tag = patch.object(own_macs, "tag", return_value="TestWiz-abc")
        tag.start()
        self.addCleanup(tag.stop)

    def waited(self, *answers):
        """What wait finds and how long that takes, when each look gives the next answer and the last one stays."""
        clock, left = [0], list(answers)
        found = own_macs.wait(APP, lambda name: left.pop(0) if len(left) > 1 else left[0], lambda: clock[0],
                              lambda seconds: clock.__setitem__(0, clock[0] + seconds))
        return sorted(found), clock[0]

    def test_waits_only_while_files_can_still_come(self):
        everything = ["macos-intel", "macos-apple-silicon", "macos-universal"]
        files = {INTEL: "a", APPLE: "b", IMAGE: "c"}
        self.assertEqual(self.waited((everything, files), (everything, files | {PACKAGE: "d"})), (sorted(everything), 30))
        # Only the Intel Mac takes part.
        self.assertEqual(self.waited(None, (["macos-intel"], {}), (["macos-intel"], {INTEL: "a"})), (["macos-intel"], 60))
        # It failed: do not wait for it any longer.
        self.assertEqual(self.waited((["macos-intel"], {"macos-intel.failed": "a"})), ([], 0))
        # Nobody picked it up, or the Mac stopped half way.
        for answer, limit in ((None, own_macs.PICKED_UP), ((["macos-intel"], {}), own_macs.FINISHED)):
            found, seconds = self.waited(answer)
            self.assertEqual(found, [])
            self.assertLessEqual(limit, seconds)
            self.assertLessEqual(seconds, limit + 60)

    def fetched(self, content, **assets):
        def gh(*words):
            name = words[words.index("--pattern") + 1]
            Path("dist", name).write_bytes(content)

        with patch.object(own_macs, "gh", gh), \
                patch.object(own_macs, "release", return_value=([name.removesuffix(".tar.gz") for name in assets.values()], {
                    f"testwiz-{name}": "sha256:" + hashlib.sha256(b"good").hexdigest() for name in assets.values()})):
            text = own_macs.fetch(APP, "a/b")
        return {key: json.loads(value) for key, value in (line.split("=", 1) for line in text.splitlines())}

    def test_github_does_what_our_macs_did_not(self):
        intel = self.fetched(b"good", one="macos-intel.tar.gz")
        self.assertEqual([job["kind"] for job in intel["build"]], ["apple-silicon"])
        self.assertEqual([job["name"] for job in intel["test"]], ["macOS"])
        self.assertTrue(intel["universal"])
        both = self.fetched(b"good", one="macos-intel.tar.gz", two="macos-apple-silicon.tar.gz")
        self.assertEqual((both["build"], both["test"], both["universal"]), ([], [], True))
        nothing = self.fetched(b"good")
        self.assertEqual(nothing["ready"], [])
        tests, builds = setup.jobs(APP)
        self.assertEqual((nothing["build"], nothing["test"]), (builds["macos"], tests["macos"]))

    def test_each_mac_hands_over_all_its_files(self):
        app = APP | {"archives": "TW_{target}", "macos.each-processor": [".dmg"], "leave-out": [".pkg"]}
        self.assertEqual(setup.files_of(app, "macos-intel"), ["TW_x86_64-apple-darwin.tar.gz", "testwiz-macos-intel.dmg"])
        self.assertEqual(setup.files_of(app, "macos-universal"), [IMAGE])
        self.assertEqual(setup.files_of(APP, "macos-universal"), [IMAGE, PACKAGE])

    def test_a_changed_file_is_refused(self):
        with self.assertRaisesRegex(ValueError, "damaged"):
            self.fetched(b"bad", one="macos-intel.tar.gz")

    def test_the_mac_side(self):
        sent = []
        with patch.object(own_macs, "gh", lambda *words: sent.append(words)):
            with patch.object(own_macs, "release", return_value=None):
                own_macs.start(APP, "a/b", "macos-intel")
                with self.assertRaisesRegex(ValueError, "linux-x64"):
                    own_macs.start(APP, "a/b", "linux-x64")
            self.assertEqual(sent.pop()[:3], ("release", "create", "TestWiz-abc"))
            with patch.object(own_macs, "release", return_value=([], {})):
                own_macs.start(APP, "a/b", "macos-intel")
            self.assertEqual(sent, [])
            own_macs.send(APP, "a/b", "macos-intel")
            self.assertEqual(sent.pop()[3], "macos-intel.failed")
            Path("dist", INTEL).write_text("x")
            own_macs.send(APP, "a/b", "macos-intel")
            self.assertEqual(sent.pop()[3], str(Path("dist", INTEL)))


if __name__ == "__main__":
    unittest.main()
