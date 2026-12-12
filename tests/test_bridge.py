import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from waydroid_desktop import bridge, settings


class SettingsTests(unittest.TestCase):
    def values(self, **overrides):
        return dict(seamless=False, cursor=False, width=1280, height=800, timezone=False, **overrides)

    def test_invalid_settings_cannot_execute_commands(self):
        examples = [dict(seamless="true", cursor=False, width=1280, height=800, timezone=False),
                    dict(seamless=True, cursor=False, width=True, height=800, timezone=False),
                    dict(seamless=True, cursor=False, width=1, height=800, timezone=False),
                    dict(seamless=False, cursor=False, width=0, height=800, timezone=False),
                    dict(seamless=False, cursor=False, width=1280, height=800, timezone="Asia/Shanghai"),
                    dict(seamless=False, cursor=False, width=1280, height=800),
                    dict(seamless=False, cursor=False, width=1280, height=800, timezone=False,
                         command="whoami")]
        with patch.object(settings, "user_command") as command:
            for value in examples:
                with self.subTest(value=value), self.assertRaises(ValueError):
                    settings.apply(value)
            command.assert_not_called()

    def test_default_resolution_is_unset(self):
        self.assertEqual(settings.validate(dict(seamless=False, cursor=True, width=0, height=0,
                                                timezone=False))["width"], "")

    def test_upstream_error_text_is_not_a_default_setting(self):
        with patch.object(settings, "user_command", return_value="[10:42:00] Failed to access IPlatform service"):
            with self.assertRaisesRegex(RuntimeError, "无法读取显示设置"):
                settings.read()

    def test_silent_write_failure_restores_every_changed_property(self):
        props = {prop: value for prop, value in zip(settings.PROPERTIES.values(),
                                                    ("false", "false", "1024", "768", ""))}
        original = props.copy()
        def command(args):
            if args[1] == "get":
                return props[args[2]]
            if args[2].endswith(".height") and args[3] == "800":
                return ""  # Upstream exit 0 without changing the value.
            props[args[2]] = args[3]
            return ""
        with patch.object(settings, "user_command", side_effect=command):
            with self.assertRaisesRegex(RuntimeError, "已恢复原设置"):
                settings.apply(dict(seamless=True, cursor=True, width=1280, height=800, timezone=False))
        self.assertEqual(props, original)

    def test_failed_rollback_is_reported(self):
        count = 0
        def command(args):
            nonlocal count
            if args[1] == "get":
                return "false" if "windows" in args[2] or "cursor" in args[2] else \
                    "" if "timezone" in args[2] else "0"
            count += 1
            raise RuntimeError("connection lost")
        with patch.object(settings, "user_command", side_effect=command):
            with self.assertRaisesRegex(RuntimeError, "未能恢复：seamless"):
                settings.apply(dict(seamless=True, cursor=False, width=0, height=0, timezone=False))
        self.assertEqual(count, 2)

    def fake_props(self, **values):
        props = {prop: "" for prop in settings.PROPERTIES.values()}
        props.update({settings.PROPERTIES[key]: value for key, value in values.items()})
        def command(args):
            if args[1] == "get":
                return props[args[2]]
            props[args[2]] = args[3]
            return ""
        return props, command

    def restart_state(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "waydroid-desktop"
        return patch.multiple(settings, STATE_DIR=path, RESTART_FILE=path / "restart.json")

    RUNNING = {"session": "RUNNING", "container": "RUNNING", "boot": True}

    def test_a_window_setting_waits_for_the_next_android_start(self):
        props, command = self.fake_props(seamless="false", cursor="false")
        props["ro.boottime.init"] = "1000"
        with self.restart_state(), patch.object(settings, "user_command", side_effect=command), \
                patch.object(settings, "host_time_zone", return_value="Asia/Shanghai"):
            self.assertFalse(settings.restart_pending(self.RUNNING))
            result = settings.apply(dict(seamless=True, cursor=False, width=0, height=0, timezone=False))
            self.assertTrue(result["restart_required"])
            self.assertTrue(settings.restart_pending(self.RUNNING))
            # A time zone change on top applies at once; the window mode still waits.
            result = settings.apply(dict(seamless=True, cursor=False, width=0, height=0, timezone=True))
            self.assertTrue(result["restart_required"])
            # Back to what this Android start uses: nothing waits.
            result = settings.apply(dict(seamless=False, cursor=False, width=0, height=0, timezone=True))
            self.assertFalse(result["restart_required"])
            self.assertFalse(settings.restart_pending(self.RUNNING))
            settings.apply(dict(seamless=True, cursor=False, width=0, height=0, timezone=True))
            # A paused Android is not asked and keeps waiting.
            self.assertTrue(settings.restart_pending({"session": "RUNNING", "container": "FROZEN", "boot": None}))
            # Another Android start has applied it.
            props["ro.boottime.init"] = "2000"
            self.assertFalse(settings.restart_pending(self.RUNNING))
            self.assertFalse(settings.RESTART_FILE.exists())

    def test_a_stopped_session_applies_saved_settings_at_its_next_start(self):
        props, command = self.fake_props(seamless="true", cursor="false")
        props["ro.boottime.init"] = "1000"
        with self.restart_state(), patch.object(settings, "user_command", side_effect=command), \
                patch.object(settings, "host_time_zone", return_value=None):
            settings.apply(dict(seamless=False, cursor=False, width=0, height=0, timezone=False))
            self.assertTrue(settings.RESTART_FILE.exists())
            self.assertFalse(settings.restart_pending({"session": "STOPPED", "container": "STOPPED"}))
            self.assertFalse(settings.RESTART_FILE.exists())

    def test_following_the_host_time_zone_stores_the_zone_and_needs_no_restart(self):
        props, command = self.fake_props(seamless="false", cursor="false")
        with patch.object(settings, "user_command", side_effect=command), \
                patch.object(settings, "host_time_zone", return_value="Asia/Shanghai"):
            result = settings.apply(dict(seamless=False, cursor=False, width=0, height=0, timezone=True))
            self.assertEqual(props[settings.HOST_TIME_ZONE], "Asia/Shanghai")
            self.assertEqual((result["values"]["timezone"], result["changed"], result["restart_required"]),
                             (True, True, False))
            result = settings.apply(dict(seamless=False, cursor=False, width=0, height=0, timezone=False))
            self.assertEqual(props[settings.HOST_TIME_ZONE], "")
            self.assertFalse(result["values"]["timezone"])
            result = settings.apply(dict(seamless=True, cursor=False, width=0, height=0, timezone=False))
            self.assertTrue(result["restart_required"])

    def test_properties_that_already_mean_the_value_are_left_alone(self):
        # A new install sets none of the display properties: saving only the
        # time zone must neither write the switches nor ask for a restart.
        props, command = self.fake_props(cursor="1", height="0")
        with patch.object(settings, "user_command", side_effect=command),                 patch.object(settings, "host_time_zone", return_value="Asia/Shanghai"):
            result = settings.apply(dict(seamless=False, cursor=True, width=0, height=0, timezone=True))
        self.assertEqual([props[settings.PROPERTIES[key]] for key in ("seamless", "cursor", "height")],
                         ["", "1", "0"])
        self.assertEqual(props[settings.HOST_TIME_ZONE], "Asia/Shanghai")
        self.assertEqual((result["changed"], result["restart_required"]), (True, False))

    def test_following_needs_a_host_time_zone(self):
        with patch.object(settings, "user_command") as command, \
                patch.object(settings, "host_time_zone", return_value=None):
            with self.assertRaisesRegex(ValueError, "主机时区"):
                settings.apply(dict(seamless=False, cursor=False, width=0, height=0, timezone=True))
            command.assert_not_called()

    def test_a_property_that_names_no_zone_is_not_a_setting(self):
        props, command = self.fake_props(timezone="../../etc/passwd")
        with patch.object(settings, "user_command", side_effect=command):
            with self.assertRaisesRegex(RuntimeError, "无法读取显示设置：timezone"):
                settings.read()

    def test_android_follows_a_changed_host_time_zone_once_per_boot(self):
        props, command = self.fake_props(timezone="Asia/Shanghai")
        with patch.object(settings, "user_command", side_effect=command) as user, \
                patch.object(settings, "host_time_zone", return_value="Europe/Berlin"), \
                patch.object(settings, "_followed", None):
            self.assertIsNone(settings.follow_host_time_zone(False))
            user.assert_not_called()
            self.assertEqual(settings.follow_host_time_zone(True), "Europe/Berlin")
            self.assertEqual(props[settings.HOST_TIME_ZONE], "Europe/Berlin")
            calls = user.call_count
            self.assertIsNone(settings.follow_host_time_zone(True))
            self.assertEqual(user.call_count, calls)

    def test_android_that_does_not_follow_keeps_its_time_zone(self):
        props, command = self.fake_props()
        with patch.object(settings, "user_command", side_effect=command) as user, \
                patch.object(settings, "host_time_zone", return_value="Europe/Berlin"), \
                patch.object(settings, "_followed", None):
            self.assertIsNone(settings.follow_host_time_zone(True))
            self.assertEqual(props[settings.HOST_TIME_ZONE], "")
            self.assertEqual([call.args[0][1] for call in user.call_args_list], ["get"])


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.service = bridge.Service()

    def test_no_generic_shell_operation(self):
        for method in ("shell", "exec", "reboot", None):
            with self.assertRaises(ValueError):
                self.service.dispatch(method, {})

    def test_frozen_container_does_not_get_mutated(self):
        with patch.object(bridge.runtime, "status", return_value={"boot": None, "container": "FROZEN"}), patch.object(bridge.settings, "apply") as apply:
            with self.assertRaisesRegex(RuntimeError, "等待启动完成"):
                self.service.dispatch("save-settings", {})
            apply.assert_not_called()

    def test_identity_is_saved_through_the_helper_and_logged(self):
        result = {"identity": {"configured": {"brand": "Example", "model": None}, "pending": True}, "running": True}
        with patch.object(bridge.berberis, "set_identity", return_value=result) as save:
            self.assertEqual(self.service.dispatch("identity", {"values": {"brand": "Example"}}), result)
        save.assert_called_once_with({"brand": "Example"}, None)
        with patch.object(bridge.berberis, "set_identity", return_value=result) as save:
            self.service.dispatch("identity", {"values": {}, "props": {"ro.product.system.brand": "generic"}})
        save.assert_called_once_with({}, {"ro.product.system.brand": "generic"})
        self.assertEqual(self.service.history[-1], "设备身份：覆盖 brand")
        for params in ({}, {"values": {}, "extra": 1}):
            with self.assertRaises(ValueError):
                self.service.dispatch("identity", params)

    def test_the_saved_identity_is_read_without_android(self):
        saved = {"configured": {"brand": "Example"}, "partitions": {}, "current": {}, "pending": True, "release": ""}
        with patch.object(bridge.runtime, "status", return_value={"boot": None, "container": "STOPPED"}), \
                patch.object(bridge.berberis, "identity_status", return_value=saved) as status:
            self.assertEqual(self.service.dispatch("identity-status", {}), saved)
            status.assert_called_once_with("")
            with self.assertRaises(ValueError):
                self.service.dispatch("identity-status", {"full": True})

    def test_the_device_wide_gpu_identity_needs_a_running_android(self):
        with patch.object(bridge.runtime, "status", return_value={"boot": True, "container": "RUNNING"}), \
                patch.object(bridge.app_props, "apply_global_gpu", return_value={"value": "mali-g710"}) as apply:
            self.service.dispatch("gpu-identity", {"value": "mali-g710"})
            apply.assert_called_once_with("mali-g710")
            with self.assertRaises(ValueError):
                self.service.dispatch("gpu-identity", {"value": "mali-g710", "package": "com.a.b"})
        self.assertEqual(self.service.history[-1], "全局 GPU 标识：mali-g710")
        with patch.object(bridge.runtime, "status", return_value={"boot": None, "container": "STOPPED"}), \
                patch.object(bridge.app_props, "apply_global_gpu") as apply:
            with self.assertRaises(RuntimeError):
                self.service.dispatch("gpu-identity", {"value": "mali-g710"})
            apply.assert_not_called()

    RUNNING_STATE = {"session": "RUNNING", "container": "RUNNING", "boot": True, "ip": "-"}
    PAUSED = {"session": "RUNNING", "boot": None, "container": "FROZEN"}

    def test_paused_android_opens_an_application(self):
        # Waydroid freezes Android when no Android window is open; its app
        # launch unfreezes the container first.
        with patch.object(bridge.runtime, "status", return_value=self.PAUSED), patch.object(self.service.session, "open_app") as open_app:
            self.service.dispatch("launch", {"package": "com.android.settings"})
            open_app.assert_called_once_with("com.android.settings")

    def test_restart_and_open_resumes_a_paused_android_first(self):
        calls = []
        with patch.object(bridge.runtime, "status", return_value=self.PAUSED), \
                patch.object(bridge.runtime, "unfreeze", side_effect=lambda: calls.append("unfreeze")), \
                patch.object(self.service.session, "stop", side_effect=lambda: calls.append("stop")), \
                patch.object(bridge.settings, "clear_restart", side_effect=lambda: calls.append("clear")), \
                patch.object(self.service, "open_app", side_effect=calls.append):
            self.service.dispatch("launch", {"package": "org.lineageos.jelly", "restart": True})
        self.assertEqual(calls, ["unfreeze", "stop", "clear", "org.lineageos.jelly"])

    def test_launch_parameters_are_strict(self):
        with patch.object(bridge.runtime, "status", return_value=self.PAUSED), \
                patch.object(self.service, "open_app") as open_app:
            for params in ({"package": "org.lineageos.jelly", "restart": "yes"},
                           {"package": "org.lineageos.jelly", "window": 1}):
                with self.assertRaises(ValueError):
                    self.service.dispatch("launch", params)
            open_app.assert_not_called()

    def test_restart_waits_for_android_to_stop_before_starting(self):
        calls = []
        states = iter([self.RUNNING_STATE, {"session": "STOPPED", "container": "RUNNING"},
                       {"session": "STOPPED", "container": "STOPPED"}, {"session": "STOPPED", "container": "STOPPED"}])
        mounted = iter([True, False])
        with patch.object(bridge.runtime, "status", side_effect=lambda: next(states)), \
                patch.object(bridge, "rootfs_mounted", side_effect=lambda: next(mounted)), \
                patch.object(bridge.time, "sleep", side_effect=lambda _: calls.append("sleep")), \
                patch.object(self.service, "stop", side_effect=lambda: calls.append("stop")), \
                patch.object(self.service, "start", side_effect=lambda: calls.append("start")), \
                patch.object(self.service, "snapshot", return_value={"state": {}}) as snapshot:
            self.service.dispatch("restart", {})
        snapshot.assert_called_once_with(True)
        self.assertEqual(calls, ["stop", "sleep", "sleep", "sleep", "start"])
        with self.assertRaises(ValueError):
            self.service.dispatch("restart", {"desktop": True})

    def test_restart_that_cannot_stop_android_does_not_start_it(self):
        with patch.object(bridge.runtime, "status", return_value=self.RUNNING_STATE), \
                patch.object(bridge, "RESTART_WAIT", 3), patch.object(bridge.time, "sleep"), \
                patch.object(self.service, "stop"), patch.object(self.service, "start") as start:
            with self.assertRaisesRegex(RuntimeError, "停止超时"):
                self.service.dispatch("restart", {})
            start.assert_not_called()

    def test_snapshot_reports_a_saved_identity_waiting_for_a_restart(self):
        def snapshot(state, pending):
            with patch.object(bridge.runtime, "status", return_value=dict(state)), \
                    patch.object(bridge.settings, "follow_host_time_zone", return_value=None), \
                    patch.object(bridge.settings, "restart_pending", return_value=False), \
                    patch.object(bridge.berberis, "identity_status", return_value={"pending": pending}), \
                    patch.object(bridge.doctor, "collect", return_value={"checks": []}), \
                    patch.object(bridge.doctor, "is_initialized", return_value=True), \
                    patch.object(bridge.doctor, "runtime_blockers", return_value=[]):
                return self.service.snapshot()["state"]["identity_pending"]
        self.assertTrue(snapshot(self.RUNNING_STATE, True))
        self.assertFalse(snapshot(self.RUNNING_STATE, False))
        # A stopped Android loads it at its next start: nothing to restart.
        self.assertFalse(snapshot({"session": "STOPPED", "container": "STOPPED", "ip": "-"}, True))

    def test_snapshot_reports_a_pending_restart(self):
        running = {"session": "RUNNING", "container": "RUNNING", "boot": True, "ip": "-"}
        with patch.object(bridge.runtime, "status", return_value=running), \
                patch.object(bridge.settings, "follow_host_time_zone", return_value=None), \
                patch.object(bridge.settings, "restart_pending", return_value=True), \
                patch.object(bridge.doctor, "collect", return_value={"checks": []}), \
                patch.object(bridge.doctor, "is_initialized", return_value=True), \
                patch.object(bridge.doctor, "runtime_blockers", return_value=[]):
            self.assertTrue(self.service.snapshot()["state"]["restart_pending"])

    def test_paused_android_does_not_remove_applications(self):
        with patch.object(bridge.runtime, "status", return_value=self.PAUSED), patch.object(bridge.runtime, "user_command") as command:
            with self.assertRaisesRegex(RuntimeError, "等待启动完成"):
                self.service.dispatch("remove", {"package": "com.example.app"})
            command.assert_not_called()

    def test_unfinished_setup_wizard_is_named_instead_of_a_silent_launch(self):
        state = {"session": "RUNNING", "boot": True, "container": "RUNNING", "provisioned": False}
        with patch.object(bridge.runtime, "status", return_value=state), patch.object(self.service.session, "open_app") as open_app:
            with self.assertRaisesRegex(RuntimeError, "开机向导"):
                self.service.dispatch("launch", {"package": "com.android.settings"})
            open_app.assert_not_called()

    def test_package_names_cannot_inject_arguments(self):
        with patch.object(self.service, "require_boot"), patch.object(self.service.session, "launch") as launch:
            for value in ("--help", "com.example; id", "../secret", "a\nb.c", 123):
                with self.assertRaises(ValueError):
                    self.service.dispatch("launch", {"package": value})
            launch.assert_not_called()

    def test_uninstall_exit_zero_is_not_success_if_app_remains(self):
        with patch.object(self.service, "require_boot"), patch.object(bridge.runtime, "applications", return_value=[{"package": "com.example.app"}]), patch.object(bridge.runtime, "user_command", return_value=""), patch.object(bridge.time, "sleep"):
            with self.assertRaisesRegex(RuntimeError, "卸载未完成"):
                self.service.dispatch("remove", {"package": "com.example.app"})

    def test_install_apk_does_not_claim_asynchronous_completion(self):
        with tempfile.TemporaryDirectory() as directory:
            apk = Path(directory) / "test.apk"
            apk.write_bytes(b"placeholder")
            with patch.object(self.service, "require_boot"), patch.object(bridge.runtime, "user_command", return_value="") as command:
                result = self.service.dispatch("install-apk", {"path": str(apk)})
                self.assertIn("已提交", result["message"])
                command.assert_called_once_with(["app", "install", str(apk)], timeout=180)

    def test_relative_apk_rejected(self):
        with patch.object(self.service, "require_boot"), patch.object(bridge.runtime, "user_command") as command:
            with self.assertRaises(ValueError):
                self.service.dispatch("install-apk", {"path": "../test.apk"})
            command.assert_not_called()

    def test_install_software_parameter_is_strict(self):
        with patch.object(self.service, "helper") as helper:
            with self.assertRaises(ValueError):
                self.service.dispatch("install", {"software": "false"})
            helper.assert_not_called()

    def test_helper_has_fixed_operation_vocabulary(self):
        with self.assertRaises(ValueError):
            self.service.helper("arbitrary-operation")

    def test_install_passes_the_session_language(self):
        with patch.object(bridge.subprocess, "Popen") as popen, \
                patch.dict(bridge.os.environ, {"LANG": "zh_CN.UTF-8"}, clear=True):
            popen.return_value.__enter__.return_value.stdout = []
            popen.return_value.__enter__.return_value.wait.return_value = 0
            self.service.helper("install", False)
            self.assertEqual(popen.call_args[0][0], ["pkexec", bridge.HELPER, "install", "--locale", "zh-CN"])
            self.service.helper("start-service")
            self.assertEqual(popen.call_args[0][0], ["pkexec", bridge.HELPER, "start-service"])

    def test_downloaded_images_go_to_the_helper_as_a_folder(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(bridge.subprocess, "Popen") as popen, \
                patch.dict(bridge.os.environ, {"LANG": "C.UTF-8"}, clear=True):
            popen.return_value.__enter__.return_value.stdout = []
            popen.return_value.__enter__.return_value.wait.return_value = 0
            self.service.helper("install", True, folder)
            self.assertEqual(popen.call_args[0][0],
                             ["pkexec", bridge.HELPER, "install", "--software", "--images", folder])
            for images in ("relative/dir", folder + "/missing", 7, ""):
                with self.subTest(images=images), self.assertRaises(ValueError):
                    self.service.helper("install", False, images)
            with self.assertRaises(ValueError):
                self.service.helper("start-service", False, folder)

    def test_snapshot_names_the_paired_release(self):
        summary = bridge.release_summary()
        self.assertTrue(summary["release"].startswith("v"))
        self.assertEqual([item["file"] for item in summary["downloads"]], ["system.img.zst", "vendor.img.zst"])
        self.assertTrue(all(item["url"].startswith("https://") for item in summary["downloads"]))

    def test_binder_error_with_zero_exit_is_reported(self):
        with patch.object(bridge.runtime, "user_command", return_value="[10:36:17] Failed with code: -3"):
            with self.assertRaisesRegex(RuntimeError, "操作未完成"):
                self.service.app_command(["app", "remove", "com.example.app"], 120)

    def test_preinstalled_app_refusal_is_named_without_waiting(self):
        app = {"package": "org.lineageos.jelly"}
        output = "[22:16:02] Failed to uninstall package: org.lineageos.jelly"
        with patch.object(self.service, "require_boot"), patch.object(bridge.runtime, "user_command", return_value=output), patch.object(bridge.runtime, "applications", return_value=[app]) as applications, patch.object(bridge.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "预装的系统应用不能卸载"):
                self.service.dispatch("remove", app)
            applications.assert_called_once_with()
            sleep.assert_not_called()

    def test_binder_exception_on_remove_is_not_called_a_refusal(self):
        # Images before the removeApp fix threw for every package.
        output = "[22:16:02] Failed with code: -3\n[22:16:02] Failed to uninstall package: com.example.app"
        with patch.object(self.service, "require_boot"), patch.object(bridge.runtime, "user_command", return_value=output), patch.object(bridge.runtime, "applications", return_value=[{"package": "com.example.app"}]):
            with self.assertRaisesRegex(RuntimeError, "操作未完成") as caught:
                self.service.dispatch("remove", {"package": "com.example.app"})
            self.assertNotIn("预装", str(caught.exception))

    def test_uninstall_waits_a_minute_for_large_applications(self):
        app = {"package": "com.example.game"}
        lists = [[app]] * 31 + [[]]
        with patch.object(self.service, "require_boot"), patch.object(self.service, "snapshot", return_value={}), patch.object(bridge.runtime, "user_command", return_value=""), patch.object(bridge.runtime, "applications", side_effect=lists), patch.object(bridge.time, "sleep") as sleep:
            self.service.dispatch("remove", app)
            self.assertEqual(sleep.call_count, 30)

    def test_async_uninstall_waits_for_package_monitor(self):
        app = {"package": "com.example.app"}
        with patch.object(self.service, "require_boot"), patch.object(self.service, "snapshot", return_value={}), patch.object(bridge.runtime, "user_command", return_value=""), patch.object(bridge.runtime, "applications", side_effect=[[app], [app], []]), patch.object(bridge.time, "sleep") as sleep:
            self.service.dispatch("remove", {"package": app["package"]})
            sleep.assert_called_once_with(1)


if __name__ == "__main__":
    unittest.main()
