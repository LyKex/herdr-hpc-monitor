# Publishing and Herdr gallery

The repository is private initially. A private repository is not discoverable in
Herdr's public gallery. Changing visibility is a separate owner decision; the
installer and CI never publish a repository or alter its visibility.

## Gallery format

This is a desktop mod, so use the GitHub topic **herdr-mod**, not herdr-plugin
(the terminal plugin marketplace) or herdr-layout (whole-window designs).

The repository root is the installable package:

```text
RECIPE.md                    installation and rebuild instructions
preview.png                  native UI with fictional demo data
mods/hpc-monitor/            JavaScript and SVGs
hpc_monitor/                 independent Python CLI, bundled by the installer
scripts/install_mod.py       copies the mod and optionally integrates a tab
```

There is no shipped `layouts/` directory. The installer can generate a personal
layout clone at installation time; no machine-specific layouts are published.
Installers should use the recipe and installer, because copying only `mods/` from
source would omit the bundled CLI. The root recipe explains this dependency.

Herdr's [gallery instructions](https://herdr.dev/gallery/?type=mods) say to publish
the repository, add `herdr-mod`, and allow about an hour for discovery. Community
preview images are screened, and listing is not a review or endorsement of code.
No gallery account, submission PR, or TUI plugin manifest is required by that flow.

## Before making the repository public

1. Choose a project license and add its license file and package metadata.
   The Lucide icon license is already bundled separately under `mods/hpc-monitor/icons/`.
2. Confirm CI is green, run `herdr-app check mods/hpc-monitor`, and check the panel
   on the installed Herdr version. CI tests use fake SSH/Slurm and make no cluster calls.
3. Review the committed files for keys, tokens, SSH configs, real cluster snapshots,
   personal paths and screenshots. The preview must contain fictional data only.
4. Test `python3 scripts/install_mod.py --integrate --activate` on the target layout.
   The supported integration seam is a `panel-body` stack and a compatible tabs mod.
5. Once the owner explicitly chooses to publish, change repository visibility to
   public and add the `herdr-mod` topic in GitHub repository settings.
6. Check the gallery after indexing. If absent, verify the default branch contains
   the root recipe and preview and that the topic is on the correct public repo.

## Compatibility and limits

- macOS/Linux, Python 3.9+, OpenSSH and Slurm command-line tools. Windows is not
  supported by the process-group cleanup used here.
- Custom ProxyCommand is deliberately unsupported; ProxyJump is supported.
- Interactive MFA cannot be completed by background polls. Use non-interactive
  credentials or a site-supported certificate workflow configured in SSH.
- Availability counts unique nodes across up partitions; it does not predict
  scheduling, free GPU capacity, account access, QOS or reservations.
- One panel copy is recommended. Separate copies have independent polling loops.
- The tab-bar integration uses a documented local structure, but is not a stable
  extension registration API. Unknown tab implementations are refused; manual
  layout integration remains available.
- The independent CLI's pip package does not install the Herdr mod. Use the
  repository installer for the desktop integration.

## Review before the initial push

Reviewed the CLI transport and parsers, panel state and controls, installer,
packaging, external icon attribution, fixtures and repository contents.

Fixed during review:

- Refuse to overwrite an unrelated same-named mod; recognize earlier installations
  of this tool and mark newly installed copies as owned.
- Preserve custom monitor props when moving an existing dock into the shared
  panel stack; refuse to silently merge conflicting configurations.
- Remove the CLI-backed Reload config action from snapshot-only mode.

Checks cover these regressions as well as one-session polling, timeout cleanup,
multi-hop SSH options, duplicate node counting, stale data and UI pagination.
Native GUI checks are run locally; GitHub CI validates the portable parts.
