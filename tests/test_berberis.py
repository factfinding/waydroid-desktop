import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from waydroid_desktop import berberis, distributions, doctor
from test_core import compatible, states


class FzSettingsTests(unittest.TestCase):
    CFG = "[waydroid]\narch = loongarch64\n\n[properties]\nberberis.unified_native = 1\nberberis.native_fz = 1\n\n"

    def test_words(self):
        self.assertEqual(berberis.ctl_words("fz", {"value": "exact"}), ["fz", "exact"])
        self.assertEqual(berberis.ctl_words("fz-app", {"package": "com.miHoYo.ys", "value": "ignore"}),
                         ["fz-app", "com.miHoYo.ys", "ignore"])
        for action, params in (("fz", {"value": "fast"}), ("fz", {}), ("fz-app", {"value": "exact"}),
                               ("fz-app", {"package": "x;id", "value": "exact"})):
            with self.assertRaises(ValueError, msg=(action, params)):
                berberis.ctl_words(action, params)
        self.assertEqual(berberis.helper_words(["manage", "fz-app", "com.a.b", "default"]),
                         ["fz-app", "com.a.b", "default"])
        self.assertEqual(berberis.ctl_words("nan", {"value": "exact"}), ["nan", "exact"])
        self.assertEqual(berberis.ctl_words("estimate", {"value": "default"}),
                         ["estimate", "default"])
        self.assertEqual(berberis.helper_words(["manage", "estimate", "exact"]), ["estimate", "exact"])
        self.assertEqual(berberis.helper_words(["manage", "fp-app", "com.a.b", "ignore"]),
                         ["fp-app", "com.a.b", "ignore"])
        for action, params in (("nan", {"value": "fast"}), ("fp-app", {"value": "exact"})):
            with self.assertRaises(ValueError, msg=(action, params)):
                berberis.ctl_words(action, params)
        for argv in (["manage", "fz"], ["manage", "fz", "exact", "x"], ["manage", "fz-app", "com.a.b"]):
            with self.assertRaises(ValueError, msg=argv):
                berberis.helper_words(argv)

    def test_property_names_are_lower_case(self):
        self.assertEqual(berberis.fz_property(), "berberis.fz_ignore")
        self.assertEqual(berberis.fz_property("com.miHoYo.ys.bilibili"),
                         "berberis.fz_ignore.com.mihoyo.ys.bilibili")

    def test_cfg_edits_only_the_key(self):
        name = berberis.fz_property("com.miHoYo.ys")
        added = berberis.set_cfg_property(self.CFG, name, "0")
        self.assertIn(name + " = 0\n", added)
        self.assertTrue(added.startswith("[waydroid]\narch = loongarch64\n"))
        changed = berberis.set_cfg_property(added.replace(name, name.upper()), name, "1")
        self.assertEqual(changed.count("fz_ignore"), 1)
        self.assertIn(name + " = 1\n", changed)
        self.assertEqual(berberis.set_cfg_property(changed, name, None).count("fz_ignore"), 0)
        self.assertEqual(berberis.fz_settings(changed), {"global": None, "apps": {"com.mihoyo.ys": "1"}})
        # A key inside another section is not a property.
        other = "[waydroid]\nberberis.fz_ignore = 0\n"
        result = berberis.set_cfg_property(other, "berberis.fz_ignore", "1")
        self.assertEqual(result, other + "[properties]\nberberis.fz_ignore = 1\n")
        self.assertEqual(berberis.fz_settings(result)["global"], "1")
        # Before a following section, and without a final newline.
        later = "[properties]\na = 1\n[other]\nb = 2"
        self.assertEqual(berberis.set_cfg_property(later, "berberis.fz_ignore", "0"),
                         "[properties]\na = 1\nberberis.fz_ignore = 0\n[other]\nb = 2")

    def test_prop_file_edits(self):
        base = "ro.a=1\nberberis.native_fz=1"
        added = berberis.set_prop_line(base, "berberis.fz_ignore", "0")
        self.assertEqual(added, "ro.a=1\nberberis.native_fz=1\nberberis.fz_ignore=0\n")
        self.assertEqual(berberis.set_prop_line(added, "berberis.fz_ignore", "1"),
                         "ro.a=1\nberberis.native_fz=1\nberberis.fz_ignore=1\n")
        self.assertEqual(berberis.set_prop_line(added, "berberis.fz_ignore", None),
                         "ro.a=1\nberberis.native_fz=1\n")

    def test_helper_persists_without_android_and_sets_live_property_when_running(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg, base = Path(directory, "waydroid.cfg"), Path(directory, "waydroid_base.prop")
            cfg.write_text(self.CFG)
            base.write_text("ro.a=1\n")
            with patch.object(berberis, "CFG", str(cfg)), patch.object(berberis, "BASE_PROP", str(base)), \
                    patch.object(berberis.subprocess, "run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, "", "")
                stopped = berberis.apply_fz(["fz-app", "com.A.b", "exact"], "STOPPED")
                run.assert_not_called()
                self.assertFalse(stopped["live"])
                self.assertEqual(stopped["fz"]["apps"], {"com.a.b": "0"})
                self.assertIn("berberis.fz_ignore.com.a.b=0\n", base.read_text())
                running = berberis.apply_fz(["fz", "exact"], "RUNNING")
                self.assertTrue(running["live"])
                self.assertEqual(run.call_args[0][0][-3:], ["/system/bin/setprop", "berberis.fz_ignore", "0"])
                berberis.apply_fz(["fz-app", "com.A.b", "default"], "RUNNING")
                self.assertEqual(run.call_args[0][0][-1], "")
                self.assertNotIn("com.a.b", cfg.read_text() + base.read_text())
                self.assertEqual(berberis.fz_settings(cfg.read_text()), {"global": "0", "apps": {}})
                # fp-app sets FZ and NaN handling of one app together.
                both = berberis.apply_fz(["fp-app", "com.A.b", "exact"], "RUNNING")
                self.assertEqual(both["properties"], ["berberis.fz_ignore.com.a.b", "berberis.fast_nan.com.a.b",
                                                      "berberis.fast_estimate.com.a.b"])
                self.assertEqual(both["nan"]["apps"], {"com.a.b": "0"})
                self.assertEqual(both["estimate"]["apps"], {"com.a.b": "0"})
                self.assertIn("berberis.fast_estimate.com.a.b=0\n", base.read_text())
                self.assertIn("berberis.fast_nan.com.a.b=0\n", base.read_text())
                self.assertEqual(run.call_args[0][0][-3:],
                                 ["/system/bin/setprop", "berberis.fast_estimate.com.a.b", "0"])
                berberis.apply_fz(["nan", "exact"], "STOPPED")
                self.assertEqual(berberis.fz_settings(cfg.read_text(), berberis.NAN_PROPERTY)["global"], "0")
                berberis.apply_fz(["estimate", "exact"], "STOPPED")
                self.assertEqual(
                    berberis.fz_settings(cfg.read_text(), berberis.ESTIMATE_PROPERTY)["global"], "0")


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
            ("system", {"value": "off"}, ["system", "off"]),
            ("system-rebuild", {}, ["rebuild", "system"]),
            ("system-clear", {}, ["clear", "system"]),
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
            ("rebuild", {"package": "system"}),
            ("system", {}),
            ("system", {"value": "default"}),
            ("system-clear", {"package": "com.a.b"}),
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
        self.assertEqual(berberis.helper_words(["manage", "system", "on"]), ["system", "on"])
        self.assertEqual(berberis.helper_words(["manage", "rebuild", "system"]), ["rebuild", "system"])
        self.assertEqual(berberis.helper_words(["manage", "clear", "system"]), ["clear", "system"])
        for argv in (["manage", "system"], ["manage", "system", "maybe"], ["manage", "system-rebuild"],
                     ["manage", "clear", "system", "jit"], ["manage", "rebuild", "system", "x"]):
            with self.assertRaises(ValueError, msg=argv):
                berberis.helper_words(argv)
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
        self.assertIn("--no-upgrade", commands[-1])
        self.assertEqual(adapter.post_install_commands(), (["apt-mark", "hold", "waydroid"],))

    def test_installed_packages_are_not_upgraded(self):
        for adapter in distributions.ADAPTERS.values():
            runtime = Path("/usr/share/waydroid-desktop") / adapter.runtime
            update, install = adapter.dependency_commands(runtime)
            self.assertEqual(update, ["apt-get", "update"])
            self.assertEqual(install[:2], ["apt-get", "install"])
            self.assertIn("--no-upgrade", install)
            self.assertNotIn("--only-upgrade", install)
            self.assertEqual(install[-1], str(runtime))
            self.assertEqual(install[-1 - len(adapter.packages):-1], list(adapter.packages))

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
