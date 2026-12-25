# Security

Please report security problems in private. Do not open a public issue for them.

Use [a private report on GitHub](https://github.com/BatchRouter/BuildWiz/security/advisories/new), or write to hello@batchrouter.com with "BuildWiz security" as the subject.

Say what you did, what happened and which version you used.

## What BuildWiz protects

* An app names a full commit of BuildWiz, and the scripts come from that same commit.
* Every action, tool and runtime it downloads is fixed to a commit or a checksum.
* Only the job that publishes a tag gets write access, and only for a tag on `main`.
* It compares every uploaded file with the tested one before a release becomes visible.
* A public repository and a pull request from a fork never reach a company's own machines.

## What it does not protect

The build runs the app's own code and that of its dependencies. BuildWiz does not look for harmful code in them. The programs are not signed by Apple or Microsoft.
