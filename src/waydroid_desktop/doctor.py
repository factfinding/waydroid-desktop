"""Read-only host checks. Missing userspace components are installer tasks."""

import fcntl
import ctypes
import gzip
import json
import os
from pathlib import Path
import platform
import resource
import shutil
import socket
import struct
import subprocess

from . import distributions


RUNTIME_PACKAGES = distributions.ADAPTERS["debian"].packages


def command(args, timeout=15):
    try:
        result = subprocess.run(args, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=timeout,
                                env={**os.environ, "LC_ALL": "C"})
        return result.returncode, result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, str(exc)


def os_release(path=Path("/etc/os-release")):
    result = {}
    for line in path.read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            result[key] = value.strip('"\'')
    return result


def kernel_config():
    for path in (Path("/proc/config.gz"), Path("/boot/config-" + platform.release())):
        try:
            content = gzip.decompress(path.read_bytes()).decode() if path.suffix == ".gz" else path.read_text()
            return dict(line.split("=", 1) for line in content.splitlines()
                        if line.startswith("CONFIG_") and "=" in line)
        except (OSError, ValueError):
            pass
    return {}


def binder_probe():
    """A missing device permission is not an absent kernel driver."""
    groups = (("binder", "anbox-binder"), ("hwbinder", "anbox-hwbinder"),
              ("vndbinder", "anbox-vndbinder"))
    result = []
    for names in groups:
        candidates = [Path(base) / name for base in ("/dev", "/dev/binderfs") for name in names]
        path = next((p for p in candidates if p.exists()), None)
        if path is None:
            result.append("missing")
            continue
        try:
            with path.open("rb", buffering=0) as device:
                version = bytearray(4)
                fcntl.ioctl(device.fileno(), 0xc0046209, version, True)
                result.append("ok" if struct.unpack("i", version)[0] == 8 else "protocol")
        except PermissionError:
            result.append("permission")
        except OSError:
            result.append("error")
    return result


def wayland_socket_alive(path):
    """Whether a compositor accepts connections on the Wayland socket `path`.
    A compositor that died leaves its socket file behind."""
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(1)
            client.connect(str(path))
        return True
    except OSError:
        return False


def wayland_available():
    display = os.environ.get("WAYLAND_DISPLAY", "")
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if not display or not runtime:
        return False
    return wayland_socket_alive(Path(display) if display.startswith("/") else Path(runtime) / display)


def android_syscalls():
    """The shipped Bionic uses legacy stat syscalls omitted by some LA64 kernels.

    Numbers are the LoongArch asm-generic ABI; never execute them on another ISA.
    Probe directly, because host glibc can hide absence through statx fallbacks.
    """
    if platform.machine() != "loongarch64":
        return {}
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long
    buf = ctypes.create_string_buffer(1024)
    limits = (ctypes.c_ulong * 2)(*resource.getrlimit(resource.RLIMIT_NOFILE))
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    result = {}
    try:
        calls = (("newfstatat", 79, (ctypes.c_long(-100), b"/", buf, ctypes.c_long(0))),
                 ("fstat", 80, (ctypes.c_long(fd), buf)),
                 ("getrlimit", 163, (ctypes.c_long(resource.RLIMIT_NOFILE), limits)),
                 ("setrlimit", 164, (ctypes.c_long(resource.RLIMIT_NOFILE), limits)))
        for name, number, args in calls:
            ctypes.set_errno(0)
            code = libc.syscall(ctypes.c_long(number), *args)
            result[name] = 0 if code == 0 else ctypes.get_errno()
    finally:
        os.close(fd)
    return result


def assess(facts):
    checks = []

    def add(key, title, state, detail):
        checks.append(dict(id=key, title=title, state=state, detail=detail))

    add("arch", "处理器架构", "ok" if facts["arch"] == "loongarch64" else "blocked", facts["arch"])
    adapter = distributions.for_system(facts["distro"])
    supported = adapter is not None
    add("distro", "发行版", "ok" if supported else "blocked",
        facts["distro"].get("PRETTY_NAME", "未知") + ("" if supported else "；目前开放 Debian 和 AOSC OS 安装适配"))
    kernel_hint = ("请在启动菜单选择 AOSC 的 4k 内核（如 *-aosc-main-4k）" if adapter and adapter.id == "aosc"
                   else "请自行切换兼容内核")
    add("pages", "内核页面大小", "ok" if facts["pages"] == 4096 else "blocked",
        f'{facts["pages"]} 字节；' + ("满足 4 KiB 要求" if facts["pages"] == 4096 else
                                    "多数 ARM64 应用和预编译翻译需要 4 KiB 页面，" + kernel_hint))
    syscalls = facts.get("syscalls", {})
    missing_calls = [f"{name}：{os.strerror(error)}" for name, error in syscalls.items() if error]
    legacy_module = facts["config"].get("CONFIG_LOONGARCH_OW_SYSCALL") == "m"
    syscall_state = "unknown" if not syscalls else "fix" if missing_calls and legacy_module else "blocked" if missing_calls else "ok"
    syscall_detail = "仅在 LoongArch64 上执行检查" if not syscalls else "；".join(missing_calls) + "。需切换支持这些调用的内核。" if missing_calls else "stat / rlimit 兼容调用实际检查通过"
    if missing_calls and legacy_module:
        syscall_detail = "内核提供 la_ow_syscall 兼容模块；安装或启动时自动加载并复核"
    add("syscalls", "Android 镜像所需系统调用", syscall_state, syscall_detail)
    config = facts["config"]
    probes = facts["binder"]
    if all(p == "ok" for p in probes):
        state, detail = "ok", "三个 Binder 设备的协议检查通过（版本 8）"
    elif "error" in probes or "protocol" in probes:
        state, detail = "blocked", "Binder 设备 ioctl 失败，请检查内核和设备节点"
    elif all(p in ("ok", "permission") for p in probes):
        state, detail = "fix", "Binder 设备存在；安装时以管理员权限复核"
    elif config.get("CONFIG_ANDROID_BINDER_IPC") in ("y", "m"):
        state, detail = "fix", "内核支持 Binder；安装时加载驱动并准备设备节点"
    else:
        state = "blocked" if config else "unknown"
        detail = "未检测到 Binder 支持；需要 CONFIG_ANDROID_BINDER_IPC，静态节点或 binderfs 均可"
    add("binder", "Binder 通信", state, detail)
    required = ("CONFIG_NAMESPACES", "CONFIG_PID_NS", "CONFIG_NET_NS", "CONFIG_IPC_NS",
                "CONFIG_UTS_NS", "CONFIG_CGROUPS", "CONFIG_SECCOMP", "CONFIG_SECCOMP_FILTER")
    missing = [name for name in required if config.get(name) != "y"]
    add("container", "容器内核能力", "unknown" if not config else "blocked" if missing else "ok",
        "无法读取内核配置；安装时复核" if not config else "缺少：" + ", ".join(missing) if missing else "命名空间、cgroups、seccomp filter 已启用")
    add("systemd", "系统服务", "ok" if facts["systemd"] else "blocked", "systemd 正在运行" if facts["systemd"] else "需要正在运行的 systemd")
    add("storage", "可用磁盘空间", "ok" if facts["free"] >= 8 * 1024**3 else "blocked",
        f'{facts["free"] / 1024**3:.1f} GiB 可用；首次安装至少需要 8 GiB')
    if facts["wayland"]:
        graphics = "当前 Wayland 显示可连接；应用作为桌面窗口打开"
    elif facts.get("x11"):
        session_hint = ("AOSC 可安装 plasma-workspace-wayland-session，注销后在登录界面选择 Plasma (Wayland)"
                        if adapter and adapter.id == "aosc" else "注销后在登录界面选择 Wayland 会话")
        graphics = ("当前为 X11 会话：Android 显示在一个 1280×800 的兼容窗口中（嵌套 Weston，软件合成），"
                    "应用不能作为独立的桌面窗口打开。建议改用 Wayland 会话：" + session_hint)
    else:
        graphics = "未检测到图形会话；请从 Wayland 或 X11 桌面打开本程序"
    add("graphics", "图形会话", "ok" if facts["wayland"] else "fix", graphics)
    # An unpatched distribution Waydroid exists (AOSC's repository package), so
    # finding the command is not enough: it must know the loongarch64 host.
    loongarch = facts.get("waydroid_loongarch", True)
    if facts["waydroid"] and loongarch:
        runtime_state, runtime_detail = "ok", "已找到支持 LoongArch64 的 Waydroid；现有 Android 数据保留"
    elif facts["waydroid"]:
        runtime_state, runtime_detail = "fix", "已安装的 Waydroid 不支持 LoongArch64 宿主；安装时换成适配版"
    else:
        runtime_state, runtime_detail = "fix", "安装适配版 Waydroid、LXC、网络和图形依赖"
    add("runtime", "运行组件", runtime_state, runtime_detail)
    return checks


def waydroid_supports_loongarch(path=Path("/usr/lib/waydroid/tools/helpers/arch.py")):
    try:
        return "loongarch64" in path.read_text()
    except OSError:
        return False


def collect():
    distro = os_release()
    facts = dict(arch=platform.machine(), distro=distro, pages=os.sysconf("SC_PAGE_SIZE"),
                 syscalls=android_syscalls(),
                 config=kernel_config(), binder=binder_probe(), systemd=Path("/run/systemd/system").exists(),
                 free=shutil.disk_usage("/var").free, wayland=wayland_available(),
                 x11=bool(os.environ.get("DISPLAY")),
                 waydroid=bool(shutil.which("waydroid")),
                 waydroid_loongarch=waydroid_supports_loongarch())
    return dict(kernel=platform.release(), distro=distro, checks=assess(facts),
                initialized=is_initialized())


def is_initialized():
    receipt = Path("/var/lib/waydroid-desktop/receipt.json")
    try:
        if receipt.exists() and json.loads(receipt.read_text()).get("phase") != "ready":
            return False
    except (OSError, ValueError):
        return False
    return all(Path(path).exists() for path in (
        "/var/lib/waydroid/waydroid.cfg", "/var/lib/waydroid/rootfs", "/var/lib/waydroid/lxc/waydroid/config"))


def check_for_install(report):
    failures = [c for c in report["checks"] if c["state"] in ("blocked", "unknown")]
    if failures:
        raise RuntimeError("环境检查未通过：" + "；".join(c["title"] + "：" + c["detail"] for c in failures))


def runtime_blockers(report):
    required = {"arch", "pages", "syscalls", "binder", "container", "systemd"}
    return [c for c in report["checks"] if c["id"] in required and c["state"] in ("blocked", "unknown")]


def main():
    print(json.dumps(collect(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
