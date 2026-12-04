import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from hpc_monitor import cli


class DiscoveryTests(unittest.TestCase):
    def test_includes_aliases_quotes_equals_cycles_and_patterns(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".ssh").mkdir()
            (root / ".ssh/config").write_text('Host=alpha beta !excluded *.cluster\nInclude "extra file"\nHost alpha\nMatch exec "touch should-not-run"\nHost conditional\n')
            (root / ".ssh/extra file").write_text('Host "gpu-cluster" # comment\nInclude config\n')
            with patch.object(Path, "home", return_value=root), patch.object(cli, "run_process", side_effect=AssertionError("must stay local")):
                result = cli.aliases(root / ".ssh/config")
            self.assertEqual([h["alias"] for h in result["hosts"]], ["alpha", "beta", "gpu-cluster", "conditional"])
            self.assertEqual(result["warnings"], [])

    def test_missing_config_is_explained(self):
        self.assertIn("not found", cli.aliases("/no-such-ssh-config")["warnings"][0])


class ParserTests(unittest.TestCase):
    def test_job_arrays_long_names_and_pipe_characters(self):
        row = cli.SEP.join(["12_[1-99%4]", "gpu", "PENDING", "0:00", "2:00:00", "1", "8", "(Priority)", "a | long training job"])
        job = cli.parse_jobs([row])[0]
        self.assertEqual(job["id"], "12_[1-99%4]")
        self.assertEqual(job["name"], "a | long training job")
        self.assertEqual(job["cpus"], 8)

    def test_partition_groups_aggregate_but_shared_partitions_do_not(self):
        rows = [cli.SEP.join(fields) for fields in [
            ["gpu*", "up", "2:00:00", "1/1/0/2", "8/8/0/16", "gpu:a100:2"],
            ["gpu*", "up", "2:00:00", "0/0/1/1", "0/0/8/8", "gpu:h100:4"],
            ["debug", "down", "30:00", "1/1/1/3", "8/8/8/24", "(null)"],
        ]]
        result = cli.parse_partitions(rows)
        self.assertEqual(len(result), 2)
        self.assertTrue(result[0]["default"])
        self.assertEqual(result[0]["cpus"], dict(allocated=8, idle=8, other=8, total=24))
        self.assertEqual(result[0]["nodes"]["total"], 3)
        self.assertEqual(result[1]["availability"], "down")

    def test_invalid_counts_and_rows_are_not_silently_zero(self):
        for value in ("0/1", "0/1/2/8", "-1/1/0/0", "N/A"):
            with self.assertRaises(ValueError):
                cli.counts(value)
        with self.assertRaises(ValueError):
            cli.parse_jobs(["site banner in unexpected position"])

    def test_overall_resources_deduplicate_shared_nodes_and_exclude_closed_partitions(self):
        rows = [cli.SEP.join(fields) for fields in [
            ["batch*", "up", "infinite", "0/1/0/1", "0/64/0/64", "(null)", "node01"],
            ["debug", "up", "30:00", "0/1/0/1", "0/64/0/64", "(null)", "node01"],
            ["batch*", "up", "infinite", "1/0/0/1", "64/0/0/64", "(null)", "node02"],
            ["closed", "down", "infinite", "0/1/0/1", "0/64/0/64", "(null)", "node03"],
        ]]
        result = cli.parse_resources(rows)
        self.assertEqual(result["resources"]["nodes"], dict(allocated=1, idle=1, other=0, total=2))
        self.assertEqual(result["resources"]["cpus"]["total"], 128)
        self.assertEqual(result["partitions"][0]["nodes"]["total"], 2)
        self.assertEqual(result["partitions"][1]["nodes"]["total"], 1)
        self.assertEqual(cli.parse_resources([])["resources"]["nodes"]["total"], 0)

    def test_empty_queue_and_login_banners(self):
        output = "Welcome\nX:jobs\n\nX:jobs-end:0\n"
        self.assertEqual(cli.parse_jobs(cli.section(output, "X", "jobs")), [])
        with self.assertRaisesRegex(ValueError, "squeue exited 1"):
            cli.section(output.replace("end:0", "end:1"), "X", "jobs")


class TransportTests(unittest.TestCase):
    def test_jump_chain_disables_persistence_on_every_hop(self):
        def run(argv, *_):
            host = argv[-1]
            return 0, "hostname test\nproxyjump " + ("one,two" if host == "cluster" else "none") + "\n", ""
        with patch.object(cli, "run_process", side_effect=run):
            args = cli.transport("cluster", None, time.monotonic() + 5)
        self.assertEqual(args[-2:], ["--", "cluster"])
        outer_proxy = next(arg for arg in args if arg.startswith("ProxyCommand="))
        self.assertIn("[%%h]:%%p", outer_proxy)
        for expected_host in ("two", "one"):
            proxy = next(arg for arg in args if arg.startswith("ProxyCommand="))
            args = shlex.split(proxy.split("=", 1)[1])
            self.assertEqual(args[-1], expected_host)
            for option in ("ControlMaster=no", "ControlPath=none", "ControlPersist=no", "BatchMode=yes"):
                self.assertIn(option, args)
            self.assertIn("-W", args)

    def test_custom_proxy_and_invalid_alias_fail_before_connecting(self):
        with patch.object(cli, "run_process", return_value=(0, "proxycommand custom-tunnel\n", "")):
            with self.assertRaisesRegex(ValueError, "ProxyCommand"):
                cli.transport("cluster", None, time.monotonic() + 5)
        for host in ("-oProxyCommand=bad", "bad\nhost", ""):
            with self.assertRaises(ValueError):
                cli.transport(host, None, time.monotonic() + 5)

    def test_timeout_kills_descendant(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "leaked"
            child = f"import time,pathlib; time.sleep(.4); pathlib.Path({str(marker)!r}).touch()"
            parent = f"import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',{child!r}]); time.sleep(10)"
            with self.assertRaises(subprocess.TimeoutExpired):
                cli.run_process([sys.executable, "-c", parent], 0.15)
            time.sleep(0.5)
            self.assertFalse(marker.exists(), "descendant survived timeout")


class EndToEndTests(unittest.TestCase):
    def test_cli_remote_shell_contract_partial_failure_and_one_connection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = root / "connections"
            ssh = root / "ssh"
            ssh.write_text(f'''#!{sys.executable}
import os,subprocess,sys
if '-G' in sys.argv:
    print('hostname cluster\\nproxyjump none')
    sys.exit(0)
with open({str(log)!r}, 'a') as f: f.write('connect\\n')
sys.exit(subprocess.run(['sh', '-s'], input=sys.stdin.read(), text=True).returncode)
''')
            squeue = root / "squeue"
            squeue.write_text(f'''#!{sys.executable}
import os,sys
assert '--local' in sys.argv and any(a.startswith('--user=') for a in sys.argv)
if os.environ.get('FAIL_JOBS'): print('controller unavailable', file=sys.stderr); sys.exit(1)
print({cli.SEP!r}.join(['42','cpu','RUNNING','1:00','2:00','1','4','node01','simulation | trial']))
''')
            sinfo = root / "sinfo"
            sinfo.write_text(f'''#!{sys.executable}
import sys
assert '--local' in sys.argv and '--Node' in sys.argv
for i in range(3):
    print({cli.SEP!r}.join(['cpu*','up','1-00:00:00','1/0/0/1' if i == 0 else '0/1/0/1','4/0/0/4' if i == 0 else '0/4/0/4','(null)',f'node{{i}}']))
''')
            for file in (ssh, squeue, sinfo):
                file.chmod(0o755)
            with patch.dict(os.environ, {"PATH": str(root) + os.pathsep + os.environ["PATH"]}):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    code = cli.main(["check", "--host", "cluster", "--host", "cluster"])
                result = json.loads(output.getvalue())
                self.assertEqual(code, 0)
                self.assertEqual(len(result["clusters"]), 1)
                self.assertEqual(result["clusters"][0]["jobs"][0]["name"], "simulation | trial")
                self.assertEqual(result["clusters"][0]["resources"]["nodes"]["idle"], 2)
                self.assertEqual(log.read_text(), "connect\n")
                with patch.dict(os.environ, {"FAIL_JOBS": "1"}):
                    cluster = cli.check_host("cluster")
                self.assertEqual(cluster["status"], "partial")
                self.assertIsNone(cluster["jobs"])
                self.assertEqual(cluster["partitions"][0]["cpus"]["idle"], 8)
                self.assertIn("controller unavailable", cluster["errors"][-1])

    def test_timeout_is_json_error_not_empty_success(self):
        with patch.object(cli, "transport", side_effect=subprocess.TimeoutExpired("ssh", 1)):
            cluster = cli.check_host("slow", timeout=1)
        self.assertEqual(cluster["status"], "error")
        self.assertIsNone(cluster["jobs"])
        self.assertIn("timed out", cluster["errors"][0])


if __name__ == "__main__":
    unittest.main()
