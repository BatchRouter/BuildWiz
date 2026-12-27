import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sign

SUMS = b"11  A.zip\n"


class SignTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.key, self.public = self.make("key")

    def make(self, name):
        path = self.root / name
        sign.openssl("genpkey", "-algorithm", "ed25519", "-out", path)
        return path.read_text(), sign.public(path)

    def passes(self, signature, message):
        der, text, signed = (self.root / name for name in ("public", "message", "signed"))
        der.write_bytes(sign.BEFORE + bytes.fromhex(self.public))
        text.write_bytes(message)
        signed.write_bytes(bytes.fromhex(signature))
        try:
            sign.openssl("pkeyutl", "-verify", "-rawin", "-pubin", "-keyform", "DER", "-inkey", der, "-in", text, "-sigfile", signed)
        except ValueError:
            return False
        return True

    def test_the_signature_counts_for_one_app_version_and_list(self):
        made = sign.signature("TestWiz", "1.2.3", SUMS, self.key, self.public)
        self.assertEqual(len(made), 128)
        self.assertTrue(self.passes(made, b"TestWiz 1.2.3\n" + SUMS))
        for other in (b"TestWiz 1.2.4\n" + SUMS, b"OtherWiz 1.2.3\n" + SUMS, b"TestWiz 1.2.3\n" + SUMS.replace(b"11", b"12")):
            self.assertFalse(self.passes(made, other))

    def test_the_apps_get_what_they_expect(self):
        # ShellWiz checks this same signature in its own tests, in src/renew/signed.rs.
        key = base64.b64encode(bytes.fromhex("302e020100300506032b657004220420") + bytes([7] * 32)).decode()
        made = sign.signature("ShellWiz", "0.1.18", b"11" * 32 + b"  A.zip\n", f"-----BEGIN PRIVATE KEY-----\n{key}\n-----END PRIVATE KEY-----\n",
                              "ea4a6c63e29c520abef5507b132ec5f9954776aebebe7b92421eea691446d22c")
        self.assertEqual(made, "58332d5eb2ce146a11c6c15dc3a23518f6287b3f5973a58ba50cd8382fa8cf40"
                               "3f0a1228655c36d23d76038e8d15bf649fe29baf0c79a84a77471dd33423bf01")

    def test_a_key_that_the_app_does_not_know_is_refused(self):
        other, _ = self.make("other")
        with self.assertRaisesRegex(ValueError, "is not the key"):
            sign.signature("TestWiz", "1.2.3", SUMS, other, self.public)

    def test_a_release_gets_the_file(self):
        (self.root / "SHA256SUMS").write_bytes(SUMS)
        app = {"name": "TestWiz", "release-key": self.public}
        with patch.dict(os.environ, {sign.SECRET: self.key}):
            sign.release(app, "1.2.3", self.root)
        text = (self.root / sign.SIGNATURE).read_text()
        self.assertTrue(self.passes(text.strip(), b"TestWiz 1.2.3\n" + SUMS))
        with patch.dict(os.environ, {sign.SECRET: ""}), self.assertRaisesRegex(ValueError, "is missing"):
            sign.release(app, "1.2.3", self.root)

    def new_key(self, rules="", secrets=""):
        """Runs new-key against a GitHub that only writes down what it is asked."""
        asked = []

        def github(*arguments, text=None):
            asked.append((arguments, text))
            if arguments[0] == "repo":
                return '{"nameWithOwner": "example/test"}'
            if arguments[:2] == ("secret", "list"):
                return secrets
            return rules if any("policies" in part for part in arguments) else ""

        with patch.object(sign, "github", github):
            return sign.new_key(self.root / "backup"), asked

    def test_a_new_key_goes_to_github_and_only_its_public_half_is_shown(self):
        shown, asked = self.new_key()
        backup = (self.root / "backup").read_text()
        self.assertIn(f'release-key = "{sign.public(self.root / "backup")}"', shown)
        self.assertNotIn(backup.splitlines()[1], shown)
        *before, (arguments, text) = asked
        self.assertEqual(arguments[:5], ("secret", "set", sign.SECRET, "--env", sign.ENVIRONMENT))
        self.assertEqual(text, backup)
        # It is closed for everything but version tags before the key goes in.
        self.assertEqual(before[-1][0][-4:], ("-f", "name=v*", "-f", "type=tag"))
        with self.assertRaisesRegex(ValueError, "is there already"):
            self.new_key()

    def test_a_new_key_never_replaces_one_or_goes_where_a_branch_can_read_it(self):
        for wrong, message in (({"secrets": sign.SECRET}, "already"), ({"rules": "branch dev"}, "also opens for branch dev")):
            with self.assertRaisesRegex(ValueError, message):
                self.new_key(**wrong)
            self.assertFalse((self.root / "backup").exists())


if __name__ == "__main__":
    unittest.main()
