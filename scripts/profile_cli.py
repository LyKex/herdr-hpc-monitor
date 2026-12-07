#!/usr/bin/env python3
"""Profile one CLI check. Synthetic by default; --host explicitly opts into real SSH."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

from profile_process import descendants, process_table

ROOT = Path(__file__).resolve().parents[1]


def fake_ssh(root, jobs, nodes):
    # Exercise CLI startup, config resolution, process creation, parsing and JSON.
    # This does not model real SSH cryptography, latency, or scheduler load.
    path = root / "ssh"
    path.write_text(f'''#!{sys.executable}
import re, sys
if '-G' in sys.argv:
    print('hostname synthetic\\nproxyjump none')
    sys.exit(0)
with open({str(root / 'connections')!r}, 'a') as log: log.write('connect\\n')
script = sys.stdin.read()
token = re.search(r'HPC_[0-9a-f]+', script).group()
sep = '\\x1f'
print(token + ':jobs')
for i in range({jobs}):
    print(sep.join([str(i), 'batch', 'RUNNING' if i % 3 else 'PENDING', '1:00', '1:00:00', '1', '64', 'node', 'synthetic-job']))
print(token + ':jobs-end:0\\n' + token + ':partitions')
for i in range({nodes}):
    print(sep.join(['batch*', 'up', 'infinite', '0/1/0/1', '0/64/0/64', '(null)', 'node' + str(i)]))
print(token + ':partitions-end:0')
''')
    path.chmod(0o755)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", action="append", help="Real SSH alias; repeat for multiple hosts")
    parser.add_argument("--ssh-config")
    parser.add_argument("--clusters", type=int, default=6, help="Synthetic host count")
    parser.add_argument("--jobs", type=int, default=1000, help="Synthetic jobs per host")
    parser.add_argument("--nodes", type=int, default=1000, help="Synthetic nodes per host")
    parser.add_argument("--parallel", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=15)
    args = parser.parse_args()
    if not 1 <= args.clusters <= 64 or not 0 <= args.jobs <= 100000 or not 1 <= args.nodes <= 100000:
        parser.error("clusters 1–64, jobs 0–100000 and nodes 1–100000 required")
    if not 1 <= args.parallel <= 16 or not 0 < args.timeout <= 120:
        parser.error("parallel 1–16 and timeout 0–120 seconds required")
    process_table()  # Fail before launching work if process inspection is unavailable.
    with tempfile.TemporaryDirectory(prefix="hpc-profile-") as tmp:
        root = Path(tmp)
        env = dict(os.environ)
        hosts = args.host or [f"cluster-{i}" for i in range(args.clusters)]
        if not args.host:
            fake_ssh(root, args.jobs, args.nodes)
            env["PATH"] = str(root) + os.pathsep + env["PATH"]
        command = [sys.executable, "-m", "hpc_monitor", "check", "--parallel", str(args.parallel),
                   "--timeout", str(args.timeout)]
        for host in hosts:
            command += ["--host", host]
        if args.ssh_config:
            command += ["--ssh-config", args.ssh_config]
        # Anonymous temporary files prevent pipe deadlocks; raw results are never saved.
        with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            started = time.monotonic()
            proc = subprocess.Popen(command, cwd=ROOT, env=env, stdout=stdout, stderr=stderr)
            peak_kib = peak_processes = peak_ssh = 0
            observed = set()
            while True:
                pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
                if pid:
                    proc.returncode = os.waitstatus_to_exitcode(status)
                    break
                rows = process_table()
                tree = descendants(rows, proc.pid)
                observed |= tree
                peak_kib = max(peak_kib, sum(rows[p]["rss_kib"] for p in tree))
                peak_processes = max(peak_processes, len(tree))
                peak_ssh = max(peak_ssh, sum(rows[p]["ssh"] for p in tree))
                time.sleep(0.05)
            wall = time.monotonic() - started
            size = stdout.tell()
            stdout.seek(0)
            try:
                snapshot = json.load(stdout)
            except (ValueError, UnicodeError):
                parser.exit(1, "CLI produced no valid JSON; check the CLI directly for details\n")
        # Only processes observed under our own invocation are examined, never killed.
        rows = process_table()
        alive = sum(pid in rows for pid in observed)
        report = {"mode": "live" if args.host else "synthetic", "platform": platform.system(),
            "python": platform.python_version(), "exit_code": proc.returncode,
            "wall_seconds": wall, "cpu_user_seconds": usage.ru_utime,
            "cpu_system_seconds": usage.ru_stime,
            "wait4_peak_rss_mib": usage.ru_maxrss / (1048576 if sys.platform == "darwin" else 1024),
            "sampled_tree_peak_rss_mib": peak_kib / 1024, "peak_processes_observed": peak_processes,
            "peak_ssh_observed": peak_ssh if args.host else None,
            "observed_processes_remaining_after_exit": alive,
            "snapshot_bytes": size,
            "clusters": [{"index": i + 1, "status": c["status"], "duration_ms": c["duration_ms"],
                "jobs": None if c["jobs"] is None else len(c["jobs"]),
                "partitions": None if c["partitions"] is None else len(c["partitions"]),
                "errors": len(c["errors"])} for i, c in enumerate(snapshot["clusters"])],
            "notes": ["CPU is wait4 usage for the CLI and descendants it waited for; excludes the profiler",
                "RSS sampling is every ~50ms; sums may double-count shared memory and miss short peaks",
                "No host names, paths, job contents or raw errors are included",
                "Synthetic runs exclude real transport and remote scheduler costs"]}
        if not args.host:
            log = root / "connections"
            report["synthetic_sessions"] = len(log.read_text().splitlines()) if log.exists() else 0
        print(json.dumps(report, indent=2))
        return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
