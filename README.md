# BuildWiz

BuildWiz tests a Rust desktop app and builds every file people download, for Windows, Linux and macOS. It installs, opens and removes each package before a release goes out. The build runs on GitHub, and your app needs two small files for it. It also [publishes an app's website](#websites).

| System | Files |
| --- | --- |
| All of them | `<Name>-Setup.ewz`, `install.sh`, `install.ps1`, `SHA256SUMS` |
| Windows x64 and ARM64 | setup program, `.zip` |
| macOS | `.dmg` and `.pkg` for every Mac, `.tar.gz` for Apple silicon and for Intel |
| Linux x64 and ARM64 | `.deb`, `.rpm`, `.AppImage` with `.zsync`, `.tar.gz` |
| AI clients | `.mcpb`, for an app that is an [MCP server](#an-mcp-server) |

An app gets all of them, and can [leave some out](#settings).

The names follow `<name>-<system>-<kind>`, such as `sortwiz-linux-x64.deb`. The archives can have [names of their own](#an-app-with-commands). [ExeWiz](https://github.com/BatchRouter/ExeWiz) makes the `.ewz`, one file that installs the app on all of these systems. The programs are not signed by Apple or Microsoft.

BuildWiz also [makes the two install scripts](#install-scripts) from the app's settings.

The two files in your app are `packaging/app.toml` with its settings and `.github/workflows/build.yml`, which calls [app.yml](.github/workflows/app.yml) here. An app in a private repository can use BuildWiz in [another way](#an-app-in-a-private-repository).

[BuildWiz 1.8.5](docs/releases/1.8.5.md) includes the reusable workflows, packaging scripts and tests. For an app, pin the commit behind the tag in its workflow.

BuildWiz uses the verified ExeWiz 0.5.6 kit to package desktop apps. Repeating the release step on the same files produces the same checksum list, even when a previous list is still in the output folder.

## When it builds

A pull request and a version tag start it. A push to `dev` or `main` does not.

The same source is built once. After everything passed, the files are kept for 30 days under the id of the source tree, a hash over every file in the repository. The pull request from `dev` to `main` and the tag usually have that same tree. They then take the tested files and finish in a minute or two. When one file differs, or the files are gone, everything is built again.

An app can name its website in `packaging/app.toml`, as in `website = ["site"]`. A change there alone then takes the tested files too. The build machines delete those folders and files first, so a build fails when it needs one, for example for an icon. Name only the pages then. README and the release notes always count, because packages and releases have them.

Taking tested files leaves out one thing: a release is not tested again on machines that GitHub changed in the meantime. To do that, start the workflow by hand on the branch. It then always builds.

The Rust version is fixed in [app.py](scripts/app.py), so a new compiler arrives only with a new version of this setup.

## Add an app

1. Write `packaging/app.toml`. [SortWiz's](https://github.com/BatchRouter/SortWiz/blob/dev/packaging/app.toml) is an example of a new app, [SearchWiz's](https://github.com/BatchRouter/SearchWiz/blob/dev/packaging/app.toml) of one with several programs, and [ZipWiz's](https://github.com/BatchRouter/ZipWiz/blob/dev/packaging/app.toml) of one with packaging of its own.
2. Write `.github/workflows/build.yml`. Take the commit of the [newest version](https://github.com/BatchRouter/BuildWiz/tags):

   ```yaml
   name: Build and release
   on:
     pull_request:
       branches: [main]
     push:
       tags: ['v*']
     workflow_dispatch:
   permissions:
     contents: read
   jobs:
     app:
       uses: BatchRouter/BuildWiz/.github/workflows/app.yml@<full commit SHA> # v1.8.5
       permissions:
         actions: read
         contents: write # Only the job that publishes a tag uses it.
   ```
3. Put `<name>.svg`, `<name>.icns` and `<name>.ico` in `assets/`, and `LICENSE` and `NOTICE` in the main folder. BuildWiz makes `install.sh` and `install.ps1`. `Cargo.toml` needs `license` and the address of the GitHub `repository`.
4. Link every file in `README.md` and in `docs/releases/<version>.md`. `python3 ../BuildWiz/scripts/app.py downloads` in the app's checkout prints a table with all of them, and `downloads latest` prints it with links to the newest release. The build names each link that is missing.
5. If the build finds a crate without a license text, add the text and its revision to `packaging/third-party/sources.json` in the app. When several apps use the crate, add it to [third-party](scripts/third-party) here.

`<name> --version` has to print `<name> <version>`, and the window's title has to be the app's name. It has to open on GitHub's Windows computers, which have no graphics driver, so OpenGL alone is not enough there. The program is called `<name>` in small letters.

To release, put a tag such as `v1.2.0` on `main`. The version in `Cargo.toml` has to be the same.

### Settings

| Setting | Meaning |
| --- | --- |
| `name` | The app's name, with letters and digits only. The file names come from it. |
| `id` | A name that no other app has, such as `com.example.App`. Never change it afterwards. |
| `publisher` | Who makes the app: `Example <hello@example.com>`. |
| `publisher-url` | The publisher's website. The app's repository when left out. |
| `summary`, `description` | The short and the long text in the packages. Break the long one at about 72 characters. |
| `systems` | Leave it out for all six: `linux-x64`, `linux-arm64`, `macos-apple-silicon`, `macos-intel`, `windows-x64`, `windows-arm64`. |
| `git-libraries` | Repositories such as `example/library` that may supply libraries. Everything else has to come from crates.io. `Cargo.toml` names a full commit of each. |
| `commands`, `window`, `archives` | For [an app with commands](#an-app-with-commands). |
| `appimages`, `ewz-id`, `checksums`, `[aliases]`, `linux.replaces`, `macos.app-in-archive`, `macos.each-processor`, `windows.archives`, `windows.registry-key`, `windows.shortcut-id` | For an app that was [published before](#an-app-that-was-published-before). |
| `website` | Folders and files of the app's website, such as `["site"]`. A change in them alone [needs no new build](#when-it-builds). |
| `leave-out` | Formats this app does not publish, by the end of their names: `[".pkg", ".rpm"]`. |
| `release-key` | The public key of an app with [signed releases](#signed-releases). |
| `more-jobs` | `true` for an app that checks the files in [more jobs of its own](#more-jobs-of-your-own) before a release. |
| `[own]` | For [an app with packaging of its own](#an-app-with-packaging-of-its-own). |
| `mcpb` | For [an MCP server](#an-mcp-server). |
| `preview` | `true` publishes each release as a [preview](#previews). |
| `linux.categories` | Where the app menu shows it. An app for Linux needs it. |
| `linux.comment` | The text in the app menu, when it is not the summary. |
| `linux.section` | The section in the DEB. `utils` when left out. |
| `linux.needs` | Packages it needs besides the window libraries. The name must be the same in DEB and RPM. |
| `linux.build` | Ubuntu packages the build needs besides the usual ones. |
| `linux.ubuntu` | The Ubuntu that builds the Linux files. `22.04` when left out, so they also run on older systems. `"24.04"` is for an app that needs newer libraries. |
| `linux.commands`, `linux.features` | Programs that only Linux gets, and the Cargo features to build with there. |
| `windows.id` | A new GUID in capitals. An app for Windows needs it. Never change it afterwards: an update finds the installed copy by it. |
| `windows.after-install`, `windows.after-install-text` | What the setup starts the app with once, and the text it shows meanwhile. |
| `windows.program`, `windows.ewz-program` | For [an app with packaging of its own](#an-app-with-packaging-of-its-own). |
| `test.linux`, `test.windows`, `test.macos` | More commands to run after `cargo test`, which runs once for each kind of system. |
| `test.also` | Kinds of systems, such as `linux`, where only the tests run because the app has no files for them. |
| `test.files` | More commands to run on each system after its files in `dist` are checked, also for the app for every Mac. `{system}` stands for `linux-x64` or `macos-universal`, for example. |
| `test.install` | More commands to run on all six systems, after the packages are checked. They replace the check of `install.sh` and `install.ps1` here. `{archive}` and `{target}` stand for the archive and its Rust target. |
| `test.desktop-command`, `test.install-restores` | For [an app with commands](#an-app-with-commands). |
| `test.installer-uses-network` | `true` when `install.sh` downloads more than the app itself. |
| `install.*` | For [the install scripts](#install-scripts). |

An app can have `packaging/check-install.sh`, which gets the installed program and its home folder, and `packaging/check-install.ps1` to check more after an install. Files in `packaging/linux/share` go to `/usr/share`, and to `share` in the Linux archive together with the menu entry and the icon. A menu entry there replaces the one that is made from the settings. `packaging/windows/setup.iss` adds sections to the setup.

On Linux, `bash "$BUILDWIZ/linux/window.sh" "^Name$" <program>` checks that a program opens its window, and on Windows `pwsh "$BUILDWIZ/windows/window.ps1" <program>` does. The comments at the top of [test-install.sh](scripts/test-install.sh) and [test.ps1](scripts/windows/test.ps1) say what they get.

### Install scripts

BuildWiz makes `install.sh` and `install.ps1` from [one template each](scripts/install) and the app's `packaging/app.toml`, and adds them to each release. An app keeps none of its own. Without more settings:

- An app with `test.desktop-command` gets scripts that take a version tag, as in `sh install.sh v1.2.0`. They put the commands in `~/.local/bin` or `%LOCALAPPDATA%\<Name>`. On Windows they also make a Start menu entry.
- Every other app gets scripts that take the newest release, or `--version` (`-Version` on Windows). On Windows they run the setup program, and `-Interactive` shows its windows.

The scripts download over HTTPS, check the SHA-256 checksum before they unpack or run anything, and never replace another program with the same name. These settings are for what differs:

| Setting | Meaning |
| --- | --- |
| `install.portable` | `true` unpacks the archives: the commands into `~/.local/bin`, and on Windows the `.zip` into `%LOCALAPPDATA%\Programs\<Name>`, which goes on the `PATH`. |
| `install.path` | `true` adds the folder to the user's `PATH` on Windows. |
| `install.menu-entry` | `true` makes a Linux app menu entry, for scripts that take a version tag. |
| `install.macos` | `"dmg"` installs from the `.dmg`. `"universal"` takes `<name>-macos-universal.tar.gz`, for a portable app. |
| `install.optional` | Commands that older releases do not have. |
| `install.oldest` | The oldest version the scripts can install, as in `"0.3.0"`. |
| `install.shortcut-minimized`, `install.shortcut-in-home` | The Start menu entry opens the terminal window minimized, or starts in the home folder. |
| `install.website` | `true` when the [website](#websites) serves the install scripts. |
| `install.after`, `install.after-failed` | An option the app is started with after the install, as in `"--get-helper"`, and what to say when that fails. |

An app whose install does more than this keeps its own `install.sh` or `install.ps1` in the main folder or in `scripts/`, and that one is used. There is no `install.sh` template for an app with `[aliases]`.

`python3 ../BuildWiz/scripts/app.py scripts <folder>` in the app's checkout writes both scripts into a folder, for a website or to read them. A build puts them in `target/install-scripts`, and `APP_INSTALL_SH` and `APP_INSTALL_PS1` name them for the app's own checks.

### An app with commands

Some apps are also used in a terminal, under one or more names:

```toml
commands = ["hwz"]
window = "hashwiz-desktop"
archives = "hashwiz-{version}-{target}"

[test]
desktop-command = "hwz desktop"
install = ["cargo test --locked --release --target {target}"]
```

- `commands` names the programs besides `<name>`. Each is a `[[bin]]` in `Cargo.toml`, and prints its own name or `<name>` with the version for `--version`. The DEB and RPM put them in `/usr/bin`, the Windows setup and the macOS `.pkg` put their folder on the `PATH`, and the AppImage runs them by name.
- `window` names the program that the app menu starts, when that is not `<name>`. A program of its own can use `windows_subsystem = "windows"`, so Windows opens no terminal behind the window.
- `archives` names the `.tar.gz` and `.zip`. `{target}` is the Rust target, such as `x86_64-apple-darwin`, and `{system}` the name here, such as `macos-intel`.
- `test.desktop-command` is the command that opens the window. With it, `install.sh` and `install.ps1` take a version tag and put the commands in place. [check_commands.py](scripts/check_commands.py) then checks the archive and those scripts.
- `test.install` can run the tests again with the released programs, on every system.
- `test.install-restores` names the systems, `linux`, `macos` or `windows`, where the install script puts every command back when it could not replace one of them.

With `commands`, the macOS archives hold the programs side by side, so an install script can take them out. The `.app` is in the `.dmg`, the `.pkg` and the `.ewz`.

### More jobs of your own

A job with `needs: app` runs after everything here passed. Two outputs tell it where the finished files are:

```yaml
  more:
    needs: app
    runs-on: ubuntu-24.04
    permissions:
      actions: read
    steps:
      - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8.0.2
        with:
          name: ${{ needs.app.outputs.files }}
          path: dist
          run-id: ${{ needs.app.outputs.run }}
          github-token: ${{ github.token }}
```

`needs.app.outputs.run` is another run than this one when the same source passed before. On a version tag the release is published by then. When your job has to pass first, set `more-jobs = true`: a tag then publishes only files from a run that passed completely, with your job in it, and stops when there is none.

### An app with packaging of its own

An app whose packages hold more than these scripts know can build, pack and test them itself. The rest stays the same: which machines run, that each source is built once, the `.ewz`, the checksums, the check for missing files and links, and the release.

```toml
[own]
linux = ["bash packaging/build.sh {system} {target} {version}"]
macos = ["bash packaging/build.sh {system} {target} {version}"]
windows = ["pwsh -NoProfile -File packaging/build.ps1 {system} {target} {version}"]
universal = ["bash packaging/universal.sh {version}"]
files = ["example-macos-universal.tar.gz"]
```

- `linux`, `macos` and `windows` run on each machine of that kind. They do everything: test the code, build, pack, and check the packages. `{system}` stands for `linux-x64`, for example, `{kind}` for `x64`, and `{target}` for the Rust target.
- `universal` runs on a Mac with the files of both processors in `dist`, and makes the ones for every Mac.
- The files belong in `dist`, under the names that this setup gives them. `files` names those that only your app has, and `leave-out` takes away formats you do not make. A build fails when a file is missing.
- `test.linux`, `test.windows` and `test.macos` run in a job of their own, once for each kind. Without them there is no such job. Format and Clippy checks are up to you.
- `commands` names every program except the one in `window`.
- Windows programs have to bring the Visual C++ runtime along, because a fresh Windows does not have it. The build sets the Rust flag for that and fails when a program still needs the runtime. A script that sets `RUSTFLAGS` itself has to keep `-C target-feature=+crt-static`.
- The scripts can use the ones here, such as `"$BUILDWIZ/linux/appimage.sh"`, `"$BUILDWIZ/macos/installer.sh"` and `"$BUILDWIZ/windows/install-compiler.ps1"`. The pinned Rust and the usual Ubuntu packages are installed already.

The `.ewz` is made from your archives, so with `commands` they hold the programs side by side, or on macOS the `.app` when `macos.app-in-archive` is `true`. A system whose archive you leave out and do not make is not in the `.ewz`.

On Windows it opens `<window>.exe`. Two settings under `[windows]` change that. `program` is the name of that file in your `.zip`, as in `"Example.exe"`. `ewz-program` is the name the file gets in the `.ewz`, for a program that does something else under another name.

A file that `leave-out` names can still be made and checked in every build. It is deleted before the release, so taking its ending out of the list is enough to publish it.

### An app that was published before

People, install scripts and other tools know the names of files that are out already, so an app can keep them:

- `archives` and `appimages` give the names of the `.tar.gz` and `.zip`, and of the `.AppImage`, as in `"hashwiz-{version}-{target}"`. An AppImage finds its updates by that name.
- `ewz-id` is the id inside the `.ewz`, when it is not `id` in small letters. ExeWiz finds the installed copy by it.
- `checksums` is the name of the list with checksums, when it is not `SHA256SUMS`.
- `[aliases]` has older names of programs, as in `findwiz = "searchwiz"`. They are links on Linux and macOS, and copies on Windows.
- `replaces` under `[linux]` names older packages that the DEB and the RPM take the place of.
- Under `[macos]`, `app-in-archive = true` puts the `.app` in the archives of an app with commands, and `each-processor = [".dmg", ".pkg"]` makes those also for Apple silicon and for Intel alone.
- Under `[windows]`, `archives` names the `.zip` when it differs from the other archives. `registry-key` is the key under `HKCU\Software` where the setup remembers what it added to the `PATH`, and `shortcut-id` the AppUserModelID of the Start menu entry.

### An MCP server

`mcpb = "packaging/mcpb"` makes `<name>-<version>.mcpb`, a [bundle](https://github.com/modelcontextprotocol/mcpb) that adds the app to an AI client. The folder has a `manifest.json` with the same version as `Cargo.toml`, and everything else in it goes into the bundle too. The program for each system is added as `server/<Rust target>/<name>`. A manifest names one command for macOS and one for Linux, so a script in the folder has to pick the processor. Windows on ARM uses the x64 program.

### Previews

With `preview = true` a release is marked as a prerelease on GitHub and never becomes the newest one. Links to `releases/latest` keep pointing at the last real release, and so do the updates of the AppImage. Take the line out for the first real release.

### Signed releases

An app that updates itself should only take a release that comes from you. A signed release has one more file, `RELEASE.sig`. It is an Ed25519 signature in hex over a line with the app's name and the version, such as `Example 1.2.0`, and then `SHA256SUMS` as it is published. The app checks it with the public key that it holds.

1. Run this once in the app's checkout. You need to be an administrator of the repository, with [gh](https://cli.github.com) signed in:

   ```sh
   python ../BuildWiz/scripts/sign.py new-key <file for the backup>
   ```

   It makes the key and stores it on GitHub as `RELEASE_KEY` in the environment `release`, which opens for version tags alone. Move the backup to a safe place away from the computer. Copies people have installed only know this key, so a lost one means that they stop updating.
2. Put the line it shows, `release-key = "..."`, in `packaging/app.toml`, above the first `[table]`, and the same key in the app.
3. Add `secrets: inherit` to the job that calls `app.yml`. Without it GitHub does not hand the key over.

A release stops before anything is published when the key is missing or is not the one in `release-key`. Limit who can make version tags in the repository's rules, because a tag is what signs.

## Websites

[pages.yml](.github/workflows/pages.yml) builds, checks and publishes an app's website. The app keeps its own pages and this `.github/workflows/pages.yml`:

```yaml
name: Website
on:
  pull_request:
    branches: [dev, main]
  push:
    branches: [main]
  workflow_dispatch:
permissions: {}
jobs:
  website:
    uses: BatchRouter/BuildWiz/.github/workflows/pages.yml@<full commit SHA> # v1.8.5
    permissions:
      contents: read
      pages: write # Only main publishes.
      id-token: write
```

An app whose website serves the [install scripts](#install-scripts) says so in `packaging/app.toml`:

```toml
[install]
website = true
```

`install.sh` and `install.ps1` are then in the website's main folder: the app's own ones, or the ones that BuildWiz makes. They need no `files` input.

The shared styles, header, footer, font, mark and analytics control come from [DesignWiz](https://github.com/BatchRouter/DesignWiz/tree/main/website), at the commit that `pages.yml` names. Its guide tells how a page names where they go, and how to [see a website from a checkout](https://github.com/BatchRouter/DesignWiz/tree/main/website#see-a-page-from-a-checkout). The website's folder and header button are in DesignWiz's `website/projects.json`, so a new app is added there first.

When a product goes live, check that its website and manual open before updating the DesignWiz commit in `pages.yml`. Build an existing app's site with that revision and compare the **Wiz projects** links in the footer with `website/projects.json`. Each public project should appear once, in order, and entries marked `"live": false` should stay hidden. On the home page, check that only the current app has `aria-current="page"` in that list.

To publish the updated footer on an app's site, pin the new BuildWiz commit in the app's call to `pages.yml`, check the pull request build and publish from `main`. The app's packaging workflow can keep its own pin.

| Input | Meaning |
| --- | --- |
| `files` | Files of the app to serve from the website's main folder, such as install scripts. Shell and PowerShell scripts are checked first. Left out when there are none. |
| `check` | A `.py`, `.sh` or `.js` script of the app for what only its website needs. It runs in the checkout and gets the built website in `SITE`, which it may change. When `PUBLISH` is `true`, `GH_TOKEN` can read the repository. To keep the website from being published for now, it writes to the file `HOLD`. |

Every run checks the whole website: each local link, image and `#anchor` leads somewhere, no id is used twice, the front page names its public address, `sitemap.xml` lists it, a `robots.txt` names the sitemap, `assets/social-card.png` is 1200 by 630 pixels when there is one, the shared files are there and every script can be read. A pull request never publishes. To publish only by hand, leave out `push`.

## Raise the version

An app names a full commit SHA, with the version behind it:

```yaml
uses: BatchRouter/BuildWiz/.github/workflows/app.yml@<full commit SHA> # v1.8.5
```

The workflow and its scripts come from that one commit, so nothing changes in an app until this line does. To raise it, change the SHA and the version in a pull request to the app's `dev`. That pull request builds and checks every file with the new setup.

To make a new version, merge the change through `dev` and `test` into `main`, and tag that commit with a line about what changed:

```sh
git tag -a v1.8.5 -m "Say what changed" <commit on main>
git push origin v1.8.5
```

Raise the last number for a fix, the middle one for something new, and the first when an app has to change something itself.

## Run it on another computer

In the app's checkout, with Python 3.11 or later and rustup:

```sh
python3 ../BuildWiz/scripts/app.py all macos intel
```

It does what the workflow does for that system and leaves the files in `dist`. On Linux it installs packages with `sudo`, and on every system the checks install and remove the app, so use a computer for tests. On a Mac somebody has to be logged in, because the check opens the app's window.

## Use your own Macs

Anyone can open a pull request on a public repository, so it should never get a job on your Macs. A private repository builds the same source instead and leaves the files on a prerelease in a separate public repository. The app's build waits for them:

```yaml
    with:
      mac-files: ${{ vars.MAC_FILES }}
```

`MAC_FILES` names that separate repository. Without the variable, GitHub's Macs do everything and nothing waits. With it:

- The build waits 15 minutes for a Mac to pick up the source, and at most 50 minutes for its files. Linux and Windows build in the meantime.
- GitHub's Macs do whatever is still missing after that, or failed. A pull request from a fork always goes to GitHub's Macs.
- Files belong to one exact source tree. A branch that is behind `dev` does not match, so its build uses GitHub's Macs.
- The Mac tests still run on GitHub's newest macOS, until the Apple silicon files come from your Mac. Yours runs the tests before it builds.

The private repository does this in a checkout of the app, with the BuildWiz commit that the app names in its `build.yml`:

| Where | Command |
| --- | --- |
| Linux, first | `own_macs.py start <repository> macos-intel` |
| The Mac | `app.py test`, then `app.py all macos intel` |
| Linux, with the Mac's files in `dist` | `own_macs.py send <repository> macos-intel` |

Only the two Linux steps need a token, with write access to the separate repository alone. `send` without a file in `dist` tells the build that the Mac failed.

## An app in a private repository

[installers.yml](.github/workflows/installers.yml) is for an app that brings its own build commands, such as an Electron app. It builds on your own machines and publishes previews. A public repository cannot use it.

A pull request builds and checks. A run by hand on `dev` with `publish` builds, puts every file on a draft release, and publishes it as a prerelease when the draft has exactly the right files. The version comes from `package.json` and the text from `CHANGELOG.md`.

The app keeps three small files:

1. `packaging/app.toml`:

   ```toml
   name = "Example"
   checksums = "SHA256SUMS"

   [linux]
   run = ["pnpm run package", "node scripts/check-package.mjs"]
   files = ["Example-{version}-linux-x64.deb"]
   ```

   `[windows]` and `[macos]` take the same two lists. Linux machines build for Windows, with Wine.
2. `.github/actions/installers/action.yml`, which installs what those commands need.
3. A workflow that calls the shared one:

   ```yaml
   uses: BatchRouter/BuildWiz/.github/workflows/installers.yml@<full commit SHA> # v1.8.5
   permissions:
     contents: write
     packages: read
   with:
     linux: <label of your Linux machines>
     mac: ${{ vars.<variable with the label of your Mac> }}
     files: <folder the installers end up in>
     publish: ${{ inputs.publish || false }}
   ```

Without a label for the Mac, the macOS files are left out and the run says so.
At least one requested system needs a runner. To publish, use a SemVer
prerelease such as `1.2.0-rc.1` in `package.json`. A hyphen in build metadata
alone, as in `1.2.0+build-3`, still identifies a stable version.

## License

BuildWiz is under the [Apache License 2.0](LICENSE). It started as the build of the Wiz apps by [BatchRouter](https://batchrouter.com).
