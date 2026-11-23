"""Local JSON-lines service. No TCP listener, shell strings or root session."""

import base64
from collections import deque
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from . import __version__, app_props, berberis, doctor, runtime, settings
from .display import Display


HELPER = "/usr/libexec/waydroid-desktop-helper"
PACKAGE = re.compile(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+")


class Service:
    def __init__(self, emit=lambda event: None):
        self.session = runtime.Session()
        self.display = Display(self.session.log_dir)
        self.owns_session = False
        self.emit = emit
        self.report = None
        self.history = deque(maxlen=400)

    def log(self, message, **extra):
        self.history.append(str(message))
        self.emit({"event": "progress", "message": str(message), **extra})

    def helper(self, operation, software=False):
        if operation not in ("install", "start-service") or type(software) is not bool:
            raise ValueError("无效的安装操作")
        args = ["pkexec", HELPER, operation] + (["--software"] if software else [])
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True) as process:
            for line in process.stdout:
                try:
                    event = json.loads(line)
                    progress = event.get("progress")
                    extra = {"progress": progress} if isinstance(progress, (int, float)) else {}
                    self.log(event.get("message", line.rstrip()), **extra)
                except (ValueError, AttributeError):
                    self.log(line.rstrip())
            if process.wait():
                raise RuntimeError("授权已取消或安装失败，详细原因见诊断日志")

    def snapshot(self, full=False):
        if full or self.report is None:
            self.report = doctor.collect()
        state = runtime.status()
        state["initialized"] = doctor.is_initialized()
        return {"state": state, "report": self.report, "version": __version__,
                "display": self.display.state(),
                "runtime_blockers": doctor.runtime_blockers(self.report)}

    def require_boot(self):
        state = runtime.status()
        if not state.get("boot"):
            raise RuntimeError("请先打开 Android 桌面，等待启动完成后重试")

    def app_command(self, args, timeout):
        output = runtime.user_command(args, timeout=timeout)
        if output:
            self.log(output)
        # The pinned Waydroid CLI logs Binder exceptions but can still exit 0.
        failures = ("Failed with code:", "Failed to access IPlatform service",
                    "Failed to uninstall package:", "WayDroid session is stopped",
                    "Sending reply failed")
        if any(message in output for message in failures):
            raise RuntimeError("Android 应用管理接口返回错误，操作未完成。" + output[:500])

    def apps(self):
        self.require_boot()
        apps = runtime.applications()
        icons = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "waydroid/data/icons"
        for app in apps:
            if not PACKAGE.fullmatch(app["package"]):
                continue
            try:
                # Only bounded PNG data crosses into the renderer. Never expose
                # arbitrary desktop files or renderer-selected filesystem paths.
                with (icons / (app["package"] + ".png")).open("rb") as stream:
                    data = stream.read(512 * 1024 + 1)
                if len(data) <= 512 * 1024 and data.startswith(b"\x89PNG\r\n\x1a\n"):
                    app["icon"] = "data:image/png;base64," + base64.b64encode(data).decode("ascii")
            except OSError:
                pass
        return apps

    def start(self):
        report = doctor.collect()
        failures = doctor.runtime_blockers(report)
        if failures:
            raise RuntimeError("无法启动：" + "；".join(c["detail"] for c in failures))
        code, _ = doctor.command(["systemctl", "is-active", "--quiet", "waydroid-container.service"])
        if code or any(c["id"] == "syscalls" and c["state"] == "fix" for c in report["checks"]):
            self.helper("start-service")
        self.session.start()

    def start_tabs(self):
        if not self.display.active:
            if runtime.status()["session"] == "RUNNING":
                raise RuntimeError("Android 正在独立窗口中运行。请先停止 Android，再从这里启动页签模式。")
            self.session.env = self.display.start().copy()
            self.session.env["WAYDROID_DESKTOP_PRIVATE_DISPLAY"] = "1"
        # Mark before starting: partial startup must also be cleaned up on exit.
        self.owns_session = True
        self.start()
        return self.display.state()

    def stop(self):
        self.session.stop()
        self.owns_session = False
        self.display.stop()
        self.session.env = os.environ.copy()

    def open_app(self, package):
        if not self.display.active:
            self.session.launch(package)
            return
        if not self.display.has_app_tabs():
            raise RuntimeError("当前镜像缺少新版 Seamless 组件，应用页签不可用。请更新配套 Android 镜像。")
        seamless = settings.read()["seamless"]
        self.session.launch(package)
        if not seamless:
            self.session.start()
            return
        # Full-UI -> seamless reconstructs surfaces asynchronously. A restored
        # Home/task wallpaper can take focus while the requested task launches.
        # Wait for its real window and explicitly raise/size it for our canvas.
        for attempt in range(60):
            time.sleep(0.25)
            matches = [window for window in self.display.state()["windows"]
                       if window["app_id"] == "waydroid." + package]
            if matches:
                self.display.focus(matches[0]["id"])
                return
            if attempt == 11:
                # Retry once after mode reconstruction, using Waydroid's normal
                # package launch semantics (never force-stop or remove tasks).
                self.session.launch(package)
        raise RuntimeError("应用尚未创建可显示的窗口，请稍后重试或查看诊断日志")

    def shutdown(self):
        if self.owns_session:
            # Do not stop a subsequently launched external session after our
            # private session was stopped outside this application.
            state = runtime.status()
            if state.get("display") == self.session.env.get("WAYLAND_DISPLAY"):
                self.stop()
                return
            if state["session"] == "UNKNOWN":
                raise RuntimeError("无法确认 Android 会话归属，请在诊断中检查后重试")
        self.owns_session = False
        self.display.stop()

    def logs(self):
        parts = ["Waydroid Desktop " + __version__, "\n本次任务\n" + "\n".join(self.history)]
        for path in (Path("/var/lib/waydroid-desktop/install.jsonl"), self.session.log_dir / "session.log",
                     self.session.log_dir / "display.log"):
            try:
                with path.open("rb") as stream:
                    stream.seek(0, 2)
                    stream.seek(max(0, stream.tell() - 48000))
                    content = stream.read(48000).decode("utf-8", errors="replace")
                parts.append(f"\n{path.name}\n{content}")
            except OSError:
                parts.append(f"\n{path.name}：暂无可读取日志")
        return "\n".join(parts)

    def dispatch(self, method, params):
        if not isinstance(params, dict):
            raise ValueError("参数必须是对象")
        if method == "snapshot":
            return self.snapshot(bool(params.get("full")))
        if method == "apps":
            return self.apps()
        if method == "logs":
            return self.logs()
        if method == "settings":
            self.require_boot()
            return settings.read()
        if method == "berberis-status":
            self.require_boot()
            return berberis.status()
        if method == "berberis":
            self.require_boot()
            action = params.get("action")
            result = berberis.manage(action, {k: v for k, v in params.items() if k != "action"})
            self.log("翻译缓存：" + " ".join(berberis.ctl_words(action, {k: v for k, v in params.items() if k != "action"})))
            return result
        if method == "app-setting":
            self.require_boot()
            if set(params) != {"package", "kind", "value"}:
                raise ValueError("无效的应用设置参数")
            result = app_props.apply(params["package"], params["kind"], params["value"])
            self.log(f"应用设置：{result['property']} = {result['value'] or '（默认）'}")
            return result
        if method == "tabs-state":
            return self.display.state()
        if method == "tabs-start":
            return self.start_tabs()
        if method == "tabs-video":
            if not self.display.active or not self.display.capture or self.display.capture.poll() is not None:
                raise RuntimeError("画面服务未运行，请停止 Android 后重新启动")
            return str(self.display.directory / "video.sock")
        if method == "tabs-focus":
            self.display.focus(params.get("id"))
            return self.display.state()
        if method == "tabs-close":
            self.display.close_window(params.get("id"))
            return self.display.state()
        if method == "shutdown":
            self.shutdown()
            return {"message": "已停止页签会话"}
        if method == "save-settings":
            self.require_boot()
            if params.get("seamless") and self.display.active and not self.display.has_app_tabs():
                raise RuntimeError("当前镜像缺少新版 Seamless 组件，请先更新配套 Android 镜像")
            return settings.apply(params)
        if method == "start":
            self.start()
        elif method == "stop":
            self.stop()
        elif method == "install":
            software = params.get("software", False)
            if type(software) is not bool:
                raise ValueError("无效的软件渲染设置")
            self.helper("install", software)
        elif method in ("launch", "remove"):
            self.require_boot()
            package = params.get("package", "")
            if not isinstance(package, str) or not PACKAGE.fullmatch(package):
                raise ValueError("无效的 Android 包名")
            if method == "launch":
                self.open_app(package)
                return {"message": "已发送启动请求"}
            installed = {a["package"] for a in runtime.applications()}
            if package not in installed:
                raise ValueError("应用未安装或列表已改变，请刷新后重试")
            self.app_command(["app", "remove", package], timeout=120)
            for attempt in range(10):
                if package not in {a["package"] for a in runtime.applications()}:
                    break
                time.sleep(1)
            else:
                raise RuntimeError("应用仍在列表中，卸载未完成")
        elif method == "install-apk":
            self.require_boot()
            path = Path(params.get("path", ""))
            if not path.is_absolute() or path.suffix.lower() != ".apk" or not path.is_file():
                raise ValueError("请选择本机的 APK 文件")
            self.app_command(["app", "install", str(path)], timeout=180)
            # Waydroid's install API is asynchronous; exit 0 is not proof that
            # PackageManager installed an APK. The UI deliberately says submitted.
            return {"message": "APK 已提交给 Android，请刷新应用列表确认安装结果"}
        else:
            raise ValueError("不支持的操作：" + str(method))
        return self.snapshot(True)


def main():
    if os.geteuid() == 0:
        raise SystemExit("桌面服务不能以 root 运行")
    def emit(value):
        print(json.dumps(value, ensure_ascii=False), flush=True)
    service = Service(emit)
    try:
        while True:
            line = sys.stdin.buffer.readline(65538)
            if not line:
                break
            request_id = None
            try:
                if len(line) > 65536:
                    raise ValueError("请求过长")
                request = json.loads(line)
                if not isinstance(request, dict) or type(request.get("id")) is not int:
                    raise ValueError("无效请求")
                request_id = request["id"]
                result = service.dispatch(request.get("method"), request.get("params", {}))
                emit({"id": request_id, "result": result})
            except Exception as exc:
                service.log(str(exc))
                emit({"id": request_id, "error": str(exc)})
            if len(line) > 65536:
                break
    except BrokenPipeError:
        pass
    finally:
        # EOF and a broken response pipe both end an owned private session.
        # Do not stop an unrelated externally started session.
        service.shutdown()



if __name__ == "__main__":
    main()
