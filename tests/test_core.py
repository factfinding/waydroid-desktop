import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import shutil
import subprocess
import unittest
from unittest.mock import ANY, Mock, call, patch

from waydroid_desktop import doctor, installer, runtime

# The kernel drivers that an image with Intel's iris and anv lists.
INTEL_IMAGE = installer.IMAGE_GPU_DRIVERS + ("i915", "xe")


def compatible():
    keys = ("NAMESPACES", "PID_NS", "NET_NS", "IPC_NS", "UTS_NS", "CGROUPS", "SECCOMP", "SECCOMP_FILTER")
    config = {"CONFIG_" + key: "y" for key in keys}
    config.update(CONFIG_ANDROID_BINDER_IPC="y", CONFIG_PGTABLE_LEVELS="3")
    return dict(arch="loongarch64", distro={"ID": "debian", "PRETTY_NAME": "Debian"},
                syscalls={"newfstatat": 0, "fstat": 0},
                pages=4096, config=config, binder=["ok"] * 3, systemd=True,
                free=20 * 1024**3, wayland=False, waydroid=False)


def states(facts):
    return {check["id"]: check["state"] for check in doctor.assess(facts)}


class DoctorTests(unittest.TestCase):
    def test_4k_three_level_static_binder_is_accepted(self):
        facts = compatible()
        doctor.check_for_install({"checks": doctor.assess(facts)})
        self.assertEqual(states(facts)["binder"], "ok")

    def test_16k_is_blocked(self):
        facts = compatible()
        facts["pages"] = 16384
        self.assertEqual(states(facts)["pages"], "blocked")

    def test_missing_binder_is_blocked(self):
        facts = compatible()
        facts["binder"] = ["missing"] * 3
        del facts["config"]["CONFIG_ANDROID_BINDER_IPC"]
        self.assertEqual(states(facts)["binder"], "blocked")

    def test_old_kernel_missing_legacy_stat_blocks_android(self):
        facts = compatible()
        facts["syscalls"] = {"newfstatat": 38, "fstat": 38}
        self.assertEqual(states(facts)["syscalls"], "blocked")

    def test_available_legacy_module_is_automatic_preparation(self):
        facts = compatible()
        facts["syscalls"] = {"newfstatat": 0, "fstat": 0, "getrlimit": 38, "setrlimit": 38}
        facts["config"]["CONFIG_LOONGARCH_OW_SYSCALL"] = "m"
        self.assertEqual(states(facts)["syscalls"], "fix")

    def test_missing_rlimit_without_compatibility_module_blocks(self):
        facts = compatible()
        facts["syscalls"] = {"newfstatat": 0, "fstat": 0, "getrlimit": 38, "setrlimit": 38}
        self.assertEqual(states(facts)["syscalls"], "blocked")

    def test_syscall_probe_is_not_run_on_another_architecture(self):
        with patch.object(doctor.platform, "machine", return_value="x86_64"), patch.object(doctor.ctypes, "CDLL") as libc:
            self.assertEqual(doctor.android_syscalls(), {})
            libc.assert_not_called()

    def test_unloaded_binder_module_is_installer_work(self):
        facts = compatible()
        facts["binder"] = ["missing"] * 3
        facts["config"]["CONFIG_ANDROID_BINDER_IPC"] = "m"
        self.assertEqual(states(facts)["binder"], "fix")

    def test_permissions_do_not_claim_missing_binder(self):
        facts = compatible()
        facts["binder"] = ["permission"] * 3
        self.assertEqual(states(facts)["binder"], "fix")

    def test_bad_binder_ioctl_blocks(self):
        facts = compatible()
        facts["binder"] = ["error", "ok", "ok"]
        self.assertEqual(states(facts)["binder"], "blocked")

    def test_missing_graphics_and_runtime_are_installable(self):
        result = states(compatible())
        self.assertEqual(result["runtime"], "fix")
        self.assertEqual(result["graphics"], "fix")

    def graphics_detail(self, **facts):
        values = compatible()
        values.update(facts)
        return next(c["detail"] for c in doctor.assess(values) if c["id"] == "graphics")

    def test_x11_session_explains_the_compatibility_window(self):
        detail = self.graphics_detail(x11=True)
        self.assertIn("X11", detail)
        self.assertIn("兼容窗口", detail)
        self.assertNotIn("plasma-workspace-wayland-session", detail)
        aosc = self.graphics_detail(x11=True, distro={"ID": "aosc", "PRETTY_NAME": "AOSC OS"})
        self.assertIn("plasma-workspace-wayland-session", aosc)

    def test_wayland_session_wins_over_xwayland(self):
        self.assertNotIn("X11", self.graphics_detail(wayland=True, x11=True))

    def test_missing_seccomp_filter_blocks(self):
        facts = compatible()
        del facts["config"]["CONFIG_SECCOMP_FILTER"]
        self.assertEqual(states(facts)["container"], "blocked")

    def test_unknown_config_is_not_silently_accepted(self):
        facts = compatible()
        facts["config"] = {}
        with self.assertRaises(RuntimeError):
            doctor.check_for_install({"checks": doctor.assess(facts)})

    def test_arch_adapter_is_not_claimed(self):
        facts = compatible()
        facts["distro"]["ID"] = "arch"
        self.assertEqual(states(facts)["distro"], "blocked")

    def test_low_disk_space_blocks(self):
        facts = compatible()
        facts["free"] = 1024**3
        self.assertEqual(states(facts)["storage"], "blocked")

    def test_existing_session_does_not_require_install_disk_space(self):
        facts = compatible()
        facts["free"] = 1024**3
        self.assertEqual(doctor.runtime_blockers({"checks": doctor.assess(facts)}), [])

    def test_runtime_gate_catches_missing_syscalls(self):
        facts = compatible()
        facts["syscalls"] = {"newfstatat": 38, "fstat": 38}
        self.assertEqual([item["id"] for item in doctor.runtime_blockers({"checks": doctor.assess(facts)})], ["syscalls"])


class RuntimeTests(unittest.TestCase):
    def test_static_ip_can_be_read_without_a_dhcp_lease(self):
        neighbors = [{"dst": "192.168.240.2", "lladdr": "00:16:3e:00:00:01", "state": ["REACHABLE"]},
                     {"dst": "fe80::1", "lladdr": "00:16:3e:00:00:01", "state": ["STALE"]}]
        self.assertEqual(runtime.bridge_address(json.dumps(neighbors)), "192.168.240.2")

    def test_multiple_or_invalid_neighbors_do_not_guess_an_address(self):
        neighbors = [{"dst": "192.168.240.2", "lladdr": "a", "state": ["STALE"]},
                     {"dst": "192.168.240.3", "lladdr": "b", "state": ["STALE"]}]
        self.assertEqual(runtime.bridge_address(json.dumps(neighbors)), "UNKNOWN")
        self.assertEqual(runtime.bridge_address("broken"), "UNKNOWN")

    def test_session_running_does_not_imply_container_running(self):
        state = runtime.parse_status("Session:\tRUNNING\nContainer:\tFROZEN\n")
        self.assertEqual(state["container"], "FROZEN")

    def test_paused_session_is_not_probed_or_reported_as_unbooted(self):
        with patch.object(runtime.shutil, "which", return_value="/usr/bin/waydroid"), patch.object(Path, "exists", return_value=True), patch.object(runtime, "command", return_value=(0, "Session: RUNNING\nContainer: FROZEN\nIP address: 192.168.240.2")) as run:
            result = runtime.status()
            self.assertIsNone(result["boot"])
            run.assert_called_once_with(["waydroid", "status"])

    def booted_status(self, provisioned, wizard=""):
        answers = {("waydroid", "status"): "Session: RUNNING\nContainer: RUNNING\nIP address: 192.168.240.2",
                   ("waydroid", "prop", "get", "sys.boot_completed"): "1",
                   ("waydroid", "prop", "get", "persist.sys.device_provisioned"): provisioned,
                   ("waydroid", "prop", "get", "ro.setupwizard.mode"): wizard}
        with patch.object(runtime.shutil, "which", return_value="/usr/bin/waydroid"), patch.object(Path, "exists", return_value=True), \
                patch.object(runtime, "command", side_effect=lambda args: (0, answers[tuple(args)])) as run:
            return runtime.status(), run

    def test_booted_status_tells_whether_the_setup_wizard_finished(self):
        with patch.object(runtime, "_provisioned", False):
            self.assertIs(self.booted_status("")[0]["provisioned"], False)
            self.assertIs(self.booted_status("1")[0]["provisioned"], True)

    def test_finished_setup_wizard_is_not_asked_again(self):
        with patch.object(runtime, "_provisioned", False):
            self.booted_status("1")
            result, run = self.booted_status("")
            self.assertIs(result["provisioned"], True)
            self.assertNotIn(call(["waydroid", "prop", "get", "persist.sys.device_provisioned"]), run.call_args_list)

    def test_skipped_setup_wizard_needs_nothing_finished(self):
        # A new install skips the wizard; ActivityManager can set the
        # provisioned property minutes later on a slow first boot.
        with patch.object(runtime, "_provisioned", False):
            self.assertIs(self.booted_status("", "DISABLED")[0]["provisioned"], True)
        with patch.object(runtime, "_provisioned", False):
            self.assertIs(self.booted_status("", "")[0]["provisioned"], False)

    def test_stopped_session_has_unknown_container_not_running(self):
        self.assertEqual(runtime.parse_status("Session: STOPPED")["container"], "UNKNOWN")

    def test_error_text_is_not_a_running_session(self):
        self.assertEqual(runtime.parse_status("Error: init first")["session"], "UNKNOWN")

    def test_app_names_cannot_be_commands(self):
        apps = runtime.parse_apps("Name: Store: Test\npackageName: com.example.store\nName: bad\npackageName: ;touch /tmp/bad")
        self.assertEqual(apps, [{"name": "Store: Test", "package": "com.example.store"}])

    def test_launch_rejects_bad_package_before_execution(self):
        with patch.object(runtime, "user_command") as run:
            with self.assertRaises(ValueError):
                runtime.Session().launch("--help;touch /tmp/bad")
            run.assert_not_called()

    def boot_patches(self, session, statuses, process):
        return (patch.object(runtime.os, "geteuid", return_value=1000),
                patch.object(runtime, "collect", return_value={"checks": []}),
                patch.object(session, "ensure_display", return_value=False),
                patch.object(runtime, "status", side_effect=statuses),
                patch.object(session, "spawn", return_value=process))

    def run_session(self, statuses, action):
        session = runtime.Session()
        process = Mock()
        process.poll.return_value = None
        patches = self.boot_patches(session, statuses, process)
        with patches[0], patches[1], patches[2], patches[3], patches[4] as spawn, \
                patch.object(runtime, "user_command") as command:
            action(session)
        return spawn, command

    STOPPED = {"session": "STOPPED", "container": "UNKNOWN"}
    RUNNING = {"session": "RUNNING", "container": "RUNNING"}

    def test_start_boots_android_in_the_background(self):
        spawn, _ = self.run_session([self.STOPPED, self.RUNNING], lambda s: s.start())
        spawn.assert_called_once_with(["waydroid", "session", "start"])

    def test_desktop_boots_with_the_full_ui_window(self):
        spawn, _ = self.run_session([self.STOPPED, self.RUNNING], lambda s: s.start(show_desktop=True))
        spawn.assert_called_once_with(["waydroid", "show-full-ui"])

    def test_desktop_of_a_running_session_opens_a_window(self):
        spawn, _ = self.run_session([self.RUNNING], lambda s: s.start(show_desktop=True))
        spawn.assert_called_once_with(["waydroid", "show-full-ui"])

    def test_start_of_a_running_session_opens_nothing(self):
        spawn, command = self.run_session([self.RUNNING], lambda s: s.start())
        spawn.assert_not_called()
        command.assert_not_called()

    def test_open_app_of_a_stopped_session_boots_with_the_app(self):
        spawn, command = self.run_session([self.STOPPED, self.RUNNING], lambda s: s.open_app("com.a.b"))
        spawn.assert_called_once_with(["waydroid", "app", "launch", "com.a.b"])
        command.assert_not_called()

    def test_open_app_of_a_running_session_launches_it(self):
        spawn, command = self.run_session([self.RUNNING], lambda s: s.open_app("com.a.b"))
        spawn.assert_not_called()
        command.assert_called_once_with(["app", "launch", "com.a.b"], env=ANY)

    def test_open_app_rejects_bad_package_before_execution(self):
        session = runtime.Session()
        with patch.object(session, "spawn") as spawn, patch.object(runtime, "user_command") as run:
            with self.assertRaises(ValueError):
                session.open_app("--help;touch /tmp/bad")
            spawn.assert_not_called()
            run.assert_not_called()

    def nested_display(self, alive):
        """Runs ensure_display on X11 with the nested socket answering
        `alive` (a list, one value per connection attempt)."""
        session = runtime.Session()
        weston = Mock()
        weston.poll.return_value = None
        environ = {"DISPLAY": ":0", "XDG_RUNTIME_DIR": "/run/user/1000"}
        with patch.dict(runtime.os.environ, environ, clear=True), \
                patch.object(runtime, "wayland_available", return_value=False), \
                patch.object(runtime, "wayland_socket_alive", side_effect=alive), \
                patch.object(runtime.time, "sleep"), \
                patch.object(session, "spawn", return_value=weston) as spawn:
            started = session.ensure_display()
        return session, started, spawn

    def test_live_nested_weston_is_reused(self):
        session, started, spawn = self.nested_display([True])
        self.assertFalse(started)
        spawn.assert_not_called()
        self.assertEqual(session.env["WAYLAND_DISPLAY"], runtime.NESTED_DISPLAY)

    def test_dead_nested_weston_is_replaced_by_one_that_never_sleeps(self):
        # The socket file of a crashed Weston remains but refuses connections.
        session, started, spawn = self.nested_display([False, False, True])
        self.assertTrue(started)
        args = spawn.call_args.args[0]
        self.assertEqual(args[0], "weston")
        self.assertIn("--idle-time=0", args)
        self.assertIn(f"--socket={runtime.NESTED_DISPLAY}", args)
        self.assertEqual(session.env["WAYLAND_DISPLAY"], runtime.NESTED_DISPLAY)

    LOST = {"session": "RUNNING", "container": "FROZEN", "display": runtime.NESTED_DISPLAY}

    def run_new_display(self, statuses, action):
        session = runtime.Session()
        process = Mock()
        process.poll.return_value = None
        patches = self.boot_patches(session, statuses, process)
        with patches[0], patches[1], patch.object(session, "ensure_display", return_value=True), \
                patches[3], patches[4] as spawn, patch.object(runtime.time, "sleep"), \
                patch.object(runtime, "user_command") as command:
            action(session)
        return spawn, command

    def test_session_on_a_lost_nested_display_is_restarted(self):
        spawn, command = self.run_new_display([self.LOST, self.STOPPED, self.STOPPED, self.RUNNING],
                                              lambda s: s.start(show_desktop=True))
        command.assert_called_once_with(["session", "stop"])
        spawn.assert_called_once_with(["waydroid", "show-full-ui"])

    def test_open_app_after_a_lost_nested_display_boots_with_the_app(self):
        spawn, command = self.run_new_display([self.LOST, self.STOPPED, self.STOPPED, self.RUNNING],
                                              lambda s: s.open_app("com.a.b"))
        command.assert_called_once_with(["session", "stop"])
        spawn.assert_called_once_with(["waydroid", "app", "launch", "com.a.b"])

    def test_session_on_another_display_is_kept(self):
        other = dict(self.RUNNING, display="wayland-0")
        spawn, command = self.run_new_display([other, other], lambda s: s.start())
        command.assert_not_called()
        spawn.assert_not_called()


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.images = self.root / "images"
        self.config = self.root / "waydroid.cfg"
        self.state = self.root / "state"
        self.state.mkdir()
        self.manifest = json.loads((Path(__file__).resolve().parents[1] / "data/release.json").read_text())
        for target, value in (("IMAGES", self.images), ("CONFIG", self.config), ("STATE", self.state), ("USER_DATA", self.root / "userdata")):
            patcher = patch.object(installer, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(installer, "emit")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_manifest_requires_matching_pair(self):
        del self.manifest["images"]["vendor"]
        with self.assertRaises(ValueError):
            installer.validate_manifest(self.manifest)

    def test_manifest_rejects_local_or_http_url(self):
        for url in ("http://example.com/system", "file:///etc/passwd"):
            self.manifest["images"]["system"]["url"] = url
            with self.assertRaises(ValueError):
                installer.validate_manifest(self.manifest)

    def test_manifest_rejects_invalid_hash(self):
        self.manifest["images"]["system"]["image_sha256"] = "broken"
        with self.assertRaises(ValueError):
            installer.validate_manifest(self.manifest)

    def test_existing_install_does_not_modify_packages_or_images(self):
        self.config.write_text("existing userdata installation")
        with patch.object(doctor, "collect", return_value={"checks": []}), patch.object(doctor, "is_initialized", return_value=True), patch.object(installer, "run") as run:
            installer.install()
            run.assert_not_called()
        self.assertEqual(self.config.read_text(), "existing userdata installation")

    def test_incomplete_existing_config_is_not_reported_as_installed(self):
        self.config.write_text("incomplete")
        with patch.object(doctor, "collect", return_value={"checks": []}), patch.object(doctor, "is_initialized", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "不完整"):
                installer.install()

    def test_partial_init_is_not_reported_as_success(self):
        self.config.touch()
        (self.state / "receipt.json").write_text('{"phase":"initializing"}')
        with patch.object(doctor, "collect", return_value={"checks": []}):
            with self.assertRaisesRegex(RuntimeError, "上次初始化未完成"):
                installer.install()

    def test_orphaned_userdata_blocks_reinitialization(self):
        installer.USER_DATA.mkdir()
        sentinel = installer.USER_DATA / "user-file"
        sentinel.write_text("keep me")
        with patch.object(doctor, "collect", return_value={"checks": []}), patch.object(installer, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "已有 Android 数据"):
                installer.install()
            run.assert_not_called()
        self.assertEqual(sentinel.read_text(), "keep me")

    def test_mismatched_existing_images_are_preserved(self):
        self.images.mkdir()
        (self.images / "system.img").write_bytes(b"old image")
        with self.assertRaises(RuntimeError):
            installer.publish_images(self.manifest)
        self.assertEqual((self.images / "system.img").read_bytes(), b"old image")

    def test_second_image_failure_never_publishes_first(self):
        calls = []

        def unpack(source, destination, digest):
            calls.append(destination.name)
            if destination.name == "vendor.img":
                raise RuntimeError("vendor checksum mismatch")
            destination.write_bytes(b"new system")

        with patch.object(installer, "trusted_path"), patch.object(installer, "fetch", return_value=Path("cached")), patch.object(installer, "unpack", side_effect=unpack):
            with self.assertRaisesRegex(RuntimeError, "checksum"):
                installer.publish_images(self.manifest)
        self.assertEqual(calls, ["system.img", "vendor.img"])
        self.assertFalse(self.images.exists())
        self.assertEqual(list(self.root.glob(".desktop-install-*")), [])

    def test_matching_images_can_resume_without_download(self):
        self.images.mkdir()
        for name, item in self.manifest["images"].items():
            payload = name.encode()
            (self.images / (name + ".img")).write_bytes(payload)
            item["image_sha256"] = hashlib.sha256(payload).hexdigest()
        with patch.object(installer, "fetch") as fetch:
            installer.publish_images(self.manifest)
            fetch.assert_not_called()

    def test_symlinked_privileged_metadata_is_rejected(self):
        target = self.root / "release.json"
        target.symlink_to("/etc/passwd")
        with self.assertRaises(RuntimeError):
            installer.trusted_path(target)

    def test_ineffective_compatibility_module_is_not_persisted(self):
        modules = self.root / "modules-load.d/waydroid-desktop.conf"
        report = {"checks": [{"id": "syscalls", "state": "fix"}]}
        with patch.object(installer, "MODULES", modules), patch.object(installer, "run"), patch.object(doctor, "android_syscalls", return_value={"getrlimit": 38}):
            with self.assertRaisesRegex(RuntimeError, "仍不可用"):
                installer.prepare_syscalls(report)
        self.assertFalse(modules.exists())

    def local_image(self, payload=b"compressed system image\x00" * 1000):
        """A downloaded-images folder with system.img.zst, its manifest item,
        and a patched empty cache."""
        cache = self.root / "cache"
        cache.mkdir(exist_ok=True)
        patcher = patch.object(installer, "CACHE", cache)
        patcher.start()
        self.addCleanup(patcher.stop)
        folder = self.root / "downloads"
        folder.mkdir(exist_ok=True)
        (folder / "system.img.zst").write_bytes(payload)
        item = {"size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
        return cache, folder, item

    def test_downloaded_image_is_imported_after_verification(self):
        cache, folder, item = self.local_image()
        target = installer.fetch("system", item, str(folder))
        self.assertEqual(target, cache / "system.img.zst")
        self.assertEqual(target.read_bytes(), (folder / "system.img.zst").read_bytes())
        self.assertEqual(target.stat().st_mode & 0o777, 0o644)
        self.assertEqual(list(cache.glob("*.part")), [])

    def test_downloaded_image_of_another_release_is_not_imported(self):
        cache, folder, item = self.local_image()
        for change, message in ((dict(size=item["size"] + 1), "大小"), (dict(sha256="0" * 64), "校验失败")):
            with self.subTest(change=change), self.assertRaisesRegex(RuntimeError, message):
                installer.fetch("system", {**item, **change}, str(folder))
            self.assertEqual(list(cache.iterdir()), [])

    def test_downloaded_image_must_be_a_regular_file(self):
        cache, folder, item = self.local_image()
        real = folder / "system.img.zst"
        other = self.root / "elsewhere"
        other.mkdir()
        real.rename(other / "system.img.zst")
        (folder / "system.img.zst").symlink_to(other / "system.img.zst")
        with self.assertRaisesRegex(RuntimeError, "没有可读的"):
            installer.fetch("system", item, str(folder))
        (folder / "system.img.zst").unlink()
        os.mkfifo(folder / "system.img.zst")
        with self.assertRaisesRegex(RuntimeError, "不是普通文件"):
            installer.fetch("system", item, str(folder))
        (folder / "system.img.zst").unlink()
        with self.assertRaisesRegex(RuntimeError, "没有可读的"):
            installer.fetch("system", item, str(folder))
        self.assertEqual(list(cache.iterdir()), [])

    def test_verified_cache_wins_over_the_downloaded_folder(self):
        cache, folder, item = self.local_image()
        (cache / "system.img.zst").write_bytes((folder / "system.img.zst").read_bytes())
        (folder / "system.img.zst").unlink()
        with patch.object(installer, "import_local") as imported:
            self.assertEqual(installer.fetch("system", item, str(folder)), cache / "system.img.zst")
            imported.assert_not_called()

    def test_install_passes_the_downloaded_folder_to_every_image(self):
        with patch.object(installer, "trusted_path"), patch.object(installer, "unpack"), \
                patch.object(installer, "fetch", return_value=Path("cached")) as fetch:
            installer.publish_images(self.manifest, "/downloads")
        self.assertEqual([call.args[0] for call in fetch.call_args_list], ["system", "vendor"])
        self.assertTrue(all(call.args[2] == "/downloads" for call in fetch.call_args_list))

    def test_images_option_needs_an_absolute_folder_and_install(self):
        with patch.object(installer.os, "geteuid", return_value=0), patch.object(installer, "install") as install, \
                patch("sys.stderr", new_callable=io.StringIO):
            for argv in (["install", "--images", "downloads"], ["install", "--images", str(self.root / "missing")],
                         ["start-service", "--images", str(self.root)]):
                with self.subTest(argv=argv), self.assertRaises(SystemExit):
                    installer.privileged_main(argv)
            install.assert_not_called()

    def test_locale_option_is_a_language_tag_for_install(self):
        with patch.object(installer.os, "geteuid", return_value=0), patch.object(installer, "install") as install, \
                patch("sys.stderr", new_callable=io.StringIO):
            for argv in (["install", "--locale", "zh_CN.UTF-8"], ["install", "--locale", "zh-CN\nro.x=1"],
                         ["start-service", "--locale", "zh-CN"]):
                with self.subTest(argv=argv), self.assertRaises(SystemExit):
                    installer.privileged_main(argv)
            install.assert_not_called()

    def test_session_language_becomes_an_android_tag(self):
        for environ, tag in (({"LANG": "zh_CN.UTF-8"}, "zh-CN"),
                             ({"LANGUAGE": "zh_TW:en_US", "LANG": "en_US.UTF-8"}, "zh-TW"),
                             ({"LC_ALL": "C.UTF-8", "LANG": "de_DE.UTF-8@euro"}, "de-DE"),
                             ({"LANG": "eo.UTF-8"}, "eo"),
                             ({"LANG": "C"}, None), ({}, None),
                             ({"LANG": "zh_CN.UTF-8\nro.x=1"}, None)):
            with self.subTest(environ=environ):
                self.assertEqual(installer.session_language(environ), tag)

    def test_host_time_zone_follows_localtime(self):
        link, timezone = self.root / "localtime", self.root / "timezone"
        with patch.object(installer, "LOCALTIME", link), patch.object(installer, "TIMEZONE_FILE", timezone):
            self.assertIsNone(installer.host_time_zone())
            timezone.write_text("Europe/Berlin\n")
            self.assertEqual(installer.host_time_zone(), "Europe/Berlin")
            link.symlink_to("/usr/share/zoneinfo/Asia/Shanghai")
            self.assertEqual(installer.host_time_zone(), "Asia/Shanghai")
            link.unlink()
            link.symlink_to("../usr/share/zoneinfo/posix/Etc/GMT+8")
            self.assertEqual(installer.host_time_zone(), "Etc/GMT+8")
            link.unlink()
            timezone.write_text("../../etc/passwd\n")
            self.assertIsNone(installer.host_time_zone())

    def test_first_boot_skips_the_setup_wizard_in_the_host_language_and_zone(self):
        with patch.object(installer, "host_time_zone", return_value="Asia/Shanghai"), \
                patch.object(installer, "render_node", return_value="/dev/dri/renderD128"):
            self.assertEqual(installer.first_boot_properties("zh-CN"),
                             {"ro.setupwizard.mode": "DISABLED", "ro.config.media_vol_default": "15",
                              "persist.sys.locale": "zh-CN", "persist.sys.timezone": "Asia/Shanghai",
                              "persist.waydroid.host_timezone": "Asia/Shanghai",
                              "ro.hardware.gralloc": "minigbm_gbm_mesa"})
            self.assertEqual(installer.first_boot_properties("zh-CN", software=True)["ro.hardware.egl"],
                             "swiftshader")
        locale = self.root / "locale.conf"
        locale.write_text('LANG="en_GB.UTF-8"\n')
        with patch.object(installer, "host_time_zone", return_value=None), \
                patch.object(installer, "render_node", return_value="/dev/dri/renderD128"), \
                patch.object(installer, "LOCALE_FILES", (self.root / "missing", locale)):
            self.assertEqual(installer.first_boot_properties(),
                             {"ro.setupwizard.mode": "DISABLED", "ro.config.media_vol_default": "15",
                              "persist.sys.locale": "en-GB", "ro.hardware.gralloc": "minigbm_gbm_mesa"})

    def test_gpu_first_boot_uses_the_gralloc_the_image_ships(self):
        with patch.object(installer, "host_time_zone", return_value=None), \
                patch.object(installer, "render_node", return_value="/dev/dri/renderD128"):
            self.assertEqual(installer.first_boot_properties("zh-CN")["ro.hardware.gralloc"],
                             "minigbm_gbm_mesa")
            software = installer.first_boot_properties("zh-CN", software=True)
            self.assertEqual(software["ro.hardware.gralloc"], "default")
            self.assertEqual(software["ro.hardware.egl"], "swiftshader")
        # Without a GPU the image drives, software rendering is asked for even
        # where Waydroid would take a render node.
        with patch.object(installer, "host_time_zone", return_value=None), \
                patch.object(installer, "render_node", return_value=None):
            properties = installer.first_boot_properties("zh-CN")
            self.assertEqual(properties["ro.hardware.gralloc"], "default")
            self.assertEqual(properties["ro.hardware.egl"], "swiftshader")

    def gpus(self):
        dri, drm = self.root / "dev/dri", self.root / "sys/class/drm"
        dri.mkdir(parents=True)

        def node(name, driver=None, card=None, connected=None):
            (dri / name).touch()
            if driver is not None:
                (drm / name / "device").mkdir(parents=True)
                (drm / name / "device/uevent").write_text(f"DRIVER={driver}\nPCI_ID=1002:67DF\n")
            if card is not None:
                (drm / name / "device/drm" / card).mkdir(parents=True)
                for output, status in (("DP-1", "disconnected"), ("HDMI-A-1", connected)):
                    if status is not None:
                        (drm / f"{card}-{output}").mkdir(parents=True)
                        (drm / f"{card}-{output}/status").write_text(status + "\n")

        for target, value in (("DEV_DRI", dri), ("SYS_DRM", drm)):
            patcher = patch.object(installer, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return dri, node

    def test_render_node_takes_a_gpu_the_image_drives(self):
        dri, node = self.gpus()
        self.assertIsNone(installer.render_node())
        node("renderD128", "nvidia")
        self.assertIsNone(installer.render_node())
        self.assertIsNone(installer.waydroid_node())
        # Waydroid takes these, and Android's composer then finds no driver.
        node("renderD127")
        node("renderD126", "nouveau")
        self.assertIsNone(installer.render_node())
        self.assertEqual(installer.waydroid_node(), str(dri / "renderD126"))
        node("renderD129", "amdgpu")
        self.assertEqual(installer.render_node(), str(dri / "renderD129"))

    def test_render_node_prefers_the_gpu_with_a_display(self):
        # An Intel DG1 (xe) drives the only display, an AMD card is headless.
        dri, node = self.gpus()
        node("renderD128", "amdgpu", card="card0")
        node("renderD129", "xe", card="card1", connected="connected")
        self.assertEqual(installer.render_node(INTEL_IMAGE), str(dri / "renderD129"))
        self.assertEqual(installer.waydroid_node(), str(dri / "renderD128"))
        self.assertEqual(installer.first_boot_config(drivers=INTEL_IMAGE)["waydroid"],
                         {"drm_device": str(dri / "renderD129")})
        self.assertNotIn("waydroid", installer.first_boot_config(software=True, drivers=INTEL_IMAGE))
        self.assertEqual(installer.gpu_message(drivers=INTEL_IMAGE),
                         f"图形：Android 使用 {dri / 'renderD129'}（xe）")
        # An image without Intel drivers renders on the AMD card.
        self.assertEqual(installer.render_node(), str(dri / "renderD128"))
        self.assertNotIn("waydroid", installer.first_boot_config())
        self.assertIn("画面要跨 GPU 交给桌面", installer.gpu_message())

    def test_render_node_order_is_kept_where_waydroid_agrees(self):
        dri, node = self.gpus()
        node("renderD128", "xe", card="card0", connected="connected")
        node("renderD129", "amdgpu", card="card1")
        self.assertEqual(installer.render_node(INTEL_IMAGE), str(dri / "renderD128"))
        self.assertNotIn("waydroid", installer.first_boot_config(drivers=INTEL_IMAGE))

    def test_gpu_message_names_unsupported_and_cross_gpu_rendering(self):
        dri, node = self.gpus()
        self.assertEqual(installer.gpu_message(), "图形：未找到 GPU，使用软件渲染")
        self.assertEqual(installer.gpu_message(software=True), "图形：按选择使用软件渲染")
        node("renderD128", "nouveau", card="card0", connected="connected")
        self.assertEqual(installer.gpu_message(),
                         "图形：镜像不含这台电脑 GPU 的驱动（nouveau），使用软件渲染；"
                         "镜像支持的内核驱动：amdgpu、radeon、virtio_gpu、vmwgfx")
        self.assertNotIn("waydroid", installer.first_boot_config())
        node("renderD129", "amdgpu", card="card1")
        self.assertEqual(installer.render_node(), str(dri / "renderD129"))
        self.assertIn("画面要跨 GPU 交给桌面", installer.gpu_message())

    def test_manifest_lists_the_gpu_drivers_of_its_images(self):
        self.assertEqual(installer.image_gpu_drivers(installer.validate_manifest(self.manifest)),
                         installer.IMAGE_GPU_DRIVERS)
        self.manifest["gpu_drivers"] = list(INTEL_IMAGE)
        self.assertEqual(installer.image_gpu_drivers(installer.validate_manifest(self.manifest)), INTEL_IMAGE)
        for drivers in ("amdgpu", ["amdgpu", "../xe"], [1]):
            self.manifest["gpu_drivers"] = drivers
            with self.assertRaises(ValueError):
                installer.validate_manifest(self.manifest)
        shipped = json.loads((Path(__file__).parents[1] / "data/release.json").read_text())
        self.assertEqual(installer.image_gpu_drivers(installer.validate_manifest(shipped)),
                         installer.IMAGE_GPU_DRIVERS)

    def test_first_boot_config_is_read_by_waydroid_init(self):
        import configparser
        with patch.object(installer, "trusted_path"), \
                patch.object(installer, "render_node", return_value="/dev/dri/renderD129"), \
                patch.object(installer, "waydroid_node", return_value="/dev/dri/renderD128"), \
                patch.object(installer, "host_time_zone", return_value="Asia/Shanghai"):
            installer.write_first_boot_config("zh-CN", software=False)
        config = configparser.ConfigParser()
        config.read(self.config)
        self.assertEqual(dict(config["properties"]),
                         {"ro.setupwizard.mode": "DISABLED", "ro.config.media_vol_default": "15",
                          "persist.sys.locale": "zh-CN", "persist.sys.timezone": "Asia/Shanghai",
                          "persist.waydroid.host_timezone": "Asia/Shanghai",
                          "ro.hardware.gralloc": "minigbm_gbm_mesa"})
        # tools/helpers/gpu.py reads cfg["waydroid"].get("drm_device").
        self.assertEqual(dict(config["waydroid"]), {"drm_device": "/dev/dri/renderD129"})

    @unittest.skipUnless(shutil.which("zstd"), "zstd needed for decompression integration check")
    def test_real_decompressor_accepts_correct_image(self):
        source = self.root / "source.zst"
        payload = b"Android image fixture\x00" * 2000
        source.write_bytes(subprocess.check_output(["zstd", "-q", "--stdout"], input=payload))
        target = self.root / "system.img"
        installer.unpack(source, target, hashlib.sha256(payload).hexdigest())
        self.assertEqual(target.read_bytes(), payload)

    @unittest.skipUnless(shutil.which("zstd"), "zstd needed for decompression integration check")
    def test_real_decompressor_rejects_wrong_image(self):
        source = self.root / "source.zst"
        source.write_bytes(subprocess.check_output(["zstd", "-q", "--stdout"], input=b"corrupted artifact"))
        with self.assertRaisesRegex(RuntimeError, "校验失败"):
            installer.unpack(source, self.root / "system.img", "0" * 64)


if __name__ == "__main__":
    unittest.main()
