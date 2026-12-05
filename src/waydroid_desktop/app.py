"""GTK stays unprivileged; blocking work lives outside the GTK main loop."""

import json
import os
from pathlib import Path
import subprocess
import threading

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Gdk

from . import doctor, installer, runtime


HELPER = "/usr/libexec/waydroid-desktop-helper"


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Waydroid Desktop", default_width=1040, default_height=760)
        self.busy = False
        self.refreshing = False
        self.ready = False
        self.runtime_failures = []
        self.session = runtime.Session()
        self.status_data = {}
        self.syncing_switch = False
        self.connect("close-request", self.close_requested)
        self.toast = Adw.ToastOverlay()
        self.set_content(self.toast)
        shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.toast.set_child(shell)
        header = Adw.HeaderBar()
        header.set_title_widget(Adw.WindowTitle(title="Waydroid Desktop", subtitle="LoongArch64 · 开发预览 0.1"))
        refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="重新检测环境")
        refresh.connect("clicked", lambda _: self.refresh(True))
        header.pack_end(refresh)
        shell.append(header)
        body = Gtk.Box()
        body.set_vexpand(True)
        shell.append(body)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_hexpand(True)
        sidebar = Gtk.StackSidebar(stack=self.stack)
        sidebar.set_size_request(170, -1)
        sidebar.add_css_class("navigation-sidebar")
        body.append(sidebar)
        body.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        body.append(self.stack)
        self.build_home()
        self.build_install()
        self.build_apps()
        self.build_logs()
        self.refresh(True)
        GLib.timeout_add_seconds(8, self.tick)

    def page(self, name, title):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22,
                      margin_top=28, margin_bottom=28, margin_start=30, margin_end=30)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=box)
        self.stack.add_titled(scroller, name, title)
        return box

    def label(self, text, css=None):
        label = Gtk.Label(label=text, xalign=0, wrap=True)
        if css:
            label.add_css_class(css)
        return label

    def button(self, title, callback, suggested=False):
        button = Gtk.Button(label=title)
        if suggested:
            button.add_css_class("suggested-action")
        button.connect("clicked", callback)
        return button

    def build_home(self):
        box = self.page("home", "概览")
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        hero.add_css_class("hero")
        hero.append(self.label("在 Linux 上运行 Android", "title-1"))
        hero.append(self.label("从环境检查到应用启动，在这里完成。", "dim-label"))
        self.status_label = self.label("正在读取运行状态…", "title-2")
        hero.append(self.status_label)
        self.state_detail = self.label("首次使用请先完成安装。")
        hero.append(self.state_detail)
        actions = Gtk.Box(spacing=10)
        self.start_button = self.button("启动 Android", lambda _: self.start(), True)
        self.stop_button = self.button("停止", lambda _: self.run_job("停止会话", self.session.stop))
        actions.append(self.start_button)
        actions.append(self.stop_button)
        actions.append(self.button("安装与检查", lambda _: self.stack.set_visible_child_name("install")))
        hero.append(actions)
        box.append(hero)
        info = Adw.PreferencesGroup(title="运行环境")
        self.kernel_row = Adw.ActionRow(title="内核", subtitle="正在检测…")
        self.system_row = Adw.ActionRow(title="系统", subtitle="正在检测…")
        self.runtime_row = Adw.ActionRow(title="Android 状态", subtitle="正在检测…")
        for row in (self.system_row, self.kernel_row, self.runtime_row):
            row.set_subtitle_selectable(True)
            info.add(row)
        box.append(info)
        group = Adw.PreferencesGroup(title="窗口模式", description="Android 启动完成后可切换；打开应用时使用此设置。")
        row = Adw.ActionRow(title="独立应用窗口", subtitle="Seamless mode · 让 Android 应用显示为桌面窗口")
        self.seamless = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.seamless.connect("state-set", self.toggle_seamless)
        row.add_suffix(self.seamless)
        group.add(row)
        box.append(group)

    def build_install(self):
        box = self.page("install", "安装与环境")
        box.append(self.label("准备你的 Android 环境", "title-1"))
        box.append(self.label("内核不符合要求时会说明原因；其余运行依赖由安装程序配置。已有安装不会被覆盖。", "dim-label"))
        self.check_group = Adw.PreferencesGroup(title="环境检查")
        self.check_rows = []
        box.append(self.check_group)
        release = Adw.PreferencesGroup(title="安装内容")
        from .bridge import release_summary
        paired = release_summary() or {}
        download = sum(item.get("size") or 0 for item in paired.get("downloads", []))
        release.add(Adw.ActionRow(title="LineageOS 23.2 / Android 16",
                                  subtitle=f"{paired.get('release', '')} · {paired.get('description', '')}"))
        release.add(Adw.ActionRow(title="适配版 Waydroid + 系统依赖",
                                  subtitle=f"LXC / seccomp、网络组件、Mesa 与 Weston；压缩镜像约 {download / 1024**3:.2f} GiB"))
        row = Adw.ActionRow(title="软件渲染", subtitle="适用于没有 3D 加速的测试虚拟机；运行速度较慢。仅首次安装生效。")
        self.software = Gtk.Switch(valign=Gtk.Align.CENTER)
        row.add_suffix(self.software)
        release.add(row)
        box.append(release)
        self.install_button = self.button("安装 Android 环境", self.install_clicked, True)
        self.install_button.set_halign(Gtk.Align.START)
        self.install_button.set_sensitive(False)
        box.append(self.install_button)
        self.progress = Gtk.ProgressBar(show_text=True, text="等待环境检查")
        box.append(self.progress)
        box.append(self.label("安装时会请求管理员授权。镜像经过 SHA-256 校验；下载中断可重试。日志保留在本机。", "dim-label"))

    def build_apps(self):
        box = self.page("apps", "Android 应用")
        box.append(self.label("你的应用", "title-1"))
        box.append(self.label("启动 Android 后刷新列表，点击应用即可打开。", "dim-label"))
        controls = Gtk.Box(spacing=10)
        self.apps_button = self.button("刷新应用列表", lambda _: self.load_apps())
        controls.append(self.apps_button)
        box.append(controls)
        self.app_group = Adw.PreferencesGroup()
        self.app_rows = []
        box.append(self.app_group)

    def build_logs(self):
        box = self.page("logs", "任务日志")
        box.append(self.label("安装与运行日志", "title-1"))
        box.append(self.label("安装：/var/lib/waydroid-desktop/install.jsonl\n会话：~/.local/state/waydroid-desktop/session.log", "dim-label"))
        controls = Gtk.Box(spacing=10)
        controls.append(self.button("读取已保存日志", lambda _: self.read_logs()))
        controls.append(self.button("复制日志", lambda _: self.copy_logs()))
        box.append(controls)
        self.log_view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                                     wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=12, bottom_margin=12,
                                     left_margin=12, right_margin=12)
        self.log_view.set_size_request(-1, 380)
        scroll = Gtk.ScrolledWindow(child=self.log_view, vexpand=True)
        box.append(scroll)

    def add_log(self, text):
        buf = self.log_view.get_buffer()
        buf.insert(buf.get_end_iter(), text + "\n")
        if buf.get_line_count() > 600:
            _, end = buf.get_iter_at_line(buf.get_line_count() - 600)
            buf.delete(buf.get_start_iter(), end)

    def copy_logs(self):
        buf = self.log_view.get_buffer()
        self.get_clipboard().set(buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False))
        self.toast.add_toast(Adw.Toast(title="日志已复制"))

    def read_logs(self):
        for path in (Path("/var/lib/waydroid-desktop/install.jsonl"), self.session.log_dir / "session.log"):
            try:
                # Read only the tail of potentially long logs.
                with path.open("rb") as stream:
                    stream.seek(max(0, path.stat().st_size - 40000))
                    self.add_log(stream.read().decode(errors="replace"))
            except OSError as exc:
                self.add_log(str(exc))

    def close_requested(self, *_):
        if self.busy:
            self.toast.add_toast(Adw.Toast(title="任务正在运行，请等待任务完成后关闭"))
        return self.busy

    def run_job(self, title, worker, completed=None):
        if self.busy:
            return
        self.busy = True
        self.update_actions()
        self.add_log(title)

        def work():
            error = None
            result = None
            try:
                result = worker()
            except Exception as exc:
                error = str(exc)
            GLib.idle_add(finish, result, error)

        def finish(result, error):
            self.busy = False
            if error:
                self.add_log("失败：" + error)
                self.progress.set_text("任务失败，请查看日志")
                self.toast.add_toast(Adw.Toast(title=error[:150], timeout=8))
                self.stack.set_visible_child_name("logs")
            else:
                self.add_log(title + "：完成")
                if completed:
                    completed(result)
            self.refresh(True)
            self.update_actions()
            return False

        threading.Thread(target=work, daemon=True).start()

    def helper(self, operation, software=False):
        language = installer.session_language(os.environ) if operation == "install" else None
        args = ["pkexec", HELPER, operation] + (["--software"] if software else []) + \
            (["--locale", language] if language else [])
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as process:
            for line in process.stdout:
                try:
                    event = json.loads(line)
                    GLib.idle_add(self.handle_event, event)
                except json.JSONDecodeError:
                    GLib.idle_add(self.add_log, line.rstrip())
            code = process.wait()
        if code:
            raise RuntimeError("管理员授权已取消或任务失败（退出码 %d），详细原因见日志" % code)

    def handle_event(self, event):
        self.add_log(event.get("message", ""))
        if "progress" in event:
            self.progress.set_fraction(event["progress"])
            self.progress.set_text(event["message"])
        return False

    def install_clicked(self, _):
        software = self.software.get_active()
        self.progress.set_fraction(0)
        self.progress.set_text("等待管理员授权…")
        self.run_job("安装 Android 环境", lambda: self.helper("install", software))

    def start(self):
        def worker():
            code, _ = doctor.command(["systemctl", "is-active", "--quiet", "waydroid-container.service"])
            report = doctor.collect()
            prepare = any(item["id"] == "syscalls" and item["state"] == "fix" for item in report["checks"])
            if code or prepare:
                self.helper("start-service")
            self.session.start(show_desktop=True)
        self.run_job("启动 Android", worker)

    def toggle_seamless(self, switch, enabled):
        if self.syncing_switch:
            return False
        if self.busy or not self.status_data.get("boot"):
            return True
        self.run_job("设置窗口模式", lambda: self.session.set_seamless(enabled),
                     lambda _: self.set_seamless_state(enabled))
        return True

    def set_seamless_state(self, enabled):
        self.syncing_switch = True
        self.seamless.set_state(enabled)
        self.syncing_switch = False

    def load_apps(self):
        def display(apps):
            for row in self.app_rows:
                self.app_group.remove(row)
            self.app_rows = []
            for app in apps:
                package = app["package"]
                row = Adw.ActionRow(title=app.get("name", package), subtitle=package)
                row.set_use_markup(False)
                button = self.button("打开", lambda _, p=package: self.run_job("打开应用", lambda: self.session.launch(p)))
                button.set_valign(Gtk.Align.CENTER)
                row.add_suffix(button)
                self.app_group.add(row)
                self.app_rows.append(row)
        self.run_job("读取应用列表", runtime.applications, display)

    def update_actions(self):
        idle = not self.busy
        self.install_button.set_sensitive(idle and self.ready)
        self.software.set_sensitive(idle and self.ready)
        self.start_button.set_sensitive(idle and self.status_data.get("initialized", False) and not self.runtime_failures)
        self.stop_button.set_sensitive(idle and self.status_data.get("session") == "RUNNING")
        self.apps_button.set_sensitive(idle and self.status_data.get("boot", False))
        self.seamless.set_sensitive(idle and self.status_data.get("boot", False))

    def refresh(self, full=False):
        if self.refreshing or self.busy:
            return
        self.refreshing = True

        def work():
            try:
                report = doctor.collect() if full else None
                state = runtime.status()
                state["initialized"] = doctor.is_initialized()
                if state["boot"]:
                    state["seamless"] = runtime.user_command(["prop", "get", "persist.waydroid.multi_windows"]) == "true"
                GLib.idle_add(self.render, report, state)
            except Exception as exc:
                GLib.idle_add(self.refresh_error, str(exc))
        threading.Thread(target=work, daemon=True).start()

    def refresh_error(self, message):
        self.refreshing = False
        self.add_log(message)
        return False

    def render(self, report, state):
        self.refreshing = False
        self.status_data = state
        if report:
            self.runtime_failures = doctor.runtime_blockers(report)
            self.system_row.set_subtitle(report["distro"].get("PRETTY_NAME", "未知"))
            self.kernel_row.set_subtitle(report["kernel"])
            for row in self.check_rows:
                self.check_group.remove(row)
            self.check_rows = []
            names = {"ok": "通过", "fix": "自动处理", "blocked": "需处理", "unknown": "待确认"}
            for item in report["checks"]:
                row = Adw.ActionRow(title=item["title"], subtitle=item["detail"])
                row.set_subtitle_lines(3)
                badge = Gtk.Label(label=names[item["state"]], margin_start=12)
                badge.add_css_class("success" if item["state"] == "ok" else "warning" if item["state"] == "fix" else "error")
                row.add_suffix(badge)
                self.check_group.add(row)
                self.check_rows.append(row)
            self.ready = not any(c["state"] == "blocked" for c in report["checks"]) and not report["initialized"]
            if not self.busy:
                pending = any(c["state"] == "unknown" for c in report["checks"])
                message = "环境满足安装要求" if self.ready else "请先处理未通过的环境检查"
                if self.ready and pending:
                    message = "安装时将以管理员权限复核内核配置"
                if report["initialized"]:
                    message = "已安装，可从概览启动"
                self.progress.set_text(message)
        if state["container"] == "FROZEN":
            title = "Android 已暂停"
        elif state["boot"]:
            title = "Android 已就绪"
        elif state["session"] == "RUNNING":
            title = "Android 正在启动…" if state["container"] == "RUNNING" else "会话运行中，容器尚未就绪"
        elif state["session"] == "STOPPED":
            title = "Android 已停止"
        elif state["session"] == "NOT_INSTALLED":
            title = "尚未安装 Android"
        elif state["session"] == "NOT_INITIALIZED":
            title = "等待完成 Android 安装"
        else:
            title = "无法确认 Android 状态"
        self.status_label.set_text(title)
        names = {"RUNNING": "运行中", "STOPPED": "已停止", "FROZEN": "已暂停", "UNKNOWN": "未确认", "NOT_INSTALLED": "未安装", "NOT_INITIALIZED": "未初始化"}
        detail = f'会话：{names.get(state["session"], state["session"])}   ·   容器：{names.get(state["container"], state["container"])}   ·   IP：{state["ip"]}'
        self.state_detail.set_text(detail)
        if self.runtime_failures:
            self.status_label.set_text("当前环境不满足 Android 运行要求")
            self.state_detail.set_text("请到“安装与环境”查看：" + "、".join(item["title"] for item in self.runtime_failures))
        self.runtime_row.set_subtitle("启动完成" if state["boot"] else "等待 Android 系统启动完成")
        if state["container"] == "FROZEN":
            self.runtime_row.set_subtitle("没有打开的 Android 窗口时会自动暂停；打开应用或 Android 桌面后恢复运行")
        elif state.get("provisioned") is False:
            self.runtime_row.set_subtitle("请先在 Android 桌面中完成开机向导，完成前 Android 不会打开应用")
        if "seamless" in state:
            self.set_seamless_state(state["seamless"])
        self.update_actions()
        return False

    def tick(self):
        self.refresh()
        return True


class Application(Adw.Application):
    def __init__(self):
        super().__init__(application_id="io.github.factfinding.WaydroidDesktop", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self):
        if not self.get_active_window():
            css = Gtk.CssProvider()
            css.load_from_data(b".hero { padding: 24px; border-radius: 16px; background: alpha(@accent_bg_color, 0.09); } .hero button { padding: 10px 18px; }")
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            Window(self)
        self.get_active_window().present()


def main():
    if os.geteuid() == 0:
        raise SystemExit("请以普通桌面用户运行 Waydroid Desktop，不要使用 sudo")
    return Application().run([])
