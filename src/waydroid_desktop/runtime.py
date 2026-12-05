"""Unprivileged desktop session management."""

import os
import ipaddress
import json
from pathlib import Path
import re
import shutil
import subprocess
import time

from .doctor import command, wayland_available, wayland_socket_alive, collect, runtime_blockers

# The nested Weston's socket in XDG_RUNTIME_DIR on an X11 desktop.
NESTED_DISPLAY = "waydroid-desktop-0"


def parse_status(text):
    fields = {}
    for line in text.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    return dict(session=fields.get("Session", "UNKNOWN"), container=fields.get("Container", "UNKNOWN"),
                ip=fields.get("IP address", "—"), display=fields.get("Wayland display"))


def bridge_address(text):
    """The image uses static IPv4; upstream's DHCP lease lookup may be empty."""
    try:
        entries = json.loads(text)
        addresses = set()
        for entry in entries:
            if not entry.get("lladdr") or not set(entry.get("state", ())) & {"REACHABLE", "STALE", "DELAY", "PROBE", "PERMANENT"}:
                continue
            address = ipaddress.ip_address(entry["dst"])
            if address.version == 4:
                addresses.add(str(address))
        return addresses.pop() if len(addresses) == 1 else "UNKNOWN"
    except (ValueError, KeyError, TypeError, AttributeError):
        return "UNKNOWN"


_provisioned = False


def provisioned():
    """Whether Android's setup wizard has finished, or never waits for the
    user. ActivityManager sets the property once
    Settings.Global.DEVICE_PROVISIONED is set; until then Android opens no
    application. It does so on system_server's main thread, which a slow
    first boot can keep busy for minutes after the wizard skipped itself
    (ro.setupwizard.mode=DISABLED, new installs). Both stay set, so only a
    yes is cached."""
    global _provisioned
    for prop, done in (("persist.sys.device_provisioned", "1"), ("ro.setupwizard.mode", "DISABLED")):
        if _provisioned:
            break
        code, value = command(["waydroid", "prop", "get", prop])
        _provisioned = code == 0 and value.strip() == done
    return _provisioned


def status():
    if not shutil.which("waydroid"):
        return dict(session="NOT_INSTALLED", container="UNKNOWN", ip="—", boot=False)
    if not Path("/var/lib/waydroid/waydroid.cfg").exists():
        return dict(session="NOT_INITIALIZED", container="UNKNOWN", ip="—", boot=False)
    code, text = command(["waydroid", "status"])
    result = parse_status(text)
    result["boot"] = None if result["container"] == "FROZEN" else False
    if result["container"] == "RUNNING":
        code, value = command(["waydroid", "prop", "get", "sys.boot_completed"])
        result["boot"] = code == 0 and value.strip() == "1"
    if result["boot"]:
        result["provisioned"] = provisioned()
    if result["container"] in ("RUNNING", "FROZEN") and result["ip"] == "UNKNOWN":
        code, neighbors = command(["ip", "-j", "neigh", "show", "dev", "waydroid0"])
        if code == 0:
            result["ip"] = bridge_address(neighbors)
    return result


def parse_apps(text):
    apps = []
    current = {}
    for line in text.splitlines():
        key, sep, value = line.strip().partition(":")
        if key == "Name" and sep:
            current = {"name": value.strip()}
        elif key == "packageName" and sep and re.fullmatch(r"[A-Za-z0-9_.]+", value.strip()):
            current["package"] = value.strip()
            apps.append(current.copy())
    return apps


def applications():
    code, text = command(["waydroid", "app", "list"], timeout=30)
    if code:
        raise RuntimeError(text)
    return parse_apps(text)


def user_command(args, timeout=30, env=None):
    if os.geteuid() == 0:
        raise RuntimeError("请以桌面用户运行，不能以 root 启动 Android 图形会话")
    if env is None:
        code, text = command(["waydroid", *args], timeout=timeout)
    else:
        result = subprocess.run(["waydroid", *args], timeout=timeout, env=env,
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        code, text = result.returncode, result.stdout.strip()
    if code:
        raise RuntimeError(text)
    return text


def unfreeze():
    """Resumes a paused Android as Waydroid's app launch does: through the
    container manager on the system bus, which a desktop user may call."""
    import dbus
    manager = dbus.SystemBus().get_object("id.waydro.Container", "/ContainerManager")
    dbus.Interface(manager, "id.waydro.ContainerManager").Unfreeze(timeout=60)


class Session:
    def __init__(self):
        self.weston = None
        self.child = None
        self.env = os.environ.copy()
        self.log_dir = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "waydroid-desktop"

    def spawn(self, args):
        self.log_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (self.log_dir / "session.log").open("a") as log:
            return subprocess.Popen(args, env=self.env, stdout=log, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, start_new_session=True)

    def ensure_display(self):
        """Gives the session a Wayland display: the desktop's own or, on X11,
        a nested Weston on NESTED_DISPLAY. Returns whether it started that
        Weston now."""
        if wayland_available():
            return False
        if not os.environ.get("DISPLAY") or not os.environ.get("XDG_RUNTIME_DIR"):
            raise RuntimeError("请从 Wayland 或 X11 桌面启动；当前没有可用的图形会话")
        socket = Path(os.environ["XDG_RUNTIME_DIR"]) / NESTED_DISPLAY
        self.env["WAYLAND_DISPLAY"] = socket.name
        # Connect, not just look for the file: a Weston that died leaves its
        # socket behind (a new one removes it, holding the socket's lock file).
        if wayland_socket_alive(socket):
            return False
        # --idle-time=0: the host desktop blanks the screen. Weston 16's
        # desktop shell crashes on the first click after its own idle sleep,
        # and the Android session loses its display with it.
        self.weston = self.spawn(["weston", "--backend=x11", "--renderer=pixman", "--idle-time=0",
                                  f"--socket={NESTED_DISPLAY}", "--width=1280", "--height=800"])
        for _ in range(100):
            if wayland_socket_alive(socket):
                return True
            if self.weston.poll() is not None:
                raise RuntimeError(f"嵌套 Weston 启动失败，日志：{self.log_dir / 'session.log'}")
            time.sleep(0.1)
        self.weston.terminate()
        raise RuntimeError("等待 Weston 显示超时")

    def leave_lost_display(self):
        """Stops a session that still runs on the nested display after its
        Weston died and a new one was started: Waydroid bind-mounts the
        socket file into the container when the session starts, so that
        session can never reach the new Weston."""
        current = status()
        if current["session"] != "RUNNING" or current.get("display") != NESTED_DISPLAY:
            return
        user_command(["session", "stop"])
        if self.child is not None:
            try:
                self.child.wait(timeout=30)
            except subprocess.TimeoutExpired:
                raise RuntimeError("旧的 Android 会话停止超时，请查看会话日志") from None
        for _ in range(30):
            if status()["session"] != "RUNNING":
                return
            time.sleep(1)
        raise RuntimeError("旧的 Android 会话仍在运行，请稍后重试")

    def check(self):
        if os.geteuid() == 0:
            raise RuntimeError("不能以 root 启动图形会话")
        report = collect()
        failures = runtime_blockers(report)
        failures += [item for item in report["checks"] if item["id"] == "syscalls" and item["state"] == "fix"]
        if failures:
            raise RuntimeError("无法启动：" + "；".join(item["detail"] for item in failures))
        if self.ensure_display():
            self.leave_lost_display()

    def boot(self, command):
        """Starts the Android session as `command`, a Waydroid command that
        stays in the foreground as the session (session start, show-full-ui or
        app launch), on the desktop's own Wayland display, and waits until the
        session runs. Applications then open as windows of the desktop.
        Returns whether it ran `command`: a start already in progress is
        waited for instead."""
        spawned = self.child is None or self.child.poll() is not None
        if spawned:
            self.child = self.spawn(["waydroid", *command])
        for _ in range(60):
            current = status()
            if current["session"] == "RUNNING" and current["container"] == "RUNNING":
                return spawned
            if self.child.poll() is not None:
                raise RuntimeError(f"Android 会话启动失败，日志：{self.log_dir / 'session.log'}")
            time.sleep(1)
        raise RuntimeError("Android 会话仍未就绪，请查看会话日志")

    def start(self, show_desktop=False):
        """Starts Android in the background, or with show_desktop also shows
        the full Android desktop in its own window."""
        self.check()
        if status()["session"] != "RUNNING" and \
                self.boot(["show-full-ui"] if show_desktop else ["session", "start"]):
            return
        if show_desktop:
            self.spawn(["waydroid", "show-full-ui"])

    def open_app(self, package):
        """Opens an application in its own window, starting Android first if
        needed (Waydroid then launches it once the session runs)."""
        if not re.fullmatch(r"[A-Za-z0-9_.]+", package):
            raise ValueError("无效的 Android 包名")
        self.check()
        if status()["session"] != "RUNNING" and self.boot(["app", "launch", package]):
            return
        self.launch(package)

    def stop(self):
        user_command(["session", "stop"])
        if self.child is not None:
            try:
                self.child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                raise RuntimeError("会话停止超时，请查看日志；未强制终止") from None
        if self.weston and self.weston.poll() is None:
            self.weston.terminate()

    def launch(self, package):
        if not re.fullmatch(r"[A-Za-z0-9_.]+", package):
            raise ValueError("无效的 Android 包名")
        user_command(["app", "launch", package], env=self.env)

    def set_seamless(self, enabled):
        value = "true" if enabled else "false"
        user_command(["prop", "set", "persist.waydroid.multi_windows", value])
        actual = user_command(["prop", "get", "persist.waydroid.multi_windows"])
        if actual.strip() != value:
            raise RuntimeError("多窗口设置未生效；请确认 Android 已启动")
