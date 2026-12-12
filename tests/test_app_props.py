import json
import subprocess
import unittest
from unittest.mock import patch

from waydroid_desktop import app_props, berberis


class AppPropsTests(unittest.TestCase):
    def test_values_follow_the_property_contracts(self):
        for kind, value in (("touch", ""), ("touch", "0"), ("touch", "1"), ("gpu", ""),
                            ("gpu", "native"), ("gpu", "mali-g710"), ("gpu", "mali-g77"),
                            ("gpu", "adreno-750"),
                            ("gpu", "custom:Qualcomm|Adreno (TM) 740"),
                            ("gpu", "custom:" + "a" * 41 + "|" + "b" * 42),
                            ("window", ""), ("window", "16:9"), ("window", "9:20"), ("window", "99:1"),
                            ("window", "1280x720"), ("window", "320x240"), ("window", "7680x4320")):
            self.assertEqual(app_props.validate(kind, value), value)
        for kind, value in (("touch", "true"), ("touch", 1), ("gpu", "mali"), ("gpu", "custom:A|B|C"),
                            ("gpu", "custom:A|"), ("gpu", "custom: A|B"), ("gpu", "custom:A\n|B"),
                            ("gpu", "custom:马里|B"), ("gpu", "custom:" + "a" * 42 + "|" + "b" * 42),
                            ("prop", "1"), ("window", "16:0"), ("window", "0:9"), ("window", "100:9"),
                            ("window", "1280X720"), ("window", "319x720"), ("window", "1280x239"),
                            ("window", "7681x720"), ("window", "01280x720"), ("window", "16:9\n"),
                            ("window", 1280)):
            with self.assertRaises(ValueError, msg=f"{kind} {value!r}"):
                app_props.validate(kind, value)

    def test_package_names_cannot_inject_arguments(self):
        for package in ("-h", "com.a.b;id", "com", "../x", None):
            with self.assertRaises(ValueError):
                app_props.property_for("touch", package)
        self.assertEqual(app_props.property_for("gpu", "com.miHoYo.ys"),
                         "persist.waydroid.gpu_identity.com.miHoYo.ys")

    def test_apply_sets_and_reads_back(self):
        calls = []

        def user_command(args):
            calls.append(args)
            return "[gbinder] Service manager /dev/binder has appeared\n1" if args[1] == "get" else ""

        with patch.object(app_props, "user_command", side_effect=user_command):
            result = app_props.apply("com.a.b", "touch", "1")
        self.assertEqual(calls, [["prop", "set", "persist.waydroid.fake_touch.com.a.b", "1"],
                                 ["prop", "get", "persist.waydroid.fake_touch.com.a.b"]])
        self.assertEqual(result["value"], "1")

    def test_the_device_wide_gpu_identity_is_one_property(self):
        calls = []

        def user_command(args):
            calls.append(args)
            return "custom:Qualcomm|Adreno (TM) 840" if args[1] == "get" else ""

        with patch.object(app_props, "user_command", side_effect=user_command):
            result = app_props.apply_global_gpu("custom:Qualcomm|Adreno (TM) 840")
        self.assertEqual(calls, [["prop", "set", "persist.waydroid.gpu_identity", "custom:Qualcomm|Adreno (TM) 840"],
                                 ["prop", "get", "persist.waydroid.gpu_identity"]])
        self.assertEqual(result["value"], "custom:Qualcomm|Adreno (TM) 840")
        # "native" globally is the real GPU: the property is cleared.
        with patch.object(app_props, "user_command", return_value="") as user_command:
            self.assertEqual(app_props.apply_global_gpu("native")["value"], "")
        user_command.assert_any_call(["prop", "set", "persist.waydroid.gpu_identity", ""])
        with patch.object(app_props, "user_command") as user_command:
            with self.assertRaises(ValueError):
                app_props.apply_global_gpu("mali")
            user_command.assert_not_called()

    def test_a_setting_android_did_not_keep_is_an_error(self):
        with patch.object(app_props, "user_command", return_value=""):
            with self.assertRaises(RuntimeError):
                app_props.apply("com.a.b", "gpu", "adreno-750")

    def test_invalid_requests_run_no_command(self):
        with patch.object(app_props, "user_command") as user_command:
            with self.assertRaises(ValueError):
                app_props.apply("com.a.b", "touch", "yes")
            user_command.assert_not_called()


class StatusPropsTests(unittest.TestCase):
    GETPROP = "\n".join([
        "[ro.waydroid.gpu_identity_per_app]: [1]",
        "[ro.waydroid.fake_touch_per_app]: [1]",
        "[waydroid.window_size_per_app]: [1]",
        "[persist.waydroid.window_size.com.miHoYo.ys.bilibili]: [16:9]",
        "[persist.waydroid.window_size.tv.danmaku.bili]: [1280x720]",
        "[persist.waydroid.window_size.com.a.b]: []",
        "[persist.waydroid.window_size.bad;name]: [16:9]",
        "[persist.waydroid.fake_touch]: [com.blizzard.*,com.halfbrick.fruitninjafree]",
        "[persist.waydroid.fake_touch.com.halfbrick.fruitninjafree]: [1]",
        "[persist.waydroid.fake_touch.tv.danmaku.bili]: [0]",
        "[persist.waydroid.fake_touch.com.tencent.jkchess]: []",
        "[persist.waydroid.fake_touch.bad;name]: [1]",
        "[persist.waydroid.gpu_identity.com.miHoYo.ys.bilibili]: [custom:Qualcomm|Adreno (TM) 740]",
        "[persist.waydroid.gpu_identity.com.a.b]: []",
        "[persist.waydroid.gpu_identity]: [custom:ARM|Mali-G715]",
        "[berberis.fz_ignore]: [1]",
    ])

    def test_getprop_output_becomes_per_app_settings(self):
        props = berberis.app_properties(self.GETPROP)
        self.assertEqual(props["capabilities"], {"gpu_identity": True, "touch": True, "window_size": True})
        self.assertEqual(props["window_size"],
                         {"com.miHoYo.ys.bilibili": "16:9", "tv.danmaku.bili": "1280x720"})
        self.assertEqual(props["touch"], {"com.halfbrick.fruitninjafree": "1", "tv.danmaku.bili": "0"})
        self.assertEqual(props["touch_legacy"], "com.blizzard.*,com.halfbrick.fruitninjafree")
        self.assertEqual(props["gpu_identity"],
                         {"com.miHoYo.ys.bilibili": "custom:Qualcomm|Adreno (TM) 740"})
        self.assertEqual(props["gpu_identity_global"], "custom:ARM|Mali-G715")
        self.assertEqual(berberis.app_properties("")["gpu_identity_global"], "")
        self.assertEqual(berberis.app_properties("")["capabilities"],
                         {"gpu_identity": False, "touch": False, "window_size": False})

    def test_status_carries_the_per_app_settings(self):
        ctl = subprocess.CompletedProcess([], 0, stdout='{"aot":{"mode":"all"},"jit":{}}\n', stderr="")
        getprop = subprocess.CompletedProcess([], 0, stdout=self.GETPROP, stderr="")
        with patch.object(berberis.os, "geteuid", return_value=0), \
                patch.object(berberis, "container_state", return_value="RUNNING"), \
                patch.object(berberis.os.environ, "clear"), patch.object(berberis.os.environ, "update"), \
                patch.object(berberis.os.path, "exists", return_value=False), \
                patch.object(berberis.subprocess, "run", side_effect=[ctl, getprop]) as run, \
                patch("builtins.print") as output:
            self.assertEqual(berberis.privileged_main(["status"]), 0)
        self.assertEqual(run.call_args_list[1][0][0][-1], "/system/bin/getprop")
        value = json.loads(output.call_args[0][0])
        self.assertEqual(value["aot"]["mode"], "all")
        self.assertEqual(value["app_props"]["touch"]["tv.danmaku.bili"], "0")


if __name__ == "__main__":
    unittest.main()
