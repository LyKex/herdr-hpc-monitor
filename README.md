# HPC monitor for Herdr

See which clusters have capacity and whether your jobs are running, right inside Herdr.

![HPC monitor panel](docs/preview.png)

## Install

**Copy this line to your agent to install in Herdr:**

```text
Install https://github.com/LyKex/herdr-hpc-monitor in my Herdr desktop app: clone the repository, read docs/RECIPE.md and the instructions from herdr-app --skill, then run python3 scripts/install_mod.py --integrate --activate from the repository root.
```

Or clone [the repository](https://github.com/LyKex/herdr-hpc-monitor) and run this
from its root directory:

```sh
python3 scripts/install_mod.py --integrate --activate
```

Requires Herdr desktop, Python 3.9+ and OpenSSH on macOS or Linux. The installer
adds an HPC tab to a copy of your Herdr layout, preserving the original.

## How to use

This is simply based on **SSH and Slurm**. You need a working `~/.ssh/config`:
your cluster aliases must connect without interactive prompts, and `squeue` and
`sinfo` must be available remotely. Each check uses a short-lived SSH connection;
there is no sustained connection or remote installation.

1. Open **HPC**, then **Settings** (⚙️). Select the clusters to monitor from your SSH
   config, choose a refresh interval, and click **Apply settings**.
2. Check each cluster's availability and running/queued job counts. Click a
   cluster to expand its jobs; click the top HPC tab to collapse the panel.
3. Use **Refresh** (🔄) for an immediate check or **Play/Pause** (▶️/⏸️) to control automatic
   checks. Automatic checks also pause while the panel or window is hidden.

The panel shows **Running** and **In queue** jobs. Finished jobs disappear on the
next successful refresh; failed checks mark retained data as stale.

Availability uses the share of idle nodes: **Free** above 35%, **Limited** above
10% through 35%, and **Busy** at 10% or less. Gray means unknown or stale.
Hover for exact counts. Idle capacity does not guarantee your job can start.

After editing your SSH config, use **Reload config** in the gear menu to update
the host list.

From the repository root, you can also check a cluster without Herdr and print a
JSON snapshot to stdout:

```sh
python3 -m hpc_monitor check --host my-cluster
```

See the [installation recipe](docs/RECIPE.md) for details.
