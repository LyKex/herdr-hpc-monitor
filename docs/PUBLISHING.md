# Publishing to the Herdr gallery

Preparing these files does not publish the repository; its owner controls visibility.

## Gallery package

The [gallery instructions](https://herdr.dev/gallery/?type=mods) require a public
GitHub repository with the topic `herdr-mod`. This repository uses its root as
one package, containing:

- `RECIPE.md`: installation instructions and the mod's behavior.
- `preview.png`: the native panel with fictional clusters and jobs.
- `mods/hpc-monitor/`: the native mod and its icon license.
- `hpc_monitor/` and `scripts/install_mod.py`: the CLI and installer it needs.

There is no shipped `layouts/` folder. The installer creates a local layout copy.
No GitHub Release or publishing document is required by the gallery.

## Before publishing

The project uses the [MIT license](../LICENSE), included in the Python package.
Lucide icons retain their separate bundled license.

1. Commit and push the prepared changes after local checks pass.
2. When ready to publish, change the repository to public. The `herdr-mod` topic
   is already configured.
3. Allow about an hour for gallery indexing. Community preview images are screened.

## Privacy review — 2026-12-08

Reviewed current publishable files, all four existing commits and their reachable
file versions, commit identities, the current and historical previews, available
CI logs, repository metadata, and the built CLI wheel.

- Secret scans found no credentials in current files, Git history, or available CI logs.
- Compared local SSH aliases, hostnames, usernames and key filenames against the
  publishable files and history. Matches were generic terms or the public GitHub
  handle; no private hostnames, SSH configuration, personal home paths or personal
  email addresses were found.
- Authors and committers use the public handle and GitHub noreply email address.
- Both preview generations contain fictional data. Removed unnecessary EXIF
  metadata from the current preview without changing its pixels.
- No GitHub issues, pull requests, releases or Actions artifacts existed at review.
- Local profiling reports and build output are ignored and excluded from the package.

The review covers the inspected content, not future changes. Review the final
staged diff before publishing; do not force-add ignored local files.
