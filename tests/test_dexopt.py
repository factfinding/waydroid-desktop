import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from waydroid_desktop import berberis, dexopt

JOB = "3f1c2b6e-0a4d-4c55-9f2e-5b7d1e2a9c10"


def file_line(path, status, cpu=0, size=0):
    return (f"DexContainerFileDexoptResult{{dexContainerFile={path}, primaryAbi=true, abi=loongarch64, "
            f"actualCompilerFilter=speed-profile, status={status}, dex2oatWallTimeMillis={cpu * 2}, "
            f"dex2oatCpuTimeMillis={cpu}, sizeBytes={size}, sizeBeforeBytes=0, extendedStatusFlags=[]}}")


# `cmd package art dexopt-packages -r bg-dexopt` as ArtShellCommand prints it.
OUTPUT = [
    f"Job running. To cancel it, run 'pm art cancel {JOB}' in a separate shell.",
    "Dexopting apps (main pass): 0%",
    "Dexopting apps (main pass): 50%",
    "Dexopting apps (main pass): 100%",
    "Dexopting apps (supplementary pass): 100%",
    "Result of dexopting apps (main pass):",
    "[tv.danmaku.bili]",
    file_line("/data/app/x/base.apk", "PERFORMED", 9000, 40 << 20),
    file_line("/data/app/x/split_config.apk", "SKIPPED"),
    "[com.android.systemui]",
    file_line("/system_ext/priv-app/SystemUI/SystemUI.apk", "SKIPPED"),
    "[com.example.broken]",
    file_line("/data/app/y/base.apk", "FAILED"),
    "Final Status: FAILED",
    "Result of dexopting apps (supplementary pass):",
    "Final Status: SKIPPED",
]


class OutputTests(unittest.TestCase):
    def test_progress_results_and_job(self):
        output = dexopt.Output()
        changes = [line for line in OUTPUT if output.feed(line + "\n")]
        self.assertEqual(output.job, JOB)
        self.assertEqual(changes[:3], OUTPUT[:3])
        self.assertEqual((output.stage, output.percent), ("supplementary", 100))
        self.assertEqual(output.summary(), {
            "packages": {"skipped": 1, "performed": 1, "cancelled": 0, "failed": 1},
            "performed_packages": ["tv.danmaku.bili"],
            "failed_packages": ["com.example.broken"],
            "dex2oat_cpu_ms": 9000,
            "compiled_bytes": 40 << 20,
        })
        self.assertFalse(output.cancelled)

    def test_cancelled_run(self):
        output = dexopt.Output()
        for line in ["Dexopting apps (main pass): 20%", "Result of dexopting apps (main pass):",
                     "[a.b]", file_line("/data/app/a/base.apk", "CANCELLED"), "Final Status: CANCELLED"]:
            output.feed(line)
        self.assertTrue(output.cancelled)
        self.assertEqual(output.summary()["packages"]["cancelled"], 1)

    def test_other_lines_are_ignored(self):
        output = dexopt.Output()
        for line in ["[not a package]", "Dexopting apps (main pass): 999%", "status=PERFORMED",
                     "run 'pm art cancel ../../x'"]:
            output.feed(line)
        self.assertEqual(output.job, None)
        self.assertEqual(output.percent, 100)
        self.assertEqual(output.summary()["packages"], {"skipped": 0, "performed": 0, "cancelled": 0, "failed": 0})


class FakeProcess:
    def __init__(self, lines, code):
        self.stdout = iter(line + "\n" for line in lines)
        self.code = code

    def wait(self):
        return self.code


class StateTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.patches = [patch.object(dexopt, "STATE", str(root / "lib/dexopt.json")),
                        patch.object(dexopt, "LOCK", str(root / "run/dexopt.lock"))]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in self.patches:
            item.stop()
        self.directory.cleanup()

    def test_no_state_before_the_first_run(self):
        self.assertIsNone(dexopt.status())

    def test_a_running_state_without_its_runner_is_interrupted(self):
        dexopt.write_state(dexopt.initial_state())
        self.assertEqual(dexopt.status()["state"], "interrupted")
        self.assertEqual(oct(os.stat(dexopt.STATE).st_mode & 0o777), "0o644")

    def test_runner_records_progress_and_the_result(self):
        cleanup = subprocess.CompletedProcess([], 0, stdout="Freed 123456 bytes\n")
        state = dexopt.initial_state()
        with patch.object(dexopt.subprocess, "Popen", return_value=FakeProcess(OUTPUT, 0)) as popen, \
                patch.object(dexopt.subprocess, "run", return_value=cleanup) as run:
            dexopt.run(state, lambda: "RUNNING")
        self.assertEqual(popen.call_args[0][0][-6:], ["/system/bin/cmd", "package", "art", "dexopt-packages", "-r",
                                                      "bg-dexopt"])
        self.assertEqual(run.call_args[0][0][-4:], ["/system/bin/cmd", "package", "art", "cleanup"])
        result = dexopt.read_state()
        self.assertEqual(result["state"], "finished")
        self.assertEqual(result["freed"], 123456)
        self.assertEqual(result["packages"]["performed"], 1)
        self.assertIsNone(result["job"])
        self.assertGreaterEqual(result["finished"], result["started"])

    def test_runner_reports_an_android_that_stopped(self):
        with patch.object(dexopt.subprocess, "Popen", return_value=FakeProcess(OUTPUT[:3], 1)), \
                patch.object(dexopt.subprocess, "run") as run:
            dexopt.run(dexopt.initial_state(), lambda: "STOPPED")
            run.assert_not_called()
        result = dexopt.read_state()
        self.assertEqual(result["state"], "failed")
        self.assertIn("停止", result["error"])
        with patch.object(dexopt.subprocess, "Popen", return_value=FakeProcess(["Error: no such service"], 0)):
            dexopt.run(dexopt.initial_state(), lambda: "RUNNING")
        self.assertIn("Error: no such service", dexopt.read_state()["error"])

    def test_runner_records_a_cancelled_run_without_cleanup(self):
        lines = OUTPUT[:2] + ["Result of dexopting apps (main pass):", "[a.b]",
                              file_line("/data/app/a/base.apk", "CANCELLED"), "Final Status: CANCELLED"]
        with patch.object(dexopt.subprocess, "Popen", return_value=FakeProcess(lines, 0)), \
                patch.object(dexopt.subprocess, "run") as run:
            dexopt.run(dexopt.initial_state(), lambda: "RUNNING")
            run.assert_not_called()
        self.assertEqual(dexopt.read_state()["state"], "cancelled")

    def test_start_runs_one_detached_runner(self):
        marker = Path(self.directory.name) / "runs"

        def fake_run(state, container_state):
            with marker.open("a") as file:
                file.write("run\n")
            time.sleep(0.5)
            dexopt.write_state({**state, "state": "finished", "finished": time.time()})

        with patch.object(dexopt, "run", fake_run):
            first = dexopt.start(lambda: "RUNNING")
            self.assertEqual(first["state"], "running")
            self.assertTrue(dexopt.lock_held())
            second = dexopt.start(lambda: "RUNNING")
            self.assertEqual(second["started"], first["started"])
            for _ in range(100):
                if not dexopt.lock_held():
                    break
                time.sleep(0.05)
        self.assertEqual(marker.read_text(), "run\n")
        self.assertEqual(dexopt.status()["state"], "finished")

    def test_cancel_sends_the_job_id(self):
        dexopt.write_state({**dexopt.initial_state(), "job": JOB})
        with patch.object(dexopt, "lock_held", return_value=True), \
                patch.object(dexopt.subprocess, "run",
                             return_value=subprocess.CompletedProcess([], 0, stdout="Job cancelled\n")) as run, \
                patch.object(dexopt.time, "sleep"):
            dexopt.cancel(lambda: "RUNNING")
        self.assertEqual(run.call_args[0][0][-5:], ["/system/bin/cmd", "package", "art", "cancel", JOB])
        dexopt.write_state({**dexopt.initial_state(), "job": "x; reboot"})
        with patch.object(dexopt, "lock_held", return_value=True), \
                patch.object(dexopt.subprocess, "run") as run:
            with self.assertRaises(RuntimeError):
                dexopt.cancel(lambda: "RUNNING")
            run.assert_not_called()


class HelperTests(unittest.TestCase):
    def helper(self, argv, state="RUNNING"):
        with patch.object(berberis.os, "geteuid", return_value=0), \
                patch.object(berberis, "container_state", return_value=state), \
                patch.object(berberis.os.environ, "clear"), patch.object(berberis.os.environ, "update"), \
                patch.object(dexopt, "start", return_value={"state": "running"}) as start, \
                patch.object(dexopt, "status", return_value=None), \
                patch("builtins.print") as output:
            code = berberis.privileged_main(argv)
        return code, json.loads(output.call_args[0][0]), start

    def test_helper_words(self):
        self.assertEqual(self.helper(["dexopt", "status"])[:2], (0, {"dexopt": None}))
        code, result, start = self.helper(["dexopt", "start"])
        self.assertEqual((code, result), (0, {"dexopt": {"state": "running"}}))
        start.assert_called_once()
        for argv in (["dexopt"], ["dexopt", "start", "now"], ["dexopt", "run"], ["dexopt", "--help"]):
            code, result, start = self.helper(argv)
            self.assertEqual(code, 1, argv)
            self.assertIn("用法", result["error"])
            start.assert_not_called()

    def test_start_needs_a_running_android(self):
        for state, text in (("FROZEN", "已暂停"), ("STOPPED", "未运行")):
            code, result, start = self.helper(["dexopt", "start"], state)
            self.assertEqual(code, 1)
            self.assertIn(text, result["error"])
            start.assert_not_called()

    def test_bridge_sends_only_start_and_cancel(self):
        from waydroid_desktop import bridge
        service = bridge.Service()
        with patch.object(bridge.runtime, "status", return_value={"boot": True, "container": "RUNNING"}), \
                patch.object(berberis, "call", return_value={"dexopt": None}) as call:
            service.dispatch("dexopt", {"action": "start"})
            self.assertEqual(call.call_args[0][0], ["dexopt", "start"])
            for params in ({}, {"action": "status"}, {"action": "start", "now": True}, {"action": ["start"]}):
                with self.assertRaises(ValueError, msg=params):
                    service.dispatch("dexopt", params)
            self.assertEqual(call.call_count, 1)
        with self.assertRaises(ValueError):
            berberis.compile_apps("rm")


if __name__ == "__main__":
    unittest.main()
