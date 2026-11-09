"""Private headless Wayland display for the tabbed desktop prototype.

Sway owns real Android surfaces and input focus. WayVNC transports its output
over a user-private Unix socket; Electron never listens on a network port.
This first transport copies pixels. It is not the future DMA-BUF fast path.
"""

import configparser
import json
import os
import re
from pathlib import Path
import shutil
import shlex
import socket
import struct
import subprocess
import tempfile
import time


def windows(tree):
    result = []
    input_focused = False
    def visit(node):
        nonlocal input_focused
        app_id = node.get("app_id")
        if app_id in ("waydroid.InputMethod", "waydroid.com.android.systemui"):
            input_focused |= bool(node.get("focused"))
        elif app_id and (app_id == "Waydroid" or app_id.startswith("waydroid.")):
            result.append({"id": node["id"], "app_id": app_id,
                           "title": node.get("name") or app_id,
                           "focused": bool(node.get("focused"))})
        children = node.get("nodes", []) + node.get("floating_nodes", [])
        # Sway's focus list is most-recent first. The Android keyboard is an
        # auxiliary surface; its preceding application remains the active tab.
        order = {identity: index for index, identity in enumerate(node.get("focus", []))}
        for child in sorted(children, key=lambda child: order.get(child.get("id"), len(order))):
            visit(child)
    visit(tree)
    if input_focused and result and not any(window["focused"] for window in result):
        result[0]["focused"] = True
    return result


class Display:
    def __init__(self, log_dir):
        self.log_dir = log_dir
        self.directory = None
        self.compositor = None
        self.capture = None
        self.env = None

    @property
    def active(self):
        return self.compositor is not None and self.compositor.poll() is None

    def has_app_tabs(self):
        # Necessary protocol marker, not a claim that every application works.
        return Path("/var/lib/waydroid/rootfs/vendor/lib64/vendor.waydroid.window@1.4.so").is_file()

    def ipc(self, kind, payload=""):
        if not self.active:
            raise RuntimeError("页签显示服务未运行，请重新启动 Android")
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(3)
            connection.connect(str(self.directory / "sway.sock"))
            data = payload.encode()
            connection.sendall(b"i3-ipc" + struct.pack("<II", len(data), kind) + data)
            def read(size):
                value = bytearray()
                while len(value) < size:
                    chunk = connection.recv(size - len(value))
                    if not chunk:
                        raise RuntimeError("页签显示服务连接已断开")
                    value.extend(chunk)
                return value
            header = read(14)
            length, reply_kind = struct.unpack("<II", header[6:])
            if header[:6] != b"i3-ipc" or reply_kind != kind or length > 4 * 1024 * 1024:
                raise RuntimeError("无效的显示服务响应")
            return json.loads(read(length))

    def command(self, command):
        result = self.ipc(0, command)
        if any(not item.get("success") for item in result):
            raise RuntimeError("窗口操作失败：" + str(result)[:300])

    def state(self):
        if not self.active:
            return {"active": False, "windows": []}
        return {"active": True, "windows": windows(self.ipc(4)),
                "transport": "local-rfb", "width": 1280, "height": 800,
                "app_tabs_available": self.has_app_tabs()}

    def focus(self, identity):
        if type(identity) is not int or identity not in {w["id"] for w in self.state()["windows"]}:
            raise ValueError("窗口已关闭，请重新打开应用")
        # Only validated numeric IDs enter the compositor command language.
        # Fullscreen pins the active task to the canvas despite transient caption
        # geometry; it also prevents other application surfaces showing behind it.
        self.command(f"[con_id={identity}] focus, resize set width 1280 px height 800 px, move position 0 px 0 px, fullscreen enable")

    def close_window(self, identity):
        window = next((w for w in self.state()["windows"] if w["id"] == identity), None)
        if type(identity) is not int or not window or window["app_id"] == "Waydroid":
            raise ValueError("不能关闭此窗口；请使用停止 Android 结束桌面")
        self.command(f"[con_id={identity}] kill")
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if identity not in {w["id"] for w in self.state()["windows"]}:
                return
            time.sleep(0.1)
        raise RuntimeError("Android 窗口尚未关闭，请稍后重试")

    def start(self):
        if self.active:
            return self.env
        if self.directory:
            self.stop()
        missing = [name for name in ("sway", "wayvnc") if not shutil.which(name)]
        if missing:
            raise RuntimeError("缺少页签显示组件：" + ", ".join(missing) + "；请安装新版桌面软件包")
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR", ""))
        if not runtime.is_absolute() or runtime.stat().st_uid != os.getuid():
            raise RuntimeError("需要当前桌面用户的 XDG_RUNTIME_DIR")
        self.directory = Path(tempfile.mkdtemp(prefix="waydroid-tabs-", dir=runtime))
        config = self.directory / "sway.conf"
        config.write_text(f'''xwayland disable
output HEADLESS-1 mode 1280x800
output * bg #111619 solid_color
seat seat0 fallback true
default_border none
default_floating_border none
focus_follows_mouse no
focus_on_window_activation focus
popup_during_fullscreen leave_fullscreen
no_focus [app_id="^waydroid[.]com[.]android[.]systemui$"]
for_window [all] floating enable, border none, resize set width 1280 px height 800 px, move position 0 px 0 px
exec /usr/bin/printenv WAYLAND_DISPLAY > {shlex.quote(str(self.directory / "wayland-name"))}
''')
        self.log_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        env = os.environ.copy()
        env.update(SWAYSOCK=str(self.directory / "sway.sock"), WLR_BACKENDS="headless", WLR_HEADLESS_OUTPUTS="1",
                   WLR_LIBINPUT_NO_DEVICES="1")
        config_values = configparser.ConfigParser()
        config_values.read("/var/lib/waydroid/waydroid.cfg")
        if config_values.get("properties", "ro.hardware.gralloc", fallback="") == "default":
            env["WLR_RENDERER"] = "pixman"
        else:
            # Allow wlroots to use EGL/GBM and import Android DMA-BUFs on GPU
            # hosts. The VM uses the explicit software path above.
            env.pop("WLR_RENDERER", None)
        # Do not export the nested display into the user's real desktop/D-Bus.
        env.pop("WAYLAND_DISPLAY", None)
        env.pop("DISPLAY", None)
        try:
            with (self.log_dir / "display.log").open("a") as log:
                self.compositor = subprocess.Popen(["sway", "-c", str(config)], env=env,
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
                self.wait_socket(self.directory / "sway.sock", self.compositor)
                for _ in range(100):
                    try:
                        name = (self.directory / "wayland-name").read_text().strip()
                    except FileNotFoundError:
                        name = ""
                    if re.fullmatch(r"wayland-[0-9]+", name):
                        break
                    if self.compositor.poll() is not None:
                        raise RuntimeError("页签显示服务意外退出")
                    time.sleep(0.05)
                else:
                    raise RuntimeError("显示服务未返回有效的 Wayland socket")
                self.env = os.environ.copy()
                self.env["WAYLAND_DISPLAY"] = name
                # Empty config prevents loading a user-wide network listener or auth setup.
                capture_config = self.directory / "capture.conf"
                capture_config.write_text("")
                self.capture = subprocess.Popen(["wayvnc", "--unix-socket", "--disable-resizing",
                    "--max-fps=30", "--config=" + str(capture_config),
                    "--socket=" + str(self.directory / "control.sock"),
                    str(self.directory / "video.sock")], env=self.env,
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
                self.wait_socket(self.directory / "video.sock", self.capture)
            return self.env
        except Exception:
            self.stop()
            raise

    def wait_socket(self, path, process):
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError("页签显示服务启动失败，详情见诊断中的 display.log")
            if path.exists():
                return
            time.sleep(0.05)
        raise RuntimeError("页签显示服务启动超时")

    def stop(self):
        for process in (self.capture, self.compositor):
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        if self.directory:
            shutil.rmtree(self.directory)
        self.capture = self.compositor = self.directory = self.env = None
