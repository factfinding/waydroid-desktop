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

from . import __version__, app_props, berberis, doctor, installer, runtime, settings


HELPER = "/usr/libexec/waydroid-desktop-helper"
PACKAGE = re.compile(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+")
# Seconds a restart waits for Android to stop before it starts it again.
RESTART_WAIT = 90
ROOTFS = "/var/lib/waydroid/rootfs"
# The installed image manifest, or the source tree's when run from a checkout.
RELEASES = (Path("/usr/share/waydroid-desktop/release.json"),
            Path(__file__).resolve().parents[2] / "data/release.json")


def release_summary():
    """The paired image release the installer installs, for the install page:
    its tag, description and the compressed image downloads."""
    for path in RELEASES:
        try:
            manifest = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        images = manifest.get("images", {})
        return {"release": str(manifest.get("release", "")),
                "description": str(manifest.get("description", "")),
                "page": str(manifest.get("page", "")),
                "downloads": [{"file": name + ".img.zst", "url": str(item.get("url", "")),
                               "size": item.get("size")} for name, item in sorted(images.items())]}
    return None


def rootfs_mounted():
    """Whether the container's root file system is still mounted."""
    mounts = Path("/proc/mounts").read_text(encoding="utf-8", errors="replace")
    return any(line.split()[1:2] == [ROOTFS] for line in mounts.splitlines())


class Service:
    def __init__(self, emit=lambda event: None):
        self.session = runtime.Session()
        self.emit = emit
        self.report = None
        self.history = deque(maxlen=400)

    def log(self, message, **extra):
        self.history.append(str(message))
        self.emit({"event": "progress", "message": str(message), **extra})

    def helper(self, operation, software=False, images=None):
        if operation not in ("install", "start-service") or type(software) is not bool:
            raise ValueError("无效的安装操作")
        if images is not None and (operation != "install" or not isinstance(images, str)
                                   or not os.path.isabs(images) or not os.path.isdir(images)):
            raise ValueError("请选择已下载镜像所在的文件夹")
        # pkexec clears the environment: Android's first boot gets this
        # session's language as an argument.
        language = installer.session_language(os.environ) if operation == "install" else None
        args = ["pkexec", HELPER, operation] + (["--software"] if software else []) + \
            (["--images", images] if images else []) + (["--locale", language] if language else [])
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
        try:
            zone = settings.follow_host_time_zone(bool(state.get("boot")))
            if zone:
                self.log("Android 时区跟随主机：" + zone)
        except Exception as exc:
            self.log("未能让 Android 时区跟随主机：" + str(exc)[:300])
        try:
            state["restart_pending"] = settings.restart_pending(state)
        except Exception:
            state["restart_pending"] = False
        try:
            # A saved device identity this Android start did not load.
            state["identity_pending"] = state.get("session") == "RUNNING" and \
                berberis.identity_status("")["pending"]
        except Exception:
            state["identity_pending"] = False
        state["initialized"] = doctor.is_initialized()
        return {"state": state, "report": self.report, "version": __version__,
                "release": release_summary(),
                "runtime_blockers": doctor.runtime_blockers(self.report)}

    def require_boot(self, paused=False):
        """Returns the status once Android has booted; with paused, also
        while Waydroid has frozen it (opening an application resumes it)."""
        state = runtime.status()
        if not state.get("boot") and not (paused and state.get("container") == "FROZEN"):
            raise RuntimeError("请先打开 Android 桌面，等待启动完成后重试")
        return state

    def app_command(self, args, timeout, refused=None):
        output = runtime.user_command(args, timeout=timeout)
        if output:
            self.log(output)
        # The image's WayDroidService declines some requests itself (removeApp:
        # a preinstalled app without update). The CLI then logs only "Failed
        # to uninstall package:", without a Binder exception code.
        if refused and "Failed to uninstall package:" in output and "Failed with code:" not in output:
            raise RuntimeError(refused)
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

    def prepare(self):
        """Checks the runtime and starts the container service if needed."""
        report = doctor.collect()
        failures = doctor.runtime_blockers(report)
        if failures:
            raise RuntimeError("无法启动：" + "；".join(c["detail"] for c in failures))
        code, _ = doctor.command(["systemctl", "is-active", "--quiet", "waydroid-container.service"])
        if code or any(c["id"] == "syscalls" and c["state"] == "fix" for c in report["checks"]):
            self.helper("start-service")

    def start(self, show_desktop=False):
        """Starts Android in the background; with show_desktop, also shows
        the full Android desktop in its own window."""
        self.prepare()
        self.session.start(show_desktop)

    def stop(self):
        self.session.stop()
        # The next start applies every saved setting.
        settings.clear_restart()

    def stopped(self):
        """Whether the session and the container have stopped and the
        container's root file system is unmounted, so that a start builds a
        new waydroid.prop and boots afresh."""
        current = runtime.status()
        return current["session"] != "RUNNING" and current["container"] == "STOPPED" and not rootfs_mounted()

    def restart(self):
        """Stops Android and starts it again, which applies the settings saved
        for the next start (the device identity, window and cursor settings)."""
        self.stop()
        for _ in range(RESTART_WAIT):
            if self.stopped():
                break
            time.sleep(1)
        else:
            raise RuntimeError("Android 停止超时，请稍后在工作台启动 Android")
        self.start()

    def open_app(self, package):
        """Opens an application in its own desktop window (in full-desktop
        mode, inside the Android desktop window), starting Android first if
        it is not running."""
        if runtime.status()["session"] != "RUNNING":
            self.prepare()
        self.session.open_app(package)

    def logs(self):
        parts = ["Waydroid Desktop " + __version__, "\n本次任务\n" + "\n".join(self.history)]
        for path in (Path("/var/lib/waydroid-desktop/install.jsonl"), self.session.log_dir / "session.log"):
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
        if method == "identity-status":
            # The saved device identity, from world-readable files: it can be
            # set before Android starts, without authorization to read it.
            if params:
                raise ValueError("无效操作")
            return berberis.identity_status("")
        if method == "berberis":
            self.require_boot()
            action = params.get("action")
            result = berberis.manage(action, {k: v for k, v in params.items() if k != "action"})
            self.log("翻译缓存：" + " ".join(berberis.ctl_words(action, {k: v for k, v in params.items() if k != "action"})))
            return result
        if method == "dexopt":
            self.require_boot()
            if set(params) != {"action"} or params["action"] not in ("start", "cancel"):
                raise ValueError("无效的预编译操作")
            result = berberis.compile_apps(params["action"])
            self.log("应用预编译（ART）：" + {"start": "开始", "cancel": "停止"}[params["action"]])
            return result
        if method == "identity":
            # Saved for the next Android start; Android need not run.
            if set(params) not in ({"values"}, {"values", "props"}):
                raise ValueError("无效的设备身份参数")
            result = berberis.set_identity(params["values"], params.get("props"))
            fields = [field for field, value in (result.get("identity") or {}).get("configured", {}).items() if value]
            self.log("设备身份：" + ("覆盖 " + "、".join(fields) if fields else "恢复镜像默认"))
            return result
        if method == "gpu-identity":
            # The device-wide GPU identity; apps read it when they start.
            self.require_boot()
            if set(params) != {"value"}:
                raise ValueError("无效的 GPU 标识参数")
            result = app_props.apply_global_gpu(params["value"])
            self.log(f"全局 GPU 标识：{result['value'] or '真实 GPU'}")
            return result
        if method == "app-setting":
            self.require_boot()
            if set(params) != {"package", "kind", "value"}:
                raise ValueError("无效的应用设置参数")
            result = app_props.apply(params["package"], params["kind"], params["value"])
            self.log(f"应用设置：{result['property']} = {result['value'] or '（默认）'}")
            return result
        if method == "save-settings":
            self.require_boot()
            return settings.apply(params)
        if method == "start":
            self.start()
        elif method == "desktop":
            self.start(show_desktop=True)
        elif method == "stop":
            self.stop()
        elif method == "restart":
            if params:
                raise ValueError("无效操作")
            self.restart()
        elif method == "install":
            software = params.get("software", False)
            if type(software) is not bool:
                raise ValueError("无效的软件渲染设置")
            # A folder with the downloaded images, chosen in the main process's
            # dialog (never a renderer-supplied path).
            self.helper("install", software, params.get("images"))
        elif method in ("launch", "remove"):
            state = self.require_boot(paused=method == "launch")
            package = params.get("package", "")
            if not isinstance(package, str) or not PACKAGE.fullmatch(package):
                raise ValueError("无效的 Android 包名")
            if method == "launch":
                # restart comes from the main process, which asks first while
                # saved window settings wait for the next Android start.
                restart = params.get("restart", False)
                if type(restart) is not bool or not set(params) <= {"package", "restart"}:
                    raise ValueError("无效的启动参数")
                if state.get("provisioned") is False:
                    raise RuntimeError("请先在 Android 桌面中完成开机向导，完成前 Android 不会打开应用")
                if restart:
                    self.log("重启 Android 以应用窗口设置")
                    if state.get("container") == "FROZEN":
                        runtime.unfreeze()
                    self.stop()
                self.open_app(package)
                return {"message": "已发送启动请求"}
            installed = {a["package"] for a in runtime.applications()}
            if package not in installed:
                raise ValueError("应用未安装或列表已改变，请刷新后重试")
            self.app_command(["app", "remove", package], timeout=120,
                             refused="Android 拒绝卸载这个应用：预装的系统应用不能卸载。")
            # Uninstalling is asynchronous; a large application's data (tens of
            # GB for some games) can take a while to delete.
            for attempt in range(60):
                if package not in {a["package"] for a in runtime.applications()}:
                    break
                time.sleep(1)
            else:
                raise RuntimeError("应用仍在列表中，卸载未完成。预装应用只会卸载它的更新；"
                                   "大型应用可能仍在删除数据，请稍后刷新列表确认。")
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
        # Android and its windows belong to the desktop session: they keep
        # running after this service ends.
        pass



if __name__ == "__main__":
    main()
