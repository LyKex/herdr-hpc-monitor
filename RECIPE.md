# HPC monitor

A compact native panel answering two questions: are my jobs running, and which
cluster has capacity? It shares the collapsible side panel with Files, Changes,
and any other existing panels.

![HPC monitor showing fictional demo data](preview.png)

## What you see

A 30px header with HPC, play/pause, refresh and gear icons. The top HPC tab toggles
the panel; there is no duplicate collapse button inside. My jobs comes
first: 38px rows with a colored state icon, job name, host/ID and elapsed time.
Availability follows: 32px cluster rows with a server icon, a five-segment meter and
Free/Limited/Busy/Unknown. Use theme ANSI green/yellow/red; unknown is dim gray.
No horizontal or vertical scrolling in the dashboard. Fit rows to the measured
height, with page arrows for overflow. Minimum useful size is 280 × 200px.

## How it behaves

Running jobs are green, pending amber, errors red, unknown and left-queue jobs gray.
A job disappearing from squeue stays visible for ten minutes as Left queue, never
as confirmed completion. Tooltips show details and exact resource counts. Capacity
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

Read the installed app's `AGENTS.md`. Run
`python3 scripts/install_mod.py --integrate --activate` from the repo root. The
installer clones the active layout and its tab-bar mod, adds HPC to panel-body,
and removes the old separately docked monitor in the clone. Files, Changes and
Artifacts remain. Original layouts and tab mods are preserved. It checks both mods
before switching. Unsupported tab implementations fail with no layout mutation.
The mod itself has place:none. Header controls use Lucide play, pause, rotate-cw and settings: a 24×24 grid, 2px rounded strokes, rendered at 14px in identical 26px buttons. The license is bundled in icons/LICENSE-lucide.txt. The other icons are original SVGs.

Requires Python 3.9+, OpenSSH, and remote squeue/sinfo. The mod invokes the bundled
CLI through Herdr exec and consumes versioned JSON; snapshotFile props instead read
an external snapshot without SSH. Nothing here contains personal keys or hosts.

## Watch out

Idle capacity is not a scheduling guarantee. GRES inventory is not free GPUs.
Exact counts live in tooltips. Large dashboard lists use pages; the settings host
list scrolls above its fixed footer. The installed tab clone does not track upstream changes.

## Done when

Python and JavaScript tests pass, both mods pass herdr-app check, and a screenshot
confirms all controls fit the side panel. The HPC tab toggles the shared panel;
the gear changes settings; failures show gray/stale values instead of false green.
