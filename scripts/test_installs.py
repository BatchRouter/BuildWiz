"""Tests for installs.py and the install script templates.

The behaviour tests run the made scripts against a release of stand-in files, in a home folder of
their own: install.sh on Linux and macOS, install.ps1 on Windows. Nothing is downloaded, and the
user's PATH is not touched. `python3 test_installs.py --write <folder>` writes one script of every
shape, for shellcheck and the PowerShell parser.
"""

import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import app
import installs

REPOSITORY = "https://github.com/example/testwiz"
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
# The shapes an app can have: what goes before [linux], and the [install] table.
SHAPES = {
    "window": ("", ""),
    "preview": ("preview = true\n", ""),
    "helper": ("", '[install]\nafter = "--get-helper"\nafter-failed = "TestWiz tries again, when you open it."\n'),
    "with-commands": ('commands = ["testwiz-scan", "tw"]\n', '[macos]\napp-in-archive = true\neach-processor = [".dmg"]\n'
                      '[install]\nmacos = "dmg"\noptional = ["tw"]\n'),
    "terminal": ('commands = ["tw"]\nwindow = "testwiz-desktop"\narchives = "testwiz-{version}-{target}"\n',
                 '[test]\ndesktop-command = "tw desktop"\n'),
    "terminal-app": ('commands = ["tw"]\nwindow = "testwiz-desktop"\narchives = "testwiz-{version}-{target}"\n',
                     '[macos]\napp-in-archive = true\n[test]\ndesktop-command = "tw desktop"\n'
                     '[install]\npath = true\nmenu-entry = true\noldest = "0.3.0"\noptional = ["tw"]\n'
                     'shortcut-minimized = true\nshortcut-in-home = true\n'),
    "portable": ('commands = ["tw"]\nwindow = "testwiz-desktop"\n',
                 '[install]\nportable = true\nmacos = "universal"\noptional = ["testwiz-desktop"]\n'),
}


def make(folder, shape="window"):
    """An app of that shape, in that folder."""
    before, after = SHAPES[shape]
    (folder / "packaging").mkdir(parents=True, exist_ok=True)
    own = '[own]\nlinux = ["x"]\nmacos = ["x"]\nwindows = ["x"]\nuniversal = ["x"]\n' if shape == "portable" else ""
    text = SETTINGS.replace("[linux]", before + "[linux]") + after + own
    (folder / "packaging/app.toml").write_text(text, encoding="utf-8")
    (folder / "Cargo.toml").write_text(f'[package]\nversion = "1.2.3"\nrepository = "{REPOSITORY}"\n', encoding="utf-8")
    return app.settings(folder)


class Test(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        # Windows writes the long form of a path, and RUNNER~1 is a short one.
        self.place = Path(folder.name).resolve()
        self.root = self.place / "app"


class GeneratorTest(Test):
    def test_every_shape_makes_both_scripts(self):
        for shape in SHAPES:
            with self.subTest(shape=shape):
                found = make(self.root, shape)
                for maker in installs.MAKERS.values():
                    text = maker(found, REPOSITORY)
                    self.assertTrue(text.isascii())
                    for left in "@@", "\n#:":
                        self.assertNotIn(left, text)

    def test_values_cannot_become_code(self):
        self.assertEqual(installs.sh("a'$(b)"), "'a'\\''$(b)'")
        self.assertEqual(installs.ps("a'$(b)"), "'a''$(b)'")
        with self.assertRaisesRegex(ValueError, "plain ASCII"):
            installs.ps("a\u2019; Remove-Item x")
        make(self.root)
        for text, message in {
            '[install]\nafter = "--x; rm -rf ~"\n': "install.after must be",
            '[install]\nafter-failed = "$(rm)"\n': "install.after-failed can only",
            "[install]\nafter-failed = \"it's\"\n": "install.after-failed can only",
            '[install]\noldest = "1; x"\n': "install.oldest must be",
            '[install]\nmacos = "pkg"\n': "install.macos can be",
            '[install]\noptional = ["other"]\n': "install.optional can only",
            '[install]\npaht = true\n': "unknown settings: install.paht",
            '[test]\ndesktop-command = "testwiz $(x)"\n': "plain words",
        }.items():
            (self.root / "packaging/app.toml").write_text(SETTINGS + text)
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, message):
                app.settings(self.root)

    def test_an_app_that_no_template_fits_is_refused(self):
        make(self.root)
        (self.root / "packaging/app.toml").write_text(SETTINGS + '[aliases]\nolder = "testwiz"\n')
        with self.assertRaisesRegex(ValueError, "older program names"):
            installs.shell(app.settings(self.root), REPOSITORY)
        (self.root / "packaging/app.toml").write_text('archives = "testwiz-{version}-{target}"\n' + SETTINGS)
        for maker, words in (installs.shell, "takes a version tag"), (installs.powershell, None):
            if words:
                with self.assertRaisesRegex(ValueError, words):
                    maker(app.settings(self.root), REPOSITORY)
            else:  # The setup program has no version in its name.
                maker(app.settings(self.root), REPOSITORY)

    def test_the_apps_own_script_wins(self):
        found = make(self.root)
        made = installs.script(found, "install.sh", self.root)
        self.assertEqual(made, self.root / "target/install-scripts/install.sh")
        (self.root / "scripts").mkdir()
        (self.root / "scripts/install.sh").write_bytes(b"own\n")
        self.assertEqual(installs.script(found, "install.sh", self.root), self.root / "scripts/install.sh")
        written = installs.write_all(found, self.place / "site", self.root)
        self.assertEqual([path.name for path in written], ["install.ps1", "install.sh"])
        self.assertEqual((self.place / "site/install.sh").read_bytes(), b"own\n")

    def test_the_command_for_a_website(self):
        make(self.root)
        subprocess.run([sys.executable, "-B", Path(app.__file__), "scripts", self.place / "site"],
                       cwd=self.root, check=True, capture_output=True)
        self.assertEqual({path.name for path in (self.place / "site").iterdir()}, {"install.ps1", "install.sh"})


CURL = """#!/bin/sh
out= url= last=
for word do
    case "$last" in --output) out=$word ;; esac
    case "$word" in https://*) url=$word ;; esac
    last=$word
done
case "$url" in https://github.com/example/testwiz/releases/*) cp "$TEST_WEB/${url##*/}" "$out" ;; *) exit 22 ;; esac
"""
# Fails once for one program, as a full disk would.
MOVE = """#!/bin/sh
for last do :; done
if [ "$last" = "${TEST_LOCKED:-}" ] && mkdir "$TEST_WEB/moved" 2>/dev/null; then exit 1; fi
exec /bin/mv "$@"
"""
MAC = {
    "uname": '#!/bin/sh\ncase "${1:-}" in -m) echo arm64 ;; *) echo Darwin ;; esac\n',
    "ditto": '#!/bin/sh\ncp -R "$1" "$2"\n',
    "codesign": "#!/bin/sh\nexit 0\n",
    "PlistBuddy": '#!/bin/sh\ncat "$3.id"\n',
}


@unittest.skipIf(os.name == "nt", "install.sh is for Linux and macOS")
class ShellTest(Test):
    def release(self, shape, mac=False, version="1.2.3"):
        """Stand-in files of a release, and the made script."""
        self.found = make(self.root, shape)
        self.web, tools = self.place / "web", self.place / "tools"
        self.home, self.bin = self.place / "a $home", self.place / "a $home/.local/bin"
        for folder in self.web, tools, self.home:
            folder.mkdir(exist_ok=True)
        for tool, text in {"curl": CURL, "mv": MOVE, "update-desktop-database": "#!/bin/sh\n", **(MAC if mac else {})}.items():
            (tools / tool).write_text(text)
            (tools / tool).chmod(0o755)
        self.environment = {"HOME": str(self.home), "PATH": f"{tools}:/usr/bin:/bin", "TEST_WEB": str(self.web)}
        kind = "macos" if mac else "linux"
        system = "macos-apple-silicon" if mac else "linux-x64"
        bundle = "TestWiz.app/Contents/" if mac and not app.flat(self.found) else ""
        entries = {(bundle and bundle + "MacOS/") + name: f"#!/bin/sh\necho '{name} {version}'\n"
                   for name in app.programs(self.found, kind)}
        if bundle:
            entries[bundle + "Info.plist.id"] = "com.example.TestWiz\n"
        else:
            entries |= {"LICENSE": "license", "THIRD-PARTY-NOTICES.txt": "notices"}
        if not mac:
            entries["com.example.TestWiz.desktop"] = "[Desktop Entry]\nName=TestWiz\nType=Application\nExec=testwiz\n"
            entries["com.example.TestWiz.svg"] = "<svg/>"
        if shape == "portable" and mac:
            name = "testwiz-macos-universal.tar.gz"
        else:
            name = installs.asset(self.found, "archives", system).replace("{version}", version) + ".tar.gz"
        with tarfile.open(self.web / name, "w:gz") as archive:
            for path, text in entries.items():
                member = tarfile.TarInfo(path)
                member.size, member.mode = len(text), 0o755
                archive.addfile(member, io.BytesIO(text.encode()))
        (self.web / "SHA256SUMS").write_text(f"{hashlib.sha256((self.web / name).read_bytes()).hexdigest()}  {name}\n")
        self.name = name
        self.text = installs.shell(self.found, REPOSITORY).replace("/usr/libexec/PlistBuddy", "PlistBuddy")
        self.script = self.place / "install.sh"
        self.script.write_text(self.text)

    def run_script(self, *words, **more):
        return subprocess.run(["sh", self.script, *words], env=self.environment | more, capture_output=True,
                              text=True, timeout=60)

    def installs(self, *words):
        done = self.run_script(*words)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def everything(self):
        return {str(path.relative_to(self.home)): os.readlink(path) if path.is_symlink() else
                path.read_bytes() if path.is_file() else None for path in self.home.rglob("*")}

    def refuses(self, message, *words, **more):
        before = self.everything()
        done = self.run_script(*words, **more)
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertIn(message, done.stderr)
        self.assertEqual(self.everything(), before)

    def test_a_download_cut_in_the_last_line_runs_nothing(self):
        template = (Path(installs.__file__).parent / "install/install.sh.in").read_text(encoding="utf-8")
        start, end = template.rsplit("\n}\n", 1)
        self.assertIn("\nmain() {\n", start)
        for cut in range(len(end.rstrip()) + 1):
            with self.subTest(cut=cut):
                script = "main() {\n    echo ran\n}\n" + end.rstrip()[:cut]
                done = subprocess.run(["sh", "-c", script, "sh", "--uninstall"], capture_output=True, text=True)
                whole = cut == len(end.rstrip())
                self.assertEqual("ran\n" if whole else "", done.stdout)

    @unittest.skipUnless(sys.platform == "linux" and os.uname().machine == "x86_64"
                         and shutil.which("desktop-file-validate"), "requires the Linux x64 package tools")
    def test_package_check_finds_the_newest_preview_offline(self):
        self.release("preview")
        check = Path(installs.__file__).parent / "test-install.sh"
        (self.web / "SHA256SUMS").unlink()
        environment = dict(os.environ, APP_REPOSITORY=REPOSITORY, APP_CHECKSUMS="SHA256SUMS",
                           APP_INSTALLER_USES_NETWORK="", APP_INSTALL_SH=str(self.script),
                           APP_ROOT=str(self.root), APP_SLUG="testwiz", APP_ID="com.example.TestWiz")
        run = subprocess.run(["bash", check, "1.2.3", self.web], env=environment, timeout=60,
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("install.sh passed.", run.stdout)

    def test_an_app_with_a_window(self):
        self.release("window")
        for part in self.text.count("\n") // 2, self.text.count("\n") - 1:
            subprocess.run(["sh"], input="\n".join(self.text.split("\n")[:part]), env=self.environment,
                           capture_output=True, text=True, timeout=60)
            self.assertEqual(self.everything(), {})
        self.assertIn("TestWiz 1.2.3 is installed", self.installs())
        entry = self.home / ".local/share/applications/com.example.TestWiz.desktop"
        self.assertIn('Exec="', entry.read_text())
        self.assertTrue((self.home / ".local/share/doc/testwiz/LICENSE").is_file())
        self.installs("--version", "v1.2.3")
        self.assertEqual(sorted(path.name for path in self.bin.iterdir()), ["testwiz"])
        self.refuses("Write the version like", "--version", "v1.2.3/../x")
        self.refuses("Usage", "--other")
        (self.bin / "testwiz").write_text("#!/bin/sh\necho other 1\n")
        self.refuses("unrelated program")
        (self.bin / "testwiz").unlink()
        (self.web / self.name).write_bytes(b"damaged")
        self.refuses(f"Checksum mismatch for {self.name}")

    def test_the_step_after_the_install(self):
        self.release("helper")
        # The stand-in program knows the option and says its version.
        self.assertIn("testwiz 1.2.3", self.installs())

    def test_a_release_without_a_command(self):
        self.release("with-commands")
        self.installs()
        self.assertEqual(sorted(path.name for path in self.bin.iterdir()), ["testwiz", "testwiz-scan", "tw"])

    def test_commands_with_a_version_tag(self):
        self.release("terminal")
        self.refuses("Usage")
        self.assertIn(f"Installed {self.bin / 'tw'}", self.installs("v1.2.3"))
        self.assertEqual(sorted(path.name for path in self.bin.iterdir()), ["testwiz", "tw"])
        self.assertFalse((self.home / ".local/share").exists())
        for name in "testwiz", "tw":
            (self.bin / name).write_text(f"#!/bin/sh\necho '{name} 0.0.0'\n")
        for name in "testwiz", "tw":
            shutil.rmtree(self.web / "moved", ignore_errors=True)
            self.refuses("", "v1.2.3", TEST_LOCKED=str(self.bin / name))
        (self.bin / "tw").unlink()
        (self.bin / "tw").symlink_to("/bin/true")
        self.refuses("unrelated command", "v1.2.3")
        # What older releases left: the second name as a link to the first one beside it.
        (self.bin / "tw").unlink()
        (self.bin / "tw").symlink_to("testwiz")
        self.installs("v1.2.3")
        self.assertFalse((self.bin / "tw").is_symlink())
        self.assertFalse((self.bin / "testwiz").is_symlink())
        # The program that the link points at still has to be the app's own.
        (self.bin / "tw").unlink()
        (self.bin / "tw").symlink_to("testwiz")
        (self.bin / "testwiz").write_text("#!/bin/sh\necho 'other 1.0'\n")
        self.refuses("unrelated program", "v1.2.3")

    def test_an_old_release(self):
        self.release("terminal-app")
        self.refuses("needs TestWiz 0.3.0 or later", "v0.2.9")
        self.installs("v1.2.3")
        entry = (self.home / ".local/share/applications/com.example.TestWiz.desktop").read_text()
        self.assertIn('tw" desktop\n', entry)

    def test_a_portable_app(self):
        self.release("portable")
        self.installs()
        self.assertEqual(sorted(path.name for path in self.bin.iterdir()), ["testwiz-desktop", "tw"])
        self.assertTrue((self.home / ".local/share/doc/testwiz/LICENSE").is_file())

    def test_an_app_for_a_mac(self):
        self.release("terminal-app", mac=True)
        for _ in "new", "update":
            self.installs("v1.2.3")
            program = self.home / "Applications/TestWiz.app/Contents/MacOS/tw"
            self.assertEqual(os.readlink(self.bin / "tw"), str(program))
        self.assertEqual(sorted(path.name for path in (self.home / "Applications").iterdir()), ["TestWiz.app"])
        (self.home / "Applications/TestWiz.app/Contents/Info.plist.id").write_text("com.example.Other\n")
        self.refuses("unrelated application", "v1.2.3")


HARNESS = r"""
$ErrorActionPreference = 'Stop'
function Get-TestFile([string] $Url, [string] $Out) {
    if ($Url -notlike 'https://github.com/example/testwiz/releases/*') { throw "Unexpected address $Url" }
    Copy-Item -LiteralPath (Join-Path $env:TEST_WEB ($Url -split '/')[-1]) -Destination $Out
}
function curl.exe { Get-TestFile $args[-1] $args[-2]; $global:LASTEXITCODE = 0 }
function Invoke-WebRequest { param([switch] $UseBasicParsing, [string] $Uri, [string] $OutFile) Get-TestFile $Uri $OutFile }
function Start-Process {
    param([string] $FilePath, [object[]] $ArgumentList, [switch] $Wait, [switch] $PassThru, $WindowStyle)
    Write-Output "setup $(Split-Path $FilePath -Leaf) $ArgumentList" | Out-Host
    [pscustomobject]@{ ExitCode = 0 }
}
# Never the real registry: a computer can have the app of that name.
function Get-ItemProperty { }
$testLock = if ($env:TEST_LOCKED) { [IO.File]::Open($env:TEST_LOCKED, 'Open', 'Read', 'Read') }
$testWords = @()
if ($env:TEST_TAG) { $testWords += $env:TEST_TAG }
$testMore = @{}
$testKnown = (Get-Command $env:TEST_SCRIPT).Parameters
if ($testKnown -and $testKnown.ContainsKey('NoPath')) { $testMore.NoPath = $true }
if ($testKnown -and $testKnown.ContainsKey('NoPathUpdate')) { $testMore.NoPathUpdate = $true }
try { & $env:TEST_SCRIPT @testWords @testMore } finally { if ($testLock) { $testLock.Dispose() } }
"""


PROCESSOR = "arm64" if os.environ.get("PROCESSOR_ARCHITECTURE") == "ARM64" else "x64"


@unittest.skipUnless(os.name == "nt", "install.ps1 is for Windows")
class PowerShellTest(Test):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.programs = Path(folder.name)

    def program(self, says):
        """A small program that prints this line."""
        path = self.programs / (says.replace(" ", "-") + ".exe")
        if not path.is_file():
            code = 'public static class P { public static void Main() { System.Console.WriteLine("%s"); } }' % says
            self.powershell("-Command", f"Add-Type -TypeDefinition '{code}' -OutputType ConsoleApplication "
                            f"-OutputAssembly '{path}'", check=True)
        return path.read_bytes()

    def powershell(self, *words, check=False, env=None):
        # A PowerShell 7 that started this leaves a module path that Windows PowerShell cannot use.
        env = {key: value for key, value in (env or os.environ).items() if key.upper() != "PSMODULEPATH"}
        return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", *map(str, words)],
                              env=env, capture_output=True, text=True, timeout=120, check=check)

    def release(self, shape):
        self.found = make(self.root, shape)
        web, self.home = self.place / "web", self.place / "home"
        for folder in web, self.home / "temp":
            folder.mkdir(parents=True)
        zipped = shape in ("terminal", "terminal-app", "portable")
        if zipped:
            name = installs.asset(self.found, "archives", f"windows-{PROCESSOR}").replace("{version}", "1.2.3") + ".zip"
            with zipfile.ZipFile(web / name, "w") as archive:
                for program in app.programs(self.found, "windows"):
                    archive.writestr(f"{program}.exe", self.program(f"{program} 1.2.3"))
                archive.writestr("notices/a.txt", "a")
        else:
            name = f"testwiz-windows-{PROCESSOR}-setup.exe"
            (web / name).write_text("setup")
        (web / "SHA256SUMS").write_text(f"{hashlib.sha256((web / name).read_bytes()).hexdigest()}  {name}\n", newline="\n")
        self.web, self.name = web, name
        (self.place / "harness.ps1").write_text(HARNESS)
        (self.place / "install.ps1").write_text(installs.powershell(self.found, REPOSITORY))
        self.environment = os.environ | {
            "LOCALAPPDATA": str(self.home / "local"), "APPDATA": str(self.home / "roaming"), "USERPROFILE": str(self.home),
            "TEMP": str(self.home / "temp"), "TMP": str(self.home / "temp"),
            "TESTWIZ_VERSION": "", "TESTWIZ_INSTALL_DIR": "",
            "TEST_WEB": str(web), "TEST_SCRIPT": str(self.place / "install.ps1"),
            "TEST_TAG": "v1.2.3" if shape.startswith("terminal") else "",
        }

    def run_script(self, **more):
        return self.powershell("-File", self.place / "harness.ps1", env=self.environment | more)

    def installs(self):
        done = self.run_script()
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def everything(self):
        return {str(path.relative_to(self.home)): path.read_bytes() for path in (self.home / "local").rglob("*") if path.is_file()}

    def refuses(self, message, **more):
        before = self.everything()
        done = self.run_script(**more)
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertIn(message, " ".join(done.stderr.split()))
        self.assertEqual(self.everything(), before)
        self.assertEqual([path.name for path in (self.home / "temp").glob("testwiz-*")], [])

    def test_the_setup_program(self):
        self.release("window")
        self.assertIn(f"setup {self.name} /VERYSILENT", self.installs())
        (self.web / self.name).write_text("damaged")
        self.refuses("damaged")

    def check_zip(self, shape, directory, names):
        self.release(shape)
        self.installs()
        self.installs()
        place = self.home / "local" / directory
        self.assertEqual(sorted(path.name for path in place.glob("*.exe")), names)
        self.assertEqual([path.name for path in place.glob(".install*")], [])
        for name in names:
            (place / name).write_bytes(self.program(f"{Path(name).stem} 0.0.0"))
        for name in names:
            self.refuses("", TEST_LOCKED=str(place / name))
        (self.web / self.name).write_bytes(b"damaged")
        self.refuses("Checksum mismatch for")

    def test_commands_with_a_version_tag(self):
        self.check_zip("terminal", "TestWiz", ["testwiz.exe", "tw.exe"])
        self.assertTrue((self.home / "roaming/Microsoft/Windows/Start Menu/Programs/TestWiz.lnk").is_file())

    def test_a_portable_app(self):
        self.check_zip("portable", "Programs/TestWiz", ["testwiz-desktop.exe", "tw.exe"])


def samples(folder):
    """One script of every shape."""
    with tempfile.TemporaryDirectory() as place:
        for shape in SHAPES:
            found = make(Path(place, shape), shape)
            Path(folder).mkdir(parents=True, exist_ok=True)
            for name, maker in installs.MAKERS.items():
                Path(folder, f"{shape}-{name}").write_text(maker(found, REPOSITORY), encoding="ascii", newline="\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--write"]:
        samples(sys.argv[2])
    else:
        unittest.main()
