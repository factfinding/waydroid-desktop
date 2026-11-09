import unittest
from unittest.mock import Mock, patch

from waydroid_desktop import bridge, display


class WindowTests(unittest.TestCase):
    def test_nested_and_floating_android_windows_only(self):
        tree = {"nodes": [{"id": 3, "app_id": "Waydroid", "name": "Desktop"},
                          {"nodes": [{"id": 4, "app_id": "waydroid.com.example.app", "focused": True}]}],
                "floating_nodes": [{"id": 5, "app_id": "waydroid.com.example.dialog"},
                                   {"id": 6, "app_id": "org.example.unrelated"}]}
        result = display.windows(tree)
        self.assertEqual([w["id"] for w in result], [3, 4, 5])
        self.assertTrue(result[1]["focused"])

    def test_keyboard_is_auxiliary_and_keeps_application_tab_selected(self):
        tree = {"focus": [9, 8, 7], "floating_nodes": [
            {"id": 7, "app_id": "waydroid.example.first"},
            {"id": 8, "app_id": "waydroid.example.second"},
            {"id": 9, "app_id": "waydroid.InputMethod", "focused": True},
            {"id": 10, "app_id": "waydroid.com.android.systemui"}]}
        result = display.windows(tree)
        self.assertEqual([w["id"] for w in result], [8, 7])
        self.assertTrue(result[0]["focused"])
        self.assertFalse(result[1]["focused"])

    def test_launch_waits_for_real_window_after_mode_reconstruction(self):
        service = bridge.Service()
        service.display = Mock(active=True)
        service.display.state.side_effect = [{"windows": []}] * 12 + [
            {"windows": [{"id": 8, "app_id": "waydroid.example.app"}]}]
        with patch.object(bridge.settings, "read", return_value={"seamless": True}), patch.object(service.session, "launch") as launch, patch.object(bridge.time, "sleep"):
            service.open_app("example.app")
            self.assertEqual(launch.call_count, 2)
            service.display.focus.assert_called_once_with(8)

    def test_invalid_or_stale_ids_cannot_control_compositor(self):
        instance = display.Display(None)
        with patch.object(instance, "state", return_value={"windows": [{"id": 1, "app_id": "Waydroid"}]}), patch.object(instance, "command") as command:
            for identity in (True, "1] exec touch /tmp/bad", 2, None):
                with self.subTest(identity=identity), self.assertRaises(ValueError):
                    instance.focus(identity)
            with self.assertRaises(ValueError):
                instance.close_window(1)
            command.assert_not_called()

    def test_start_does_not_adopt_or_stop_external_android(self):
        service = bridge.Service()
        with patch.object(bridge.runtime, "status", return_value={"session": "RUNNING"}), patch.object(service.session, "stop") as stop, patch.object(service.display, "start") as start:
            with self.assertRaisesRegex(RuntimeError, "独立窗口"):
                service.start_tabs()
            service.shutdown()
            start.assert_not_called()
            stop.assert_not_called()

    def test_shutdown_only_stops_owned_display_session(self):
        service = bridge.Service()
        service.owns_session = True
        service.session.env["WAYLAND_DISPLAY"] = "wayland-9"
        with patch.object(bridge.runtime, "status", return_value={"session": "RUNNING", "display": "wayland-0"}), patch.object(service.session, "stop") as stop, patch.object(service.display, "stop") as cleanup:
            service.shutdown()
            stop.assert_not_called()
            cleanup.assert_called_once()
        service.owns_session = True
        with patch.object(bridge.runtime, "status", return_value={"session": "RUNNING", "display": "wayland-9"}), patch.object(service.session, "stop") as stop, patch.object(service.display, "stop") as cleanup:
            service.shutdown()
            stop.assert_called_once()
            cleanup.assert_called_once()

    def test_failed_session_stop_preserves_display_for_retry(self):
        service = bridge.Service()
        service.owns_session = True
        with patch.object(service.session, "stop", side_effect=RuntimeError("timeout")), patch.object(service.display, "stop") as cleanup:
            with self.assertRaises(RuntimeError):
                service.stop()
            cleanup.assert_not_called()
            self.assertTrue(service.owns_session)

    def test_broken_response_pipe_still_cleans_owned_session(self):
        with patch.object(bridge.os, "geteuid", return_value=1000), patch.object(bridge, "Service") as service_type, patch.object(bridge.sys, "stdin") as stdin, patch("builtins.print", side_effect=BrokenPipeError):
            stdin.buffer.readline.return_value = b'{"id":1,"method":"tabs-state"}\n'
            service_type.return_value.dispatch.return_value = {}
            # A log callback can also fail while handling the pipe error.
            service_type.return_value.log.side_effect = BrokenPipeError
            bridge.main()
            service_type.return_value.shutdown.assert_called_once()


if __name__ == "__main__":
    unittest.main()
