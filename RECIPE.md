# HPC monitor

A compact native panel answering two questions: are my jobs running, and which
cluster has capacity? It shares the collapsible side panel with Files, Changes,
and any other existing panels.

![HPC monitor showing fictional demo data](preview.png)

## What you see

A 30px header with HPC, play/pause, refresh and gear icons. The top HPC tab toggles
the panel; there is no duplicate collapse button inside. Below it, 76px cluster
cards with 8px gaps combine a server icon, cluster name, five-segment capacity
meter, Free/Limited/Busy/Unknown label and expansion chevron. A second line shows
your running and queued job counts. Cards start folded. Use theme ANSI
green/yellow/red; unknown is dim gray. Click a card to expand its 38px job rows
with state icon, name, host/ID and elapsed time. Only one card expands at a time.
No horizontal or vertical scrolling in the dashboard. Fit cards and paged job
rows to the measured height, dividing window pixels by settings().zoom. Preserve
space for cluster summaries; page clusters if necessary. Minimum useful size is
280 × 240px before zoom.

## How it behaves

Show only RUNNING (green, Running) and PENDING (amber, In queue) in the job list
and counts. Omit other states. Departed jobs disappear on the next successful
refresh; keep no job history. Failed checks retain last-known data marked stale. Tooltips show details and exact resource counts. Capacity
uses the fraction of idle unique nodes across up partitions: <=10% red, <=35%
amber, otherwise green. Shared nodes count once. Stale resources are gray. The
tooltip shows the overall idle/total count and individual partition details.
The gear shows host checkboxes, 30/60/120-second refresh choices, and text buttons
for Reload config and Apply settings pinned to the bottom. The host list fills the
remaining space and scrolls independently, without host pagination. A muted line
above it shows the SSH config path (normally ~/.ssh/config). No host is
selected by default. Preferences are local to Herdr. Pause, hide the panel or hide
the window to stop automatic checks; manual refresh remains available.

## Built from

Read `~/.config/herdr-app/AGENTS.md` (or the `AGENTS.md` under `HERDR_APP_HOME`
when set). Clone the whole repository, then run
`python3 scripts/install_mod.py --integrate --activate` from the repo root. The
installer clones the active layout and its tab-bar mod, adds HPC to panel-body,
and removes the old separately docked monitor in the clone. Files, Changes and
Artifacts remain. Original layouts and tab mods are preserved. It checks both mods
before switching. Unsupported tab implementations fail with no layout mutation.
The mod itself has place:none. Header controls use Lucide play, pause, rotate-cw
and settings: a 24×24 grid, 2px rounded strokes, rendered at 14px in identical
26px buttons. Their license is bundled in
`mods/hpc-monitor/icons/LICENSE-lucide.txt`. The other icons are original SVGs.

Requires macOS/Linux, Python 3.9+, OpenSSH, and remote squeue/sinfo. Users need
working SSH aliases that connect without interactive prompts. ProxyJump is
supported; custom ProxyCommand is not. The mod invokes the bundled
CLI through Herdr exec and consumes versioned JSON; snapshotFile props instead read
an external snapshot without SSH. Use the installer rather than copying only
`mods/`: it also bundles `hpc_monitor/`, which is needed to run checks. No pip
installation is required. Keep credentials and SSH configuration outside the repo.

For a custom layout without compatible tabs, install with
`python3 scripts/install_mod.py`, then add a block whose content is
`{"mod":"hpc-monitor"}` using the installed app's layout instructions. The
optional `sshConfig` prop selects another SSH config; `snapshotFile` reads a JSON
snapshot instead of connecting to a cluster.

## Watch out

Idle capacity is not a scheduling guarantee. GRES inventory is not free GPUs.
Exact counts live in tooltips. Large dashboard lists use pages; the settings host
list scrolls above its fixed footer. The installed tab clone does not track upstream changes.

## Done when

Python and JavaScript tests pass, both mods pass herdr-app check, and a screenshot
confirms all controls fit the side panel. The HPC tab toggles the shared panel;
the gear changes settings; failures show gray/stale values instead of false green.
