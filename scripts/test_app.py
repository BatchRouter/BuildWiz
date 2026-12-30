import hashlib
import io
import json
import os
import plistlib
import subprocess
import sys
import struct
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import app
import check_commands
import downloads
import ewz
import files
import mcpb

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

    def test_release_checksums_are_repeatable(self):
        dist = self.root / "dist"
        dist.mkdir()
        for name in ("b.zip", "a.ewz"):
            (dist / name).write_bytes(name.encode())
        expected = b"".join(hashlib.sha256(name).hexdigest().encode() + b"  " + name + b"\n"
                            for name in (b"a.ewz", b"b.zip"))
        for _ in range(2):
            self.assertEqual(files.write_checksums(dist, "SHA256SUMS.txt"), 2)
            self.assertEqual((dist / "SHA256SUMS.txt").read_bytes(), expected)
        with patch.object(hashlib, "file_digest", side_effect=[hashlib.sha256(b"changed"), OSError("read failed")]):
            with self.assertRaisesRegex(OSError, "read failed"):
                files.write_checksums(dist, "SHA256SUMS.txt")
        self.assertEqual((dist / "SHA256SUMS.txt").read_bytes(), expected)
        self.assertEqual({path.name for path in dist.iterdir()}, {"a.ewz", "b.zip", "SHA256SUMS.txt"})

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
            'commands = ["tw; rm"]\n' + SETTINGS: "not a program name",
            'window = "../tw"\n' + SETTINGS: "not a program name",
            'archives = "testwiz-{version}"\n' + SETTINGS: "with {target} or {system} in it",
            'archives = "a/{target}"\n' + SETTINGS: "with {target} or {system} in it",
            SETTINGS.replace("[windows]", "[windows]\narchives = 'testwiz'"): "windows.archives must be",
            SETTINGS.replace("[linux]", "[linux]\nubuntu = '20.04'"): "linux.ubuntu can be",
            SETTINGS + 'program = "../TestWiz.exe"\n': "windows.program must be",
            SETTINGS + 'ewz-program = "TestWiz"\n': "windows.ewz-program must be",
            SETTINGS.replace('[linux]\ncategories = "Utility;"\n', ""): "needs linux.categories",
            SETTINGS + '[aliases]\nolder = "other"\n': "aliases needs .* older",
            SETTINGS + '[aliases]\ntestwiz = "testwiz"\n': "aliases needs .* testwiz",
            SETTINGS + '[aliases]\n"a b" = "testwiz"\n': "not a program name",
            'checksums = "sums.txt"\n' + SETTINGS: "must start with SHA256SUMS",
            'release-key = "BEGIN PRIVATE KEY"\n' + SETTINGS: "release-key must be the public key",
            SETTINGS + '[macos]\neach-processor = [".zip"]\n': "each-processor can have",
            SETTINGS + '[test]\nalso = ["bsd"]\n': "test.also can have",
            SETTINGS + '\n[test]\ndesktop-command = "tw desktop"\n': "one of the commands",
            'leave-out = "pkg"\n' + SETTINGS: "must be a list",
            'preview = "yes"\n' + SETTINGS: "preview in .* must be",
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

    def recipe(self, found, **inside):
        """The recipe and its folder, from archives that hold these files on each kind of system."""
        dist, work = self.root / "dist", self.root / "work"
        dist.mkdir()
        for system in app.SYSTEMS:
            names, path = inside[system.split("-")[0]], dist / app.archive(found, system)
            if path.suffix == ".zip":
                with zipfile.ZipFile(path, "w") as file:
                    for name in names:
                        file.writestr(name, name)
            else:
                with tarfile.open(path, "w:gz") as file:
                    for name in names:
                        member = tarfile.TarInfo(name)
                        member.size, member.mode = len(name), 0o755
                        file.addfile(member, io.BytesIO(name.encode()))
        return ewz.recipe(found, "1.2.3", dist, work), work

    def test_an_app_with_commands(self):
        self.write('commands = ["tw"]\nwindow = "testwiz-desktop"\narchives = "testwiz-{version}-{target}"\n' + SETTINGS)
        found = app.settings(self.root)
        self.assertEqual(app.programs(found), ["testwiz", "tw", "testwiz-desktop"])
        (self.root / "assets").mkdir()
        (self.root / "assets/testwiz.icns").write_text("icon")
        programs = app.programs(found)
        with patch.object(app, "version", return_value="1.2.3"), patch.object(app, "ROOT", self.root), \
                patch.dict(os.environ, {"MACOSX_DEPLOYMENT_TARGET": "11.0"}):
            self.assertEqual(app.archive(found, "macos-intel"), "testwiz-1.2.3-x86_64-apple-darwin.tar.gz")
            self.assertEqual(app.archive(found, "windows-x64"), "testwiz-1.2.3-x86_64-pc-windows-msvc.zip")
            self.assertIn("testwiz-linux-x64.deb", app.files(found))
            recipe, work = self.recipe(found, linux=[*programs, "LICENSE"], macos=[*programs, "LICENSE"],
                                       windows=[f"{name}.exe" for name in programs])
        self.assertEqual({source["target"]: source["entry"] for source in recipe["sources"]}, {
            "linux-x64": "testwiz-desktop", "linux-arm64": "testwiz-desktop", "macos-arm64": "TestWiz.app",
            "macos-x64": "TestWiz.app", "windows-x64": "testwiz-desktop.exe", "windows-arm64": "testwiz-desktop.exe"})
        self.assertEqual((work / "linux-x64/ewz-cli").read_text(), "tw")
        self.assertEqual((work / "windows-x64/ewz-cli.exe").read_text(), "tw.exe")
        self.assertEqual({path.name for path in (work / "macos-x64").iterdir()}, {"TestWiz.app", "ewz-cli"})
        contents = work / "macos-x64/TestWiz.app/Contents"
        self.assertEqual({path.name for path in (contents / "MacOS").iterdir()}, set(programs))
        self.assertEqual({path.name for path in (contents / "Resources").iterdir()}, {"LICENSE", "testwiz.icns"})
        plist = plistlib.loads((contents / "Info.plist").read_bytes())
        self.assertEqual((plist["CFBundleExecutable"], plist["CFBundleIdentifier"], plist["CFBundleShortVersionString"]),
                         ("testwiz-desktop", "com.example.TestWiz", "1.2.3"))

    def test_the_table_links_every_file(self):
        self.write('mcpb = "packaging/mcpb"\n' + SETTINGS)
        settings = app.settings(self.root)
        with patch.object(app, "version", return_value="1.2.3"):
            table = downloads.table(settings, "1.2.3", "https://github.com/example/testwiz")
            (self.root / "docs/releases").mkdir(parents=True)
            for guide in "README.md", "docs/releases/1.2.3.md":
                (self.root / guide).write_text(table)
            (self.root / "dist").mkdir()
            for name in app.files(settings) | {"install.sh", "install.ps1", "SHA256SUMS"}:
                (self.root / "dist" / name).write_text("x")
            self.assertEqual(files.problems(settings, "1.2.3", self.root / "dist", self.root), [])
            self.assertLess(table.index(".ewz)"), table.index("-setup.exe"))
            left = downloads.table({**settings, "leave-out": [".deb", ".rpm"]}, "1.2.3", "https://github.com/example/testwiz")
            newest = downloads.table(settings, "1.2.3", "https://github.com/example/testwiz", latest=True)
        self.assertEqual(newest, table.replace("/download/v1.2.3/", "/latest/download/"))
        self.assertNotIn(".deb", left)
        self.assertIn("| Linux x64 |  | [AppImage]", left)

    def test_a_portable_archive_has_the_right_programs(self):
        linux = b"\x7fELF\x02\x01" + bytes(12)
        windows = b"MZ" + bytes(58) + struct.pack("<I", 64) + b"PE\0\0"
        right = {"x86_64-unknown-linux-gnu": linux + b"\x3e\x00", "aarch64-unknown-linux-gnu": linux + b"\xb7\x00",
                 "x86_64-pc-windows-msvc": windows + b"\x64\x86", "aarch64-pc-windows-msvc": windows + b"\x64\xaa",
                 "x86_64-apple-darwin": struct.pack("<II", 0xFEEDFACF, 0x01000007),
                 "aarch64-apple-darwin": struct.pack("<II", 0xFEEDFACF, 0x0100000C)}
        for target in right:
            self.assertEqual([other for other in right if check_commands.fits(right[other], target)], [target])
        path, documents = self.root / "tw.tar.gz", {"LICENSE": b"license", "THIRD-PARTY-NOTICES.txt": b"notices"}
        target = "x86_64-unknown-linux-gnu"

        def found(mode=0o755, **more):
            with tarfile.open(path, "w:gz") as file:
                for name, body in {"tw": right[target], **documents, **more}.items():
                    member = tarfile.TarInfo(name)
                    member.size, member.mode = len(body), mode
                    file.addfile(member, io.BytesIO(body))
            return check_commands.content(path, {"tw"}, target)

        self.assertEqual(found()["LICENSE"], b"license")
        for message, wrong in {"cannot run": {"mode": 0o644}, "is not for": {"tw": right["aarch64-apple-darwin"]},
                               "empty file: more": {"more": b""}, "folder": {"a/b": b"x"}}.items():
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                found(**wrong)

    def test_an_app_keeps_its_older_names(self):
        self.write('commands = ["tw"]\newz-id = "com.example.other"\narchives = "testwiz-{version}-{target}"\n'
                   'appimages = "testwiz-{version}-{target}"\n' + SETTINGS + "[macos]\napp-in-archive = true\n")
        found = app.settings(self.root)
        with patch.object(app, "version", return_value="1.2.3"), patch.object(app, "ROOT", self.root):
            self.assertLessEqual({"testwiz-1.2.3-x86_64-unknown-linux-gnu.AppImage", "testwiz-1.2.3-aarch64-unknown-linux-gnu.AppImage.zsync",
                                  "testwiz-linux-x64.deb"}, app.files(found))
            recipe, work = self.recipe(found, linux=["testwiz", "tw"], windows=["testwiz.exe", "tw.exe"],
                                       macos=["TestWiz.app/Contents/MacOS/testwiz", "TestWiz.app/Contents/MacOS/tw"])
        self.assertEqual(recipe["id"], "com.example.other")
        self.assertEqual({path.name for path in (work / "macos-x64").iterdir()}, {"TestWiz.app", "ewz-cli"})
        self.assertEqual((work / "macos-x64/ewz-cli").read_text(), "TestWiz.app/Contents/MacOS/tw")
        path = self.root / "tw.tar.gz"
        with tarfile.open(path, "w:gz") as file:
            for name, body in {"MacOS/tw": struct.pack("<II", 0xFEEDFACF, 0x01000007), "Resources/LICENSE": b"license",
                               "Resources/THIRD-PARTY-NOTICES.txt": b"notices", "Info.plist": b"plist"}.items():
                member = tarfile.TarInfo(f"TestWiz.app/Contents/{name}")
                member.size, member.mode = len(body), 0o755
                file.addfile(member, io.BytesIO(body))
        inside = check_commands.content(path, {"tw"}, "x86_64-apple-darwin", "TestWiz.app")
        self.assertEqual(inside.keys(), {"tw", "LICENSE", "THIRD-PARTY-NOTICES.txt"})

    def test_an_app_with_older_names_and_more_files(self):
        self.write('commands = ["tw"]\narchives = "testwiz-{system}"\nchecksums = "SHA256SUMS.txt"\n' + SETTINGS.replace(
            "[linux]", '[aliases]\nold = "testwiz"\nold-search = "search"\n[linux]\ncommands = ["search"]').replace(
            "[windows]", '[windows]\narchives = "testwiz-{system}-portable"')
            + '[macos]\napp-in-archive = true\neach-processor = [".dmg"]\n')
        found = app.settings(self.root)
        self.assertEqual(app.programs(found, "linux"), ["testwiz", "tw", "search"])
        self.assertEqual(app.programs(found, "macos"), ["testwiz", "tw"])
        self.assertEqual(app.aliases(found, "linux"), {"old": "testwiz", "old-search": "search"})
        self.assertEqual(app.aliases(found, "windows"), {"old": "testwiz"})
        names = app.files(found)
        self.assertLessEqual({"testwiz-linux-x64.tar.gz", "testwiz-windows-arm64-portable.zip", "testwiz-macos-intel.dmg",
                              "testwiz-macos-intel.tar.gz", "testwiz-macos-universal.pkg"}, names)
        self.assertNotIn("testwiz-macos-intel.pkg", names)
        table = downloads.table(found, "1.2.3", "https://github.com/example/testwiz")
        self.assertFalse([name for name in {*names, "SHA256SUMS.txt"} if f"/{name})" not in table and not name.endswith(".zsync")])
        dist, work = self.root / "dist", self.root / "work"
        dist.mkdir()
        with tarfile.open(dist / "testwiz-linux-x64.tar.gz", "w:gz") as file:
            for name in "testwiz", "tw", "search":
                member = tarfile.TarInfo(name)
                member.size, member.mode = len(name), 0o755
                file.addfile(member, io.BytesIO(name.encode()))
            link = tarfile.TarInfo("old")
            link.type, link.linkname = tarfile.SYMTYPE, "testwiz"
            file.addfile(link)
        ewz.recipe({**found, "systems": ["linux-x64"]}, "1.2.3", dist, work)
        self.assertFalse((work / "linux-x64/old").is_symlink())
        self.assertEqual((work / "linux-x64/old").read_text(), "testwiz")

    def test_an_app_for_windows_only(self):
        self.write('systems = ["windows-x64"]\n' + SETTINGS.replace('[linux]\ncategories = "Utility;"\n', "") + '[test]\nalso = ["linux"]\n')
        found = app.settings(self.root)
        self.assertEqual(app.scripts(found), {"install.ps1"})
        self.assertEqual(app.files(found), {"TestWiz-Setup.ewz", "testwiz-windows-x64.zip", "testwiz-windows-x64-setup.exe"})
        tests, builds = app.jobs(found)
        self.assertEqual([len(tests[kind]) for kind in ("linux", "windows", "macos")], [1, 1, 0])
        self.assertEqual([len(builds[kind]) for kind in ("linux", "windows", "macos")], [0, 1, 0])

    def test_linux_files_can_come_from_a_newer_ubuntu(self):
        for text, ending in {SETTINGS: "22.04", SETTINGS.replace("[linux]", "[linux]\nubuntu = '24.04'"): "24.04"}.items():
            self.write(text)
            builds = app.jobs(app.settings(self.root))[1]
            self.assertEqual([build["runner"] for build in builds["linux"]], [f"ubuntu-{ending}", f"ubuntu-{ending}-arm"])
            self.assertEqual(builds["windows"][0]["runner"], "windows-2022")

    def test_a_format_can_be_left_out(self):
        self.write('leave-out = [".AppImage", ".pkg", ".ewz"]\n' + SETTINGS)
        found = app.settings(self.root)
        names = app.files(found)
        self.assertIn("testwiz-macos-universal.dmg", names)
        self.assertIn("testwiz-linux-x64.deb", names)
        self.assertFalse([name for name in names if name.endswith((".AppImage", ".AppImage.zsync", ".pkg", ".ewz"))])
        self.assertEqual(len(app.files({**found, "leave-out": []})), len(names) + 6)
        with self.assertRaisesRegex(ValueError, "no file ends with"):
            app.files({**found, "leave-out": [".msi"]})

    def test_the_mcpb_has_a_program_for_each_system(self):
        self.write('mcpb = "packaging/mcpb"\n' + SETTINGS)
        found = app.settings(self.root)
        (self.root / "packaging/mcpb/server").mkdir(parents=True)
        manifest = self.root / "packaging/mcpb/manifest.json"
        manifest.write_text('{"name": "testwiz", "version": "1.2.3"}')
        (self.root / "packaging/mcpb/server/launch.sh").write_text("start")
        (self.root / "LICENSE").write_text("license")
        self.recipe(found, linux=["testwiz", *mcpb.DOCUMENTS], windows=["testwiz.exe", *mcpb.DOCUMENTS],
                    macos=["TestWiz.app/Contents/MacOS/testwiz", *(f"TestWiz.app/Contents/Resources/{name}" for name in mcpb.DOCUMENTS)])
        with patch.object(app, "ROOT", self.root):
            inside = mcpb.content(found, "1.2.3", self.root / "dist")
            self.assertEqual({name for name, (_, runs) in inside.items() if runs}, {
                "server/launch.sh", "server/x86_64-pc-windows-msvc/testwiz.exe", "server/x86_64-unknown-linux-gnu/testwiz",
                "server/aarch64-unknown-linux-gnu/testwiz", "server/x86_64-apple-darwin/testwiz", "server/aarch64-apple-darwin/testwiz"})
            self.assertEqual(len(inside), 3 + 5 * 3)
            manifest.write_text('{"name": "testwiz", "version": "1.2.2"}')
            with self.assertRaisesRegex(ValueError, "must name testwiz 1.2.3"):
                mcpb.content(found, "1.2.3", self.root / "dist")

    def test_the_ewz_has_one_program_for_each_system(self):
        found = app.settings(self.root)
        recipe, work = self.recipe(found, linux=["testwiz"], macos=["TestWiz.app/Contents/MacOS/testwiz"], windows=["testwiz.exe"])
        self.assertEqual(recipe["id"], "com.example.testwiz")
        self.assertEqual({source["target"]: source["entry"] for source in recipe["sources"]}, {
            "linux-x64": "testwiz", "linux-arm64": "testwiz", "macos-arm64": "TestWiz.app", "macos-x64": "TestWiz.app",
            "windows-x64": "testwiz.exe", "windows-arm64": "testwiz.exe"})
        for source in recipe["sources"]:
            self.assertTrue((work / source["root"] / source["entry"]).exists())

    def test_the_ewz_can_open_a_program_under_another_name(self):
        self.write(SETTINGS + 'program = "TestWiz.exe"\newz-program = "TestWiz-Preview.exe"\n')
        found = app.settings(self.root)
        recipe, work = self.recipe(found, linux=["testwiz"], macos=["TestWiz.app/Contents/MacOS/testwiz"], windows=["TestWiz.exe", "Other.exe"])
        self.assertEqual({source["entry"] for source in recipe["sources"]}, {"testwiz", "TestWiz.app", "TestWiz-Preview.exe"})
        self.assertEqual({path.name for path in (work / "windows-x64").iterdir()}, {"TestWiz-Preview.exe", "Other.exe"})
        self.assertEqual((work / "windows-x64/TestWiz-Preview.exe").read_text(), "TestWiz.exe")

    def test_the_ewz_has_only_systems_with_an_archive(self):
        self.write('leave-out = [".tar.gz"]\n' + SETTINGS)
        found = app.settings(self.root)
        inside = {"linux": ["testwiz"], "macos": ["TestWiz.app/Contents/MacOS/testwiz"], "windows": ["testwiz.exe"]}
        self.assertEqual(len(self.recipe(found, **inside)[0]["sources"]), 6)
        for system in "linux-x64", "linux-arm64":
            (self.root / "dist" / app.archive(found, system)).unlink()
        with tempfile.TemporaryDirectory() as work:
            sources = ewz.recipe(found, "1.2.3", self.root / "dist", Path(work))["sources"]
        self.assertEqual({source["target"] for source in sources}, {"macos-arm64", "macos-x64", "windows-x64", "windows-arm64"})

    def test_the_tag_is_the_version(self):
        with patch.dict(os.environ, {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v1.2.3"}):
            self.assertEqual(app.version(self.root), "1.2.3")
        with patch.dict(os.environ, {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v1.2.4"}):
            with self.assertRaisesRegex(ValueError, "not version"):
                app.version(self.root)

    def test_only_our_own_unexpired_files_are_used_again(self):
        def artifact(run, head, expired=False):
            return {"expired": expired, "workflow_run": {"id": run, "repository_id": 1, "head_repository_id": head}}

        def found(event, *artifacts, ended="success"):
            def answer(words, **more):
                return SimpleNamespace(stdout=json.dumps({"artifacts": artifacts} if "/artifacts?" in words[2] else {"conclusion": ended}))

            with patch.dict(os.environ, {"GITHUB_EVENT_NAME": event, "GITHUB_REPOSITORY": "a/b"}), \
                    patch.object(app.subprocess, "run", answer):
                return app.passed_run("abc")

        self.assertEqual(found("push", artifact(7, 1)), "7")
        self.assertEqual(found("push", artifact(5, 2), artifact(6, 1, True), artifact(7, 1)), "7")
        self.assertEqual(found("push", artifact(5, 2)), "")
        self.assertEqual(found("push"), "")
        self.assertEqual(found("workflow_dispatch", artifact(7, 1)), "")
        # A job of the app itself failed, or is still busy with the files.
        for ended in "failure", None:
            self.assertEqual(found("push", artifact(7, 1), ended=ended), "")

    def test_a_change_of_the_website_alone_needs_no_build(self):
        def git(*words):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *words], check=True, capture_output=True)

        def after(path, text):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text(text)
            git("add", "-A")
            git("commit", "-m", path)
            found = app.settings(self.root)
            return app.source(found), app.source({**found, "website": []})

        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        git("init")
        self.write('website = ["site", "docs/page.html"]\n' + SETTINGS)
        (self.root / "docs").mkdir()
        (self.root / "docs/page.html").write_text("1")
        first, first_whole = after("site/a/index.html", "1")
        second, second_whole = after("site/a/index.html", "2")
        self.assertEqual(first, second)
        self.assertNotEqual(first_whole, second_whole)
        self.assertEqual(after("docs/page.html", "2")[0], first)
        for path in "README.md", "site.txt", "docs/page.html.txt":
            changed = after(path, "1")[0]
            self.assertNotEqual(changed, first)
            first = changed

        with patch.object(app, "ROOT", self.root), patch.dict(os.environ, {"GITHUB_ACTIONS": ""}):
            app.without_website(app.settings(self.root))
            self.assertTrue(Path("site/a/index.html").exists())
            os.environ["GITHUB_ACTIONS"] = "true"
            app.without_website(app.settings(self.root))
            app.without_website(app.settings(self.root))
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), [".git", "Cargo.toml", "README.md", "docs", "packaging", "site.txt"])
        self.assertEqual([path.name for path in Path("docs").iterdir()], ["page.html.txt"])

        self.write('website = ["sites"]\n' + SETTINGS)
        with self.assertRaisesRegex(ValueError, "no file of its own"):
            app.source(app.settings(self.root))
        for wrong in "/site", "../site", ".github", ".", "packaging/linux", "C:/site", "C:site", ".git", "PACKAGING/files", r"\site", r"..\site", 42:
            self.write(f'website = {json.dumps([wrong])}\n' + SETTINGS)
            with self.assertRaisesRegex(ValueError, "website can only"):
                app.settings(self.root)

    def test_an_app_with_its_own_packaging(self):
        needed = SETTINGS.split("[linux]")[0]
        extra = ["testwiz-linux-x64-cli.tar.gz", "testwiz-windows-arm64-cli.zip", "testwiz-macos-universal.tar.gz"]
        text = f'more-jobs = true\nleave-out = [".zsync", "install.ps1"]\n{needed}[test]\nlinux = ["true"]\n[own]\nfiles = {json.dumps(extra)}\n'
        commands = {kind: f'{kind} = ["python3 {kind}.py {{system}} {{target}} {{version}}"]\n' for kind in ("linux", "macos", "windows", "universal")}
        for kind in commands:
            self.write(text + "".join(commands[name] for name in commands if name != kind))
            with self.assertRaisesRegex(ValueError, f"needs own.{kind}"):
                app.settings(self.root)
        self.write(text + "".join(commands.values()))
        found = app.settings(self.root)
        names = app.files(found)
        self.assertLessEqual({*extra, "testwiz-linux-x64.AppImage", "testwiz-macos-universal.pkg"}, names)
        self.assertFalse([name for name in names if name.endswith(".zsync")])
        self.assertEqual(app.files_of(found, "linux-x64"), sorted(name for name in names if "linux-x64" in name))
        self.assertEqual(len(app.files_of(found, "linux-x64")), 5)
        self.assertEqual({name for system in [*found["systems"], "macos-universal"] for name in app.files_of(found, system)},
                         names - {"TestWiz-Setup.ewz"})
        self.assertEqual([len(tests) for tests in app.jobs(found)[0].values()], [1, 0, 0])
        self.assertEqual(app.programs({**found, "commands": ["tw"], "window": "testwiz-desktop"}), ["tw", "testwiz-desktop"])
        table = downloads.table(found, "1.2.3", "https://github.com/example/testwiz")
        self.assertFalse([name for name in names if f"/{name})" not in table])

        ran = []
        with patch.object(app, "run", lambda *words, **more: ran.append(words[1:])), patch.object(app, "apt"), \
                patch.object(app, "rust"), patch.dict(os.environ, {"APP_VERSION": "1.2.3"}):
            self.addCleanup(os.chdir, os.getcwd())
            os.chdir(self.root)
            for step in app.build, app.pack:
                step(found, "macos", "intel")
            app.pack(found, "macos", "universal")
            with self.assertRaisesRegex(ValueError, "did not make testwiz-macos-intel.tar.gz"):
                app.check(found, "macos", "intel")
            Path("dist/testwiz-macos-intel.tar.gz").write_text("x")
            app.check(found, "macos", "intel")
        self.assertEqual(ran, [("macos.py", "macos-intel", "x86_64-apple-darwin", "1.2.3"), ("universal.py", "{system}", "{target}", "1.2.3")])

    def test_windows_programs_bring_their_runtime(self):
        with zipfile.ZipFile(self.root / "a.zip", "w") as archive:
            archive.writestr("app/good.exe", b"MZ KERNEL32.dll")
            archive.writestr("app/README.md", b"Needs no vcruntime140.dll")
            archive.writestr("app/bad.dll", b"MZ VCRUNTIME140_1.dll")
        (self.root / "b-setup.exe").write_bytes(b"MZ MSVCP140.dll")
        self.assertEqual(app.need_runtime(self.root), ["a.zip/app/bad.dll", "b-setup.exe"])

    def test_a_tag_waits_for_the_jobs_of_the_app_itself(self):
        self.write("more-jobs = true\n" + SETTINGS)
        found = app.settings(self.root)
        # The release ZIP has no Git metadata. Source hashing is tested separately.
        with patch.object(app, "source", return_value="abc"), patch.object(app, "passed_run", return_value=""), patch.object(app, "version", return_value="1.2.3"):
            with patch.dict(os.environ, {"GITHUB_REF_TYPE": "branch"}):
                self.assertIn("passed=\n", app.plan(found))
            with patch.dict(os.environ, {"GITHUB_REF_TYPE": "tag"}), self.assertRaisesRegex(ValueError, "before a release"):
                app.plan(found)

    def test_a_workspace_says_what_its_packages_share(self):
        (self.root / "Cargo.toml").write_text('[workspace.package]\nversion = "1.2.3"\nlicense = "MIT"\n')
        self.assertEqual(app.version(self.root), "1.2.3")
        (self.root / "Cargo.toml").write_text('[workspace.package]\nversion = "1.2.3"\nlicense = "MIT"\n'
                                              '[package]\nversion.workspace = true\nlicense = "ISC"\n')
        self.assertEqual((app.version(self.root), app.cargo(self.root)["license"]), ("1.2.3", "ISC"))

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
