import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from waydroid_desktop import berberis, distributions, doctor
from test_core import compatible, states


class CtlWordsTests(unittest.TestCase):
    def test_valid_requests_map_to_fixed_words(self):
        cases = [
            ("mode", {"mode": "selected"}, ["mode", "selected"]),
            ("pause", {}, ["pause"]),
            ("resume", {}, ["resume"]),
            ("workers", {"workers": 3}, ["workers", "3"]),
            ("app", {"package": "com.miHoYo.ys", "policy": "on"}, ["app", "com.miHoYo.ys", "on"]),
            ("clear", {"package": "com.a.b"}, ["clear", "com.a.b", "all"]),
            ("clear", {"package": "com.a.b", "scope": "jit", "stop": True}, ["clear", "com.a.b", "jit", "stop"]),
            ("rebuild", {"package": "com.a.b"}, ["rebuild", "com.a.b"]),
        ]
        for action, params, words in cases:
            self.assertEqual(berberis.ctl_words(action, params), words)

    def test_invalid_requests_are_rejected(self):
        bad = [
            ("mode", {"mode": "fast"}),
            ("workers", {"workers": 0}),
            ("workers", {"workers": 5}),
            ("workers", {"workers": "2"}),
            ("workers", {"workers": True}),
            ("workers", {}),
            ("app", {"package": "com.a.b", "policy": "maybe"}),
            ("app", {"package": "-h", "policy": "on"}),
            ("app", {"package": "com.a.b;id", "policy": "on"}),
            ("clear", {"package": "../x"}),
            ("clear", {"package": "com.a.b", "scope": "everything"}),
            ("clear", {"package": "com.a.b", "stop": "yes"}),
            ("rebuild", {}),
            ("shell", {}),
        ]
        for action, params in bad:
            with self.assertRaises(ValueError, msg=(action, params)):
                berberis.ctl_words(action, params)

    def test_helper_accepts_only_what_the_bridge_produces(self):
        self.assertEqual(berberis.helper_words(["status"]), ["status"])
        self.assertEqual(berberis.helper_words(["manage", "clear", "com.a.b", "jit", "stop"]),
                         ["clear", "com.a.b", "jit", "stop"])
        self.assertEqual(berberis.helper_words(["manage", "workers", "2"]), ["workers", "2"])
        for argv in (["manage", "workers", "9"], ["manage", "workers", "02"], ["manage", "workers"]):
            with self.assertRaises(ValueError, msg=argv):
                berberis.helper_words(argv)
        for argv in ([], ["status", "extra"], ["manage"], ["manage", "status"], ["manage", "clear", "com.a.b"],
                     ["manage", "clear", "com.a.b", "jit", "now"], ["manage", "app", "com.a.b", "on", "x"],
                     ["manage", "mode", "all", "selected"], ["run", "id"]):
            with self.assertRaises(ValueError, msg=argv):
                berberis.helper_words(argv)

    def test_service_errors_surface(self):
        with self.assertRaisesRegex(RuntimeError, "unknown package"):
            berberis.parse('{"error":"unknown package com.a.b"}')
        with self.assertRaisesRegex(RuntimeError, "is running"):
            berberis.parse('{"aot":null,"jit":null,"error":"com.a.b is running"}')
        with self.assertRaisesRegex(RuntimeError, "denied"):
            berberis.parse('{"aot":{"error":"permission denied"},"jit":null}')
        with self.assertRaisesRegex(RuntimeError, "无法识别"):
            berberis.parse("Segmentation fault")
        self.assertEqual(berberis.parse('{"ok":true,"mode":"all"}')["mode"], "all")

    def test_helper_refuses_a_frozen_container_without_running_commands(self):
        with patch.object(berberis.os, "geteuid", return_value=0), \
                patch.object(berberis, "container_state", return_value="FROZEN"), \
                patch.object(berberis.os.environ, "clear"), patch.object(berberis.os.environ, "update"), \
                patch.object(berberis.subprocess, "run") as run, patch("builtins.print") as output:
            self.assertEqual(berberis.privileged_main(["status"]), 1)
            run.assert_not_called()
        self.assertIn("已暂停", json.loads(output.call_args[0][0])["error"])

    def test_helper_forwards_only_json(self):
        result = subprocess.CompletedProcess([], 0, stdout='{"aot":{"mode":"all"},"jit":{}}\n', stderr="")
        with patch.object(berberis.os, "geteuid", return_value=0), \
                patch.object(berberis, "container_state", return_value="RUNNING"), \
                patch.object(berberis.os.environ, "clear"), patch.object(berberis.os.environ, "update"), \
                patch.object(berberis.subprocess, "run", return_value=result) as run, \
                patch("builtins.print") as output:
            self.assertEqual(berberis.privileged_main(["manage", "mode", "all"]), 0)
        self.assertEqual(run.call_args[0][0][-3:], ["ctl", "mode", "all"])
        self.assertEqual(json.loads(output.call_args[0][0])["aot"]["mode"], "all")
        old = subprocess.CompletedProcess([], 2, stdout="usage: berberis_aot serve ...", stderr="")
        with patch.object(berberis.os, "geteuid", return_value=0), \
                patch.object(berberis, "container_state", return_value="RUNNING"), \
                patch.object(berberis.os.environ, "clear"), patch.object(berberis.os.environ, "update"), \
                patch.object(berberis.subprocess, "run", return_value=old), patch("builtins.print") as output:
            self.assertEqual(berberis.privileged_main(["status"]), 1)
        self.assertIn("不支持缓存管理", json.loads(output.call_args[0][0])["error"])


class AoscTests(unittest.TestCase):
    def aosc(self):
        facts = compatible()
        facts["distro"] = {"ID": "aosc", "PRETTY_NAME": "AOSC OS 14.0.1 (Naïve)"}
        return facts

    def test_aosc_is_a_supported_distribution(self):
        self.assertEqual(states(self.aosc())["distro"], "ok")
        adapter = distributions.for_system({"ID": "aosc"})
        self.assertEqual(adapter.runtime, "waydroid-runtime-aosc.deb")
        self.assertIn("gbinder-python", adapter.packages)
        self.assertNotIn("python3-gbinder", adapter.packages)
        commands = adapter.dependency_commands(Path("/usr/share/waydroid-desktop/waydroid-runtime-aosc.deb"))
        self.assertEqual(commands[-1][:2], ["apt-get", "install"])
        self.assertEqual(adapter.post_install_commands(), (["apt-mark", "hold", "waydroid"],))

    def test_16k_aosc_kernel_points_to_the_4k_flavour(self):
        facts = self.aosc()
        facts["pages"] = 16384
        check = next(c for c in doctor.assess(facts) if c["id"] == "pages")
        self.assertEqual(check["state"], "blocked")
        self.assertIn("4k", check["detail"])

    def test_unpatched_waydroid_is_install_work(self):
        facts = self.aosc()
        facts.update(waydroid=True, waydroid_loongarch=False)
        check = next(c for c in doctor.assess(facts) if c["id"] == "runtime")
        self.assertEqual(check["state"], "fix")
        self.assertIn("不支持 LoongArch64", check["detail"])
        facts["waydroid_loongarch"] = True
        self.assertEqual(states(facts)["runtime"], "ok")

    def test_arch_detection_reads_the_installed_helper(self):
        with tempfile.TemporaryDirectory() as temp:
            arch = Path(temp) / "arch.py"
            arch.write_text('    "loongarch64": "loongarch64",\n')
            self.assertTrue(doctor.waydroid_supports_loongarch(arch))
            arch.write_text('    "aarch64": "arm64",\n')
            self.assertFalse(doctor.waydroid_supports_loongarch(arch))
            self.assertFalse(doctor.waydroid_supports_loongarch(Path(temp) / "missing.py"))


if __name__ == "__main__":
    unittest.main()
