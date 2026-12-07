#!/usr/bin/env python3
"""Sample an explicitly selected process tree, without recording arguments or paths."""
import argparse
import json
import subprocess
import time


def process_table():
    output = subprocess.check_output(
        ["ps", "-axo", "pid=,ppid=,rss=,time=,comm="], text=True)
    rows = {}
    for line in output.splitlines():
        fields = line.split(None, 4)
        if len(fields) != 5:
            continue
        pid, parent, rss, cpu, name = fields
        days, _, clock = cpu.rpartition("-")
        seconds = 0.0
        for part in clock.split(":"):
            seconds = seconds * 60 + float(part)
        rows[int(pid)] = {"parent": int(parent), "rss_kib": int(rss),
                          "cpu_seconds": seconds + (int(days) * 86400 if days else 0),
                          "ssh": name.rsplit("/", 1)[-1] == "ssh"}
    return rows


def descendants(rows, pid):
    selected = {pid} if pid in rows else set()
    while True:
        extra = {p for p, row in rows.items() if row["parent"] in selected} - selected
        if not extra:
            return selected
        selected |= extra


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--seconds", type=float, default=40)
    parser.add_argument("--interval", type=float, default=0.5)
    args = parser.parse_args()
    if args.pid <= 0 or not 0 < args.seconds <= 3600 or not 0.1 <= args.interval <= 10:
        parser.error("positive PID, duration <=3600s, interval 0.1–10s required")
    start = time.monotonic()
    samples = []
    seen_ssh = set()
    while True:
        rows = process_table()
        if args.pid not in rows:
            break
        tree = descendants(rows, args.pid)
        seen_ssh |= {p for p in tree if rows[p]["ssh"]}
        samples.append({"elapsed": time.monotonic() - start, **rows[args.pid],
                        "tree_rss_kib": sum(rows[p]["rss_kib"] for p in tree),
                        "ssh_processes": sum(rows[p]["ssh"] for p in tree)})
        if time.monotonic() - start >= args.seconds:
            break
        time.sleep(max(0, min(args.interval, args.seconds - (time.monotonic() - start))))
    if not samples:
        parser.error("PID not found")
    first, last = samples[0], samples[-1]
    elapsed = last["elapsed"] - first["elapsed"]
    cpu = last["cpu_seconds"] - first["cpu_seconds"]
    print(json.dumps({"scope": "Whole selected process; includes every mod and terminal, not plugin attribution",
        "duration_seconds": elapsed, "samples": len(samples), "root_cpu_seconds": cpu,
        "root_cpu_percent_one_core": 100 * cpu / elapsed if elapsed else None,
        "root_rss_start_mib": first["rss_kib"] / 1024,
        "root_rss_end_mib": last["rss_kib"] / 1024,
        "root_rss_peak_mib": max(row["rss_kib"] for row in samples) / 1024,
        "tree_rss_peak_mib": max(row["tree_rss_kib"] for row in samples) / 1024,
        "ssh_pids_observed": len(seen_ssh),
        "max_simultaneous_ssh_observed": max(row["ssh_processes"] for row in samples),
        "note": "RSS sum can double-count shared pages; short-lived processes between samples are missed"}, indent=2))


if __name__ == "__main__":
    main()
