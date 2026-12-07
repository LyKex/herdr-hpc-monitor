# HPC monitor for Herdr

Two independent pieces: a Python CLI that prints one JSON snapshot and exits,
and a native Herdr desktop mod that consumes those snapshots. No Python
dependencies, remote installation, SSH daemon, persistent connection, or web UI.
Requires macOS/Linux, Python 3.9+, OpenSSH, and `squeue`/`sinfo` in the remote
non-interactive shell's PATH. The panel requires the desktop `herdr-app` mod API.

![HPC panel with fictional demo data](preview.png)

See [the installation recipe](RECIPE.md) for setup and
[publishing notes](PUBLISHING.md) for Herdr gallery integration and release checks.

## CLI

From this directory:

```sh
python3 -m hpc_monitor hosts
python3 -m hpc_monitor check --host my-cluster
python3 -m hpc_monitor check --host cluster-a --host cluster-b --timeout 15 --parallel 4
```

`hosts` reads `~/.ssh/config` and its `Include` files locally. It lists literal
aliases without guessing which are HPC systems or connecting to any of them.
Wildcard and negated patterns cannot enumerate machines and are excluded. Names
in conditional includes are candidates; OpenSSH evaluates the actual connection
configuration. `check --host name` also works with names covered only by wildcards.
Both commands accept `--ssh-config /absolute/path/to/config`.

Optionally install the independent command with `python3 -m pip install .`, then
use `hpc-monitor hosts` and `hpc-monitor check --host my-cluster` from any directory.

Each selected host gets one SSH session containing both read-only Slurm commands.
SSH aliases preserve normal identity, user, port and host-key configuration.
`ProxyJump`, including multiple hops, is supported with short-lived SSH at every
hop. A custom `ProxyCommand` is rejected because an arbitrary helper's connection
lifetime cannot be controlled reliably; use `ProxyJump` instead.

Connections use batch mode, a 5-second connect timeout and a default 15-second
total deadline per host, including local SSH config resolution. Timeout cleanup
kills the local SSH process group and its jump children. Multiplexing, background
SSH, forwarding, configured remote commands and local commands are disabled.
Existing multiplexed connections are neither reused nor closed. Unknown host keys
and interactive MFA fail explicitly: establish trust/authentication through your
normal SSH workflow first. SSH config is trusted; OpenSSH may evaluate `Match exec`
when resolving a selected host. Merely listing hosts does not execute it.

The snapshot reports the remote login user's active jobs, including pending array
groups, names, state, elapsed/limit, node/CPU count and pending reason or node list.
Partition resources include allocated, idle, other and total nodes/CPUs, partition
state, time limit and configured GRES strings. It scopes both commands to the local
Slurm cluster. It does not query completed job accounting.

Idle counts are observed capacity, not a promise that a job can start: account,
QOS, reservations and resource constraints still apply. Nodes shared by multiple
partitions appear in each partition; overall `resources` counts deduplicate node
names across up partitions. GRES is configured inventory, **not free GPU capacity**. Use a suitable
login host; compute-node/container aliases may have a different environment.

## Herdr panel

```sh
python3 scripts/install_mod.py --integrate --activate
```

This installs the mod and bundled CLI, clones the active layout and its tab bar,
adds **HPC** beside Files/Changes/Artifacts (when present), validates both mods,
and switches to the clone. Clicking HPC opens or collapses the same side panel.
The previous standalone HPC dock is removed from the clone. Original layouts and
mods are preserved. Re-running updates the owned clone without adding more copies.
The tab clone preserves existing behavior but does not receive upstream updates.
An unsupported tab-bar implementation or unrelated destination name is refused.

For an alternate app home, use `--app-home /path/to/herdr-app`. Use `--layout name`
to choose a source layout. To install only the mod, use
`python3 scripts/install_mod.py` (or `--dest /path/to/mod/folder`). Its `place:none`
manifest avoids creating a second dock; open it from the command palette or add it
to your own layout. No pip installation is needed. `python3` must be on Herdr's PATH.

The dashboard shows one folded card per cluster. Each card combines the cluster's
availability meter with your job summary, for example **3 running · 10 in queue**.
Click a card to expand its jobs; opening another card folds the previous one.
Job details use pages, so large studies cannot push cluster summaries off screen.
Running jobs are green and pending amber. Jobs disappearing from the queue remain
briefly as **Left queue** in the expanded list; this does not confirm completion
or success (squeue cannot establish either). They do not count as active jobs.
Failed job queries show unavailable or explicitly stale counts.

Availability is green for >35% idle unique nodes across up partitions, amber for
>10–35%, and red for <=10%. Shared nodes count once; a tiny idle partition cannot
override a busy cluster. Stale or inaccessible data is gray. Tooltips show the
overall denominator and every partition's counts. Colors describe observed idle
capacity, not your scheduling priority.

Cards and expanded job pages adapt to panel height and app zoom. There are no
dashboard scrollbars; cluster page arrows appear when all cards cannot fit.
Names truncate with full details in tooltips. Minimum useful panel size is
280 × 240px (before app zoom).

The header uses play/pause, refresh and gear icons with tooltips. Click the top HPC
tab to collapse the panel. Reload config and Apply settings use text buttons. The gear
combines host selection and 30/60/120-second refresh settings. The host list scrolls
independently; both action buttons stay pinned at the bottom. No hosts are selected
by default. Preferences survive reloads. Refresh defaults to 60 seconds after a
check finishes. Polling pauses when the integrated panel or window is hidden and
never overlaps within a copy. Keep one monitor copy to avoid duplicate polling.
Failed queries retain the last good data but mark it stale; the check timestamp is available
on hover. Resources also turn gray when older than 2.5 refresh intervals. Closing a
copy starts no new checks; an already launched CLI finishes within its deadline.

Layout block example:

```json
{
  "type": "block",
  "id": "hpc",
  "size": {"px": 420},
  "content": {"mod": "hpc-monitor", "props": {}}
}
```

Supported props:

| Prop | Purpose |
| --- | --- |
| `cli` | Absolute executable path for an independently installed CLI |
| `cliScript` | Absolute bundled script override, run through `python3` |
| `sshConfig` | Alternate SSH config used for discovery and checks |
| `snapshotFile` | Read a JSON snapshot file; never invoke SSH or the CLI |

For external producers, write a snapshot atomically and point the mod to its path:

```sh
python3 -m hpc_monitor check --host my-cluster > /tmp/hpc-next.json
# Exit 1 can still contain valid per-host failure data; inspect it before publishing.
mv /tmp/hpc-next.json /tmp/hpc.json
```

Use `{"snapshotFile":"/tmp/hpc.json"}` as the block's props. This mode also works
with `examples/snapshot.json` for a demo without any network traffic. The producer
decides whether/how often to refresh; the panel simply rereads the file.

## Output contract

`schema_version: 1`. `hosts` emits `{schema_version, hosts: [{alias, source}],
warnings}`. `check` emits `{schema_version, generated_at, clusters}`. Each cluster
has `host`, `checked_at` (UTC), `duration_ms`, `status` (`ok`, `partial`, `error`),
`errors`, `jobs`, `partitions` and `resources`. The additive `resources` object has
deduplicated `nodes` and `cpus` counts (allocated/idle/other/total) across up
partitions. Older snapshots without it can display a single up partition's ratio;
with multiple up partitions the indicator is Unknown until the producer is updated.
Failed sections are `null`; successful empty
sections are `[]`. See [the example snapshot](examples/snapshot.json) for field
names. `check` exits 0 if every cluster succeeds, 1 for partial/failed checks,
and 2 for invalid arguments. Machine-readable data goes to stdout; argument
errors go to stderr. Preserve exit-1 stdout in consumers.

The remote protocol uses explicit randomized section markers and a unit separator
between fields, avoiding Slurm JSON plugin/version dependencies. Newlines inside
job names or unexpected output inside sections cause a visible parse error rather
than silently reporting zero jobs/resources. No scheduler mutation commands are used.

## Validation

For repeatable CPU/memory and polling measurements, see
[local profiling commands and results](PROFILING.md). Synthetic runs need no SSH.

```sh
python3 -m unittest discover -s tests -v
node tests/test_model.mjs
node tests/test_panel.mjs
herdr-app check mods/hpc-monitor
```

Tests cover config includes, wildcard exclusion, grouped partition counts, array
jobs, one-session remote-shell execution, partial failures, jump connection flags,
deadline cleanup of descendants, stale-data recovery, availability colors, queue
departures, compact pagination and repeatable layout integration. Tests use fake SSH/Slurm
executables and do not contact real clusters. A passing runtime test still needs
a live check against your site's Slurm installation.

API references: the installed `~/.config/herdr-app/AGENTS.md` and type definitions,
[Herdr's mod guide](https://github.com/herdrdev/herdr-app/blob/master/docs/mods.md),
[squeue](https://slurm.schedmd.com/squeue.html),
[sinfo](https://slurm.schedmd.com/sinfo.html), and
[OpenSSH configuration](https://man.openbsd.org/ssh_config).
