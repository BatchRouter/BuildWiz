# Contributing

Thank you for helping.

1. Fork the repository and branch from `dev`.
2. Make one change per pull request.
3. Run the checks.
4. Open the pull request against `dev`.

```sh
python3 -B -m unittest discover -s scripts
shellcheck -S warning scripts/*.sh scripts/*/*.sh
pwsh -NoProfile -File scripts/windows/test-compiler.ps1
```

These checks do not build an app. For a change to the packages or the workflows, open a draft pull request in an app that names your commit, and link its run.

By contributing you agree that your work is licensed under Apache-2.0. Everyone here follows the [code of conduct](CODE_OF_CONDUCT.md).
