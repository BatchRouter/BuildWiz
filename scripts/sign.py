#!/usr/bin/env python3
"""Signs the checksums of a release, so an app that updates itself knows that it comes from you.

    sign.py new-key <backup file>   makes a key, gives it to GitHub and keeps a copy in that file
    sign.py release <version>       writes dist/RELEASE.sig, with the key in RELEASE_KEY

The app's name and the version are signed too. File names are the same in every release, and an old
one must not pass for a new one. The signature is Ed25519 over "<name> <version>\\n" and the list.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import app as setup

ENVIRONMENT, SECRET, SIGNATURE = "release", "RELEASE_KEY", "RELEASE.sig"
# What stands before the 32 bytes of an Ed25519 key in its usual file.
BEFORE = bytes.fromhex("302a300506032b6570032100")


def openssl(*arguments):
    # Git for Windows brings one that is not on the PATH of PowerShell.
    git = Path(shutil.which("git") or "git").resolve()
    beside = [str(folder / "usr/bin/openssl.exe") for folder in git.parents[:3]]
    tool = next(filter(None, map(shutil.which, ["openssl", *beside])), None)
    if not tool:
        raise ValueError("openssl is missing. It comes with Git")
    done = subprocess.run([tool, *map(str, arguments)], capture_output=True)
    if done.returncode:
        raise ValueError(f"openssl {arguments[0]} failed: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def public(key):
    """The public half of the key in that file, as the app knows it."""
    found = openssl("pkey", "-in", key, "-pubout", "-outform", "DER")
    if not found.startswith(BEFORE) or len(found) != len(BEFORE) + 32:
        raise ValueError("The key must be an Ed25519 key")
    return found[len(BEFORE):].hex()


def signature(name, version, sums, key, expected):
    """The signature in hex. A key that is not the app's own one is refused, because no copy would take the release."""
    with tempfile.TemporaryDirectory() as folder:  # Only this account can read it.
        private, message, signed = (Path(folder) / part for part in ("key", "message", "signature"))
        private.write_text(key, encoding="ascii", newline="\n")
        if public(private) != expected:
            raise ValueError(f"{SECRET} is not the key that release-key in packaging/app.toml names")
        message.write_bytes(f"{name} {version}\n".encode() + sums)
        openssl("pkeyutl", "-sign", "-rawin", "-inkey", private, "-in", message, "-out", signed)
        return signed.read_bytes().hex()


def release(app, version, dist):
    key = os.environ.get(SECRET, "").strip()
    if not key:
        raise ValueError(f"{SECRET} is missing in the environment {ENVIRONMENT}, or the app's workflow has no secrets: inherit")
    sums = (dist / setup.checksums(app)).read_bytes()
    (dist / SIGNATURE).write_text(signature(app["name"], version, sums, key + "\n", app["release-key"]) + "\n", encoding="ascii", newline="\n")


def github(*arguments, text=None):
    return subprocess.run(["gh", *arguments], check=True, capture_output=True, text=True, input=text).stdout


def new_key(backup):
    """The environment opens for version tags alone, so no branch and no pull request can read the key."""
    backup = Path(backup).expanduser().resolve()
    if backup.exists():
        raise ValueError(f"{backup} is there already. An app that knows its key takes no other one")
    repository = json.loads(github("repo", "view", "--json", "nameWithOwner"))["nameWithOwner"]
    place = f"repos/{repository}/environments/{ENVIRONMENT}"
    if SECRET in github("secret", "list", "--repo", repository, "--json", "name") or \
            ENVIRONMENT in github("api", f"repos/{repository}/environments", "--jq", ".environments[].name").split() and \
            SECRET in github("secret", "list", "--env", ENVIRONMENT, "--repo", repository, "--json", "name"):
        raise ValueError(f"{repository} has a {SECRET} already")
    github("api", "-X", "PUT", place, "--input", "-",
           text=json.dumps({"deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}}))
    rules = github("api", f"{place}/deployment-branch-policies", "--jq", '.branch_policies[] | .type + " " + .name').splitlines()
    if rules not in ([], ["tag v*"]):
        raise ValueError(f"The environment {ENVIRONMENT} also opens for {', '.join(rules)}")
    if not rules:
        github("api", "-X", "POST", f"{place}/deployment-branch-policies", "-f", "name=v*", "-f", "type=tag")
    os.close(os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    openssl("genpkey", "-algorithm", "ed25519", "-out", backup)
    github("secret", "set", SECRET, "--env", ENVIRONMENT, "--repo", repository, text=backup.read_text(encoding="ascii"))
    return (f"{repository} can sign releases now.\n\nKeep {backup} somewhere safe and away from this computer, and show it to nobody."
            f"\nWithout it a lost key cannot be replaced.\n\nThis line is public and belongs in packaging/app.toml:\nrelease-key = \"{public(backup)}\"")


if __name__ == "__main__":
    try:
        match sys.argv[1:]:
            case ["new-key", backup]:
                print(new_key(backup))
            case ["release", version]:
                release(setup.settings(), version, Path("dist"))
            case _:
                sys.exit(__doc__)
    except subprocess.CalledProcessError as error:
        sys.exit(f"gh failed: {error.stderr.strip()}")
    except (ValueError, OSError) as error:
        sys.exit(str(error))
