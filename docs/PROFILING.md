# Local profiling

Run these from the repository root. Python 3.9+ and Node are sufficient;
no packages, daemon, telemetry, or GitHub Actions are needed. Generated reports
belong in the ignored `.profiles/` directory. The profiling scripts are developer
tools, not part of the installed mod or its polling path.

```sh
mkdir -p .profiles
python3 scripts/profile_cli.py > .profiles/cli-synthetic.json
node --expose-gc scripts/profile_panel.mjs > .profiles/panel.json
node scripts/profile_polling.mjs > .profiles/polling.json
```

- CLI: six synthetic hosts, each with 1,000 jobs and 1,000 nodes. Runs the real
  CLI with a temporary fake `ssh` executable, measuring startup, parsing and
  serialization. Counts fake sessions to check one per host. No real SSH config
  or cluster is used. Change `--jobs`, `--nodes`, `--clusters` and `--parallel`
  to explore scale. Synthetic SSH does not model encryption, network latency,
  authentication helpers or remote Slurm cost.
- Panel: six clusters with 100, 1,000 and 10,000 jobs each. Measures JSON parsing
  and snapshot merging, folded/expanded view construction, and a burst where all
  jobs leave the queue. Optional positional arguments select other job counts.
  It runs the actual mod/model code in Node with native API stubs. Timings include
  the stub builder and V8, **not Herdr's JS engine, native layout or GPU work**.
  Heap deltas after forced GC estimate retained snapshot data in V8, not native
  app memory or a leak verdict. Median/p95 use 20 measured calls after 3 warmups;
  the departure scenario uses 5 measured calls.
- Polling: advances a simulated clock through ten minutes of visible, hidden,
  paused and settings states. Reports CLI launches, timer callbacks and explicit
  redraw requests. CLI calls complete instantly in this harness. These are
  behavior counts, not elapsed-time or power measurements.

For a JavaScript CPU profile that can be opened in DevTools:

```sh
node --cpu-prof --cpu-prof-dir=.profiles --expose-gc scripts/profile_panel.mjs > .profiles/panel.json
```

## One live polling pass

Passing `--host` explicitly opts into real, read-only SSH and Slurm queries.
Use aliases from your own SSH config; never put personal hosts/keys into this repo.
The profiler does not change the panel's selected hosts or refresh interval.

```sh
python3 scripts/profile_cli.py --host my-cluster --host another-cluster > .profiles/cli-live.json
```

The report contains only numeric cluster indices, timings, status, row counts
and resource measurements. It omits aliases, job contents, raw errors and paths.
Raw output is held in an anonymous temporary file and discarded after parsing.
A nonzero CLI exit still produces a useful report for partial/failed checks.

`wait4` measures CPU charged to the CLI and descendants it waited for. The
profiler's own CPU is excluded. `wait4_peak_rss_mib` is the OS high-water RSS
statistic, **not the combined process-tree peak**. The latter is separately
sampled through `ps` approximately every 50 ms. RSS sums may double-count shared
pages and polling can miss short processes or peaks. CPU is reported for the
whole invocation: transient helper processes prevent reliable attribution by role
from this sampler alone.
Observed SSH processes include config-resolution processes and jump hosts, so
their count is not a network connection count. Zero remaining observed PIDs is
a short-run cleanup observation, not proof that arbitrary helpers cannot detach.

On macOS, a sandbox may deny `ps`; run these scripts in a normal local terminal.
They need process inspection permission and real-host checks also need network
access. They do not need root.

## Native app context

Find the Herdr application's PID in Activity Monitor, then:

```sh
python3 scripts/profile_process.py --pid YOUR_HERDR_PID --seconds 40 > .profiles/herdr.json
```

This samples CPU-time deltas, RSS and SSH descendants without recording command
arguments or process paths. CPU percent uses **one CPU core = 100%**. Herdr hosts
all mods and terminals in the same process; these readings cannot isolate this
mod. Other terminal activity, app visibility and other mods affect the results.
For an idle/active comparison, keep those conditions steady and repeat with the
HPC panel hidden, visible/folded, and one cluster expanded. A 40-second sample
does not establish long-term memory stability or battery use. Native sampling
traces can be collected separately with macOS `sample`/Instruments; keep them
local because they can contain personal paths.

## Measured on 2026-12-07

Apple Silicon macOS; Python 3.15.2, Node 26.13.1, Herdr 0.1.18. These are local
observations, not portable performance thresholds. Original and optimized JS
runs used the same machine, workload and harness.

| Measurement | Before | After |
| --- | ---: | ---: |
| Six clusters × 10,000 jobs: all leave queue, median | 560.74 ms | 0.045 ms |
| Same workload: expanded view construction, median | 1.43 ms | 1.06 ms |
| Same workload: folded view construction, median | 1.15 ms | 1.03 ms |
| Same workload: JSON parse + merge, median | 34.40 ms | 34.65 ms |
| Ten simulated visible minutes at 60s: redraw requests | 70 | 20 |
| Same simulation: refresh calls after startup | 10 | 10 |
| Hidden-panel/window startup: SSH checks | 1 | 0 |

These before/after numbers describe the history optimization in commit `1d5ed56`.
The original path constructed every disappeared job and repeatedly searched for
duplicates before keeping 20. That commit bounded history work using a set.
The current panel removes departed-job history entirely; a successful snapshot
replaces the queue immediately. The burst-departure benchmark still exercises
that replacement path. Expanded views decorate only the visible page of jobs. The timer
still wakes every ten seconds to check visibility/due time, but an unchanged
panel no longer requests redraws between polls; freshness transitions still
request a redraw. Tooltips show absolute check timestamps, so a relative age
cannot freeze between redraws. Local SSH alias discovery still happens once at startup,
including when hidden or paused. It does not connect to any host.

At 10,000 jobs per cluster, the synthetic JSON was 8.99 MB and the retained V8
snapshot heap delta was about 5.56 MiB. Parsing/merging such a snapshot still takes
roughly 35 ms in Node; extreme workloads can therefore cause refresh-time work
even with all cards folded. Native engine timing remains unmeasured.

One live pass over six selected hosts succeeded in **5.87 s**, with **2.74 CPU-s**
(CLI plus waited-for descendants), **55.3 MiB** OS high-water RSS, and a sampled
combined process-tree peak of **144.3 MiB**. Six SSH processes were observed at
once, including jump/config-resolution processes; no observed child remained
after exit. The output was 8.6 KB and contained one active job at measurement time.
This run measures local costs, not the remote scheduler's CPU or network bytes.
A confirmation pass completed in **6.05 s**, using **2.86 CPU-s** and a sampled
tree peak of **168.9 MiB**, again with no observed process remaining. A trial
breakdown of sampled CPU by process role did not reconcile with OS wait accounting,
so that breakdown is not exposed by the profiler or used for conclusions.

At the user's configured 30s interval, that pass's CPU cost would average roughly
6–8% of one core while continuously visible and polling, assuming similar future
checks. This is an estimate: the interval begins after completion and the timer
checks every ten seconds. A 60s interval would roughly halve polling frequency;
the profiling work does not change the configured interval.

A separate, uncontrolled 40s whole-Herdr observation averaged **3.45% of one
core**, with **105 MiB** peak root RSS. No SSH child was observed during that
window. It is context only and must not be presented as the plugin's footprint
or added to the separate live-pass figures.

Correctness checks remain:

```sh
python3 -m unittest discover -s tests -v
node tests/test_model.mjs
node tests/test_panel.mjs
herdr-app check mods/hpc-monitor
```

Regression tests assert immediate removal of departed jobs, running/pending-only
rows and counts, stale-data retention, no SSH at hidden startup, and a
single redraw at a freshness transition. They avoid timing thresholds that vary
with machines and native runtimes.
