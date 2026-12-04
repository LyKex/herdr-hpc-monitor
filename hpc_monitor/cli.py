"""Dependency-free CLI. stdout is always a single JSON document."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import glob
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import time
from urllib.parse import urlsplit
import uuid

SEP = "\x1f"
COUNTS = ("allocated", "idle", "other", "total")
JOB_FIELDS = ("id", "partition", "state", "elapsed", "time_limit", "nodes", "cpus", "reason", "name")


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def aliases(config):
    """Enumerate literal Host names, never run Match exec or contact any host.

    Includes inside conditional blocks are candidates too: OpenSSH decides their
    applicability when a selected alias is connected. Wildcards cannot enumerate
    machines. Relative user Include paths are relative to ~/.ssh, per OpenSSH.
    """
    found, warnings, visited = {}, [], set()

    def visit(path, depth=0):
        path = Path(path).expanduser().resolve()
        if path in visited:
            return
        if depth > 16:
            warnings.append(f"Include depth exceeded: {path}")
            return
        visited.add(path)
        try:
            lines = path.read_text().splitlines()
        except FileNotFoundError:
            if depth == 0:
                warnings.append(f"SSH config not found: {path}")
            return
        except OSError as exc:
            warnings.append(str(exc))
            return
        for number, line in enumerate(lines, 1):
            match = re.match(r"^\s*([A-Za-z]+)(?:\s*=\s*|\s+)(.*)$", line)
            if not match:
                continue
            key, value = match.groups()
            try:
                words = shlex.split(value, comments=True)
            except ValueError as exc:
                warnings.append(f"{path}:{number}: {exc}")
                continue
            if key.lower() == "include":
                for pattern in words:
                    expanded = Path(pattern).expanduser()
                    if not expanded.is_absolute():
                        expanded = Path.home() / ".ssh" / expanded
                    for included in sorted(glob.glob(str(expanded))):
                        visit(included, depth + 1)
            elif key.lower() == "host":
                for name in words:
                    if not name.startswith(("!", "-")) and not any(c in name for c in "*?[]"):
                        found.setdefault(name, {"alias": name, "source": str(path)})

    visit(config)
    return {"schema_version": 1, "hosts": list(found.values()), "warnings": warnings}


def run_process(argv, timeout, stdin=None):
    """Kill the entire local SSH/proxy process group on a deadline."""
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            errors="replace", start_new_session=True)
    try:
        stdout, stderr = proc.communicate(stdin, timeout=max(0.01, timeout))
        return proc.returncode, stdout, stderr
    except BaseException:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.communicate()
        raise


def ssh_base(config):
    # Command-line options take precedence over user and system SSH config.
    options = ["BatchMode=yes", "ConnectTimeout=5", "ConnectionAttempts=1",
               "ControlMaster=no", "ControlPath=none", "ControlPersist=no",
               "ClearAllForwardings=yes", "ForwardAgent=no", "ForwardX11=no",
               "PermitLocalCommand=no", "RequestTTY=no", "RemoteCommand=none",
               "SessionType=default", "ForkAfterAuthentication=no", "StdinNull=no",
               "StrictHostKeyChecking=yes", "ServerAliveInterval=5", "ServerAliveCountMax=1"]
    result = ["ssh", "-T"]
    if config is not None:
        result += ["-F", str(Path(config).expanduser())]
    for option in options:
        result += ["-o", option]
    return result


def transport(host, config, deadline, jumps=None, seen=(), port=None):
    if not host or host.startswith("-") or any(c.isspace() or ord(c) < 32 for c in host):
        raise ValueError("Invalid SSH alias")
    if host in seen or len(seen) > 8:
        raise ValueError("Cyclic or excessive ProxyJump chain")
    args = ssh_base(config)
    if port:
        args += ["-p", str(port)]
    code, output, error = run_process(args + ["-G", "--", host], deadline - time.monotonic())
    if code:
        raise ValueError(error.strip() or "Could not resolve SSH config")
    effective = dict(line.split(None, 1) for line in output.splitlines() if " " in line)
    proxy = effective.get("proxycommand", "none")
    if proxy != "none":
        raise ValueError("Custom ProxyCommand is unsupported: use ProxyJump so all SSH hops can be bounded")
    chain = jumps if jumps is not None else effective.get("proxyjump", "none")
    if chain and chain != "none":
        parts = chain.split(",")
        jump = parts[-1]
        parsed = urlsplit(jump if jump.startswith("ssh://") else "ssh://" + jump)
        if not parsed.hostname or parsed.password:
            raise ValueError("Invalid ProxyJump")
        target = (parsed.username + "@" if parsed.username else "") + parsed.hostname
        proxy_args = transport(target, config, deadline,
                               ",".join(parts[:-1]) if len(parts) > 1 else None,
                               seen + (host,), parsed.port)
        # Nested proxy tokens belong to the child SSH, not this expansion layer.
        proxy_args = [arg.replace("%", "%%") for arg in proxy_args]
        # Insert -W before -- host. Quote each argument; %h/%p are OpenSSH tokens.
        proxy_args[-2:-2] = ["-W", "[%h]:%p"]
        args += ["-o", "ProxyCommand=" + shlex.join(proxy_args)]
    return args + ["--", host]


def remote_script(token):
    job_format = SEP.join(("%i", "%P", "%T", "%M", "%l", "%D", "%C", "%R", "%j"))
    part_format = SEP.join(("%P", "%a", "%l", "%F", "%C", "%G", "%N"))
    # POSIX sh remotely; no remote Python, files, agent, daemon or install needed.
    return f"""export LC_ALL=C
unset SQUEUE_FORMAT SQUEUE_FORMAT2 SQUEUE_SORT SQUEUE_STATES SQUEUE_USERS SQUEUE_ACCOUNT SQUEUE_PARTITION SQUEUE_QOS SQUEUE_NAMES SQUEUE_FEDERATION SLURM_CLUSTERS SINFO_FORMAT SINFO_PARTITION SINFO_STATES
printf '\\n{token}:jobs\\n'
squeue --local --noheader --user="$(id -un)" --format={shlex.quote(job_format)}
j=$?
printf '\\n{token}:jobs-end:%s\\n{token}:partitions\\n' "$j"
sinfo --local --Node --noheader --format={shlex.quote(part_format)}
p=$?
printf '\\n{token}:partitions-end:%s\\n' "$p"
"""


def section(output, token, name):
    # splitlines() treats the field separator as a line boundary: use '\n'.
    lines = output.split("\n")
    start = lines.index(f"{token}:{name}") + 1
    end = next(i for i in range(start, len(lines)) if lines[i].startswith(f"{token}:{name}-end:"))
    code = int(lines[end].rsplit(":", 1)[1])
    if code:
        raise ValueError(f"{'squeue' if name == 'jobs' else 'sinfo'} exited {code}")
    return [line for line in lines[start:end] if line.strip()]


def parse_jobs(lines):
    jobs = []
    for line in lines:
        values = line.split(SEP, len(JOB_FIELDS) - 1)
        if len(values) != len(JOB_FIELDS):
            raise ValueError("Unexpected squeue output")
        job = dict(zip(JOB_FIELDS, (value.strip() for value in values)))
        for key in ("nodes", "cpus"):
            job[key] = int(job[key])
        jobs.append(job)
    return jobs


def counts(value):
    values = [int(part) for part in value.split("/")]
    if len(values) != 4 or min(values) < 0 or sum(values[:3]) != values[3]:
        raise ValueError("Unexpected Slurm resource counts")
    return dict(zip(COUNTS, values))


def parse_partitions(lines):
    partitions = {}
    for line in lines:
        fields = [part.strip() for part in line.split(SEP)]
        if len(fields) != 6:
            raise ValueError("Unexpected sinfo output")
        name, availability, limit, node_counts, cpu_counts, gres = fields
        default = name.endswith("*")
        name = name.rstrip("*")
        part = partitions.setdefault(name, {"name": name, "default": default,
            "availability": availability, "time_limit": limit,
            "nodes": dict.fromkeys(COUNTS, 0), "cpus": dict.fromkeys(COUNTS, 0), "gres": []})
        for key, raw in (("nodes", node_counts), ("cpus", cpu_counts)):
            for state, value in counts(raw).items():
                part[key][state] += value
        if gres not in ("", "(null)", "N/A") and gres not in part["gres"]:
            part["gres"].append(gres)
    return list(partitions.values())


def parse_resources(lines):
    """Keep per-partition totals, but count each eligible node once overall."""
    partition_lines, seen_pairs, all_nodes, eligible = [], set(), {}, set()
    for line in lines:
        fields = [field.strip() for field in line.split(SEP)]
        if len(fields) != 7:
            raise ValueError("Unexpected per-node sinfo output")
        partition, availability, _, node_counts, cpu_counts, _, node = fields
        value = {"nodes": counts(node_counts), "cpus": counts(cpu_counts)}
        if value["nodes"]["total"] != 1 or not node or any(c in node for c in "[], "):
            raise ValueError("Expected one named node per sinfo row")
        if node in all_nodes and all_nodes[node] != value:
            raise ValueError("Inconsistent counts for a node shared by partitions")
        all_nodes[node] = value
        pair = (partition, node)
        if pair not in seen_pairs:
            partition_lines.append(SEP.join(fields[:6]))
            seen_pairs.add(pair)
        if availability == "up":
            eligible.add(node)
    resources = {key: {state: sum(all_nodes[node][key][state] for node in eligible)
                       for state in COUNTS} for key in ("nodes", "cpus")}
    return {"partitions": parse_partitions(partition_lines), "resources": resources}


def check_host(host, config=None, timeout=15):
    started = time.monotonic()
    result = {"host": host, "checked_at": timestamp(), "status": "error",
              "jobs": None, "partitions": None, "resources": None, "errors": []}
    try:
        deadline = started + timeout
        args = transport(host, config, deadline)
        token = "HPC_" + uuid.uuid4().hex
        code, output, error = run_process(args + ["sh -s"], deadline - time.monotonic(), remote_script(token))
        if code:
            raise ValueError(error.strip() or f"SSH exited {code}")
        for name, parser in (("jobs", parse_jobs), ("partitions", parse_resources)):
            try:
                parsed = parser(section(output, token, name))
                if name == "partitions":
                    result.update(parsed)
                else:
                    result[name] = parsed
            except (ValueError, StopIteration) as exc:
                result["errors"].append(f"{name}: {exc or 'missing response frame'}")
        if result["errors"] and error.strip():
            result["errors"].append(error.strip()[-2000:])
        good = sum(result[key] is not None for key in ("jobs", "partitions"))
        result["status"] = ("error", "partial", "ok")[good]
    except subprocess.TimeoutExpired:
        result["errors"].append(f"SSH/Slurm check timed out after {timeout:g}s")
    except (OSError, ValueError) as exc:
        result["errors"].append(str(exc))
    result["duration_ms"] = round((time.monotonic() - started) * 1000)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    discover = sub.add_parser("hosts", help="List literal SSH aliases locally; no connections")
    discover.add_argument("--ssh-config", default=str(Path.home() / ".ssh/config"))
    check = sub.add_parser("check", help="One snapshot of explicitly selected Slurm hosts")
    check.add_argument("--host", action="append", required=True)
    check.add_argument("--ssh-config", help="Alternate config (default: OpenSSH's normal config)")
    check.add_argument("--timeout", type=float, default=15, help="Total seconds per host, including SSH config resolution")
    check.add_argument("--parallel", type=int, default=4)
    args = parser.parse_args(argv)
    if args.command == "hosts":
        result = aliases(args.ssh_config)
        code = 0
    else:
        if not 0 < args.timeout <= 120 or not 1 <= args.parallel <= 16:
            parser.error("timeout must be 0–120 seconds and parallel must be 1–16")
        hosts = list(dict.fromkeys(args.host))
        with ThreadPoolExecutor(max_workers=args.parallel) as pool:
            clusters = list(pool.map(lambda host: check_host(host, args.ssh_config, args.timeout), hosts))
        result = {"schema_version": 1, "generated_at": timestamp(), "clusters": clusters}
        code = int(any(cluster["status"] != "ok" for cluster in clusters))
    print(json.dumps(result, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
