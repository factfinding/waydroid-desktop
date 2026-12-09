"""Fixed privileged operations; no caller-controlled commands, paths or URLs."""

import configparser
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time
from urllib.parse import urlparse

from . import doctor, distributions


DATA = Path("/usr/share/waydroid-desktop")
CACHE = Path("/var/cache/waydroid-desktop")
STATE = Path("/var/lib/waydroid-desktop")
IMAGES = Path("/etc/waydroid-extra/images")
CONFIG = Path("/var/lib/waydroid/waydroid.cfg")
USER_DATA = Path("/var/lib/waydroid/data")
MODULES = Path("/etc/modules-load.d/waydroid-desktop.conf")
LOCALE_FILES = (Path("/etc/locale.conf"), Path("/etc/default/locale"))
LOCALTIME = Path("/etc/localtime")
TIMEZONE_FILE = Path("/etc/timezone")
LANGUAGE_TAG = re.compile(r"[a-z]{2,3}(?:-[A-Z]{2})?")
TIME_ZONE = re.compile(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*")
# While set, the image keeps Android's time zone at this one (empty: Android's
# own setting).
HOST_TIME_ZONE = "persist.waydroid.host_timezone"


def trusted_path(path):
    """Reject writable/symlinked code, metadata and caches at the root boundary."""
    path = Path(path)
    for part in (path, *path.parents):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise RuntimeError(f"路径必须由 root 拥有且不可被其他用户改写：{part}")
    return path


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_manifest(manifest):
    if manifest.get("schema") != 1 or manifest.get("arch") != "loongarch64":
        raise ValueError("不支持的镜像清单格式或架构")
    if set(manifest.get("images", {})) != {"system", "vendor"}:
        raise ValueError("必须提供配套 system/vendor 镜像")
    for item in manifest["images"].values():
        if urlparse(item.get("url", "")).scheme != "https":
            raise ValueError("镜像下载必须使用 HTTPS")
        for key in ("sha256", "image_sha256"):
            if not re.fullmatch(r"[0-9a-f]{64}", item.get(key, "")):
                raise ValueError("无效的镜像 SHA-256")
        if not isinstance(item.get("size"), int) or not 0 < item["size"] <= 8 * 1024**3:
            raise ValueError("无效的压缩镜像大小")
    drivers = manifest.get("gpu_drivers", list(IMAGE_GPU_DRIVERS))
    if not isinstance(drivers, list) or not all(
            isinstance(driver, str) and KERNEL_DRIVER.fullmatch(driver) for driver in drivers):
        raise ValueError("无效的镜像 GPU 驱动列表")
    return manifest


def image_gpu_drivers(manifest):
    """The kernel drivers of the GPUs that the manifest's image pair drives."""
    return tuple(manifest.get("gpu_drivers", IMAGE_GPU_DRIVERS))


def emit(event, message, **fields):
    record = dict(event=event, message=message, time=time.strftime("%Y-%m-%d %H:%M:%S"), **fields)
    print(json.dumps(record, ensure_ascii=False), flush=True)
    if STATE.is_dir():
        with (STATE / "install.jsonl").open("a") as log:
            log.write(json.dumps(record, ensure_ascii=False) + "\n")


def run(args):
    emit("log", "执行：" + " ".join(map(str, args)))
    # Never inherit proxy, Python, package-manager or loader overrides from a GUI caller.
    env = dict(PATH="/usr/sbin:/usr/bin:/sbin:/bin", HOME="/root", LANG="C.UTF-8",
               LC_ALL="C.UTF-8", DEBIAN_FRONTEND="noninteractive")
    with subprocess.Popen(list(map(str, args)), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, env=env) as process:
        for line in process.stdout:
            emit("log", line.rstrip())
        code = process.wait()
    if code:
        raise RuntimeError(f"命令退出码 {code}：{args[0]}；请查看安装日志后重试")


def atomic_json(path, content):
    temp = path.with_suffix(".tmp")
    with temp.open("w") as stream:
        json.dump(content, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)


def import_local(name, item, directory):
    """Copies <directory>/<name>.img.zst, downloaded by the user in any way,
    into the cache through one descriptor and hashes what it copies: only a
    copy with the release's size and SHA-256 is used, so the source may be in
    a directory the user controls."""
    target = CACHE / (name + ".img.zst")
    part = target.with_suffix(".part")
    source = Path(directory) / (name + ".img.zst")
    try:
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except OSError as exc:
        raise RuntimeError(f"所选文件夹里没有可读的 {source.name}：{exc.strerror}") from None
    hasher = hashlib.sha256()
    copied = 0
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise RuntimeError(f"{source} 不是普通文件")
        if info.st_size != item["size"]:
            raise RuntimeError(f"{source.name} 的大小是 {info.st_size} 字节，本版本应为 {item['size']} 字节；"
                               "请确认下载完整且版本一致")
        with os.fdopen(os.dup(fd), "rb") as stream, part.open("wb") as out:
            while chunk := stream.read(4 * 1024 * 1024):
                copied += len(chunk)
                if copied > item["size"]:
                    raise RuntimeError(f"{source.name} 在复制时被改动")
                hasher.update(chunk)
                out.write(chunk)
                if copied % (256 * 1024 * 1024) < len(chunk):
                    base = 0.35 if name == "system" else 0.55
                    emit("step", f"正在导入 {name}：{copied / 1024**2:.0f} / {item['size'] / 1024**2:.0f} MiB",
                         progress=base + 0.15 * copied / item["size"])
            out.flush()
            os.fsync(out.fileno())
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    finally:
        os.close(fd)
    if copied != item["size"] or hasher.hexdigest() != item["sha256"]:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{source.name} 校验失败：它不是本版本的镜像，或下载不完整")
    part.chmod(0o644)
    part.replace(target)
    emit("log", f"已导入并校验本地 {name} 镜像")
    return target


def fetch(name, item, local=None):
    target = CACHE / (name + ".img.zst")
    if target.exists() and target.stat().st_size == item["size"] and digest(target) == item["sha256"]:
        emit("log", f"复用已校验的 {name} 下载缓存")
        return target
    if local is not None:
        return import_local(name, item, local)
    part = target.with_suffix(".part")
    if part.exists() and part.stat().st_size == item["size"]:
        if digest(part) == item["sha256"]:
            part.replace(target)
            return target
        part.unlink()
    if part.exists() and part.stat().st_size > item["size"]:
        part.unlink()
    # No limit on the total time: a slow but moving download (GitHub can serve
    # tens of KB/s) finishes; one below 1 KiB/s for two minutes fails, resumable.
    args = ["/usr/bin/curl", "--fail", "--location", "--proto", "=https", "--proto-redir", "=https",
            "--connect-timeout", "30", "--retry", "3",
            "--speed-limit", "1024", "--speed-time", "120", "--silent", "--show-error",
            "--max-filesize", str(item["size"]), "--continue-at", "-", "--output", str(part), item["url"]]
    with tempfile.TemporaryFile() as errors:
        with subprocess.Popen(args, stdout=errors, stderr=errors) as process:
            try:
                while True:
                    try:
                        code = process.wait(timeout=5)
                        break
                    except subprocess.TimeoutExpired:
                        size = part.stat().st_size if part.exists() else 0
                        base = 0.35 if name == "system" else 0.55
                        emit("step", f"正在下载 {name}：{size / 1024**2:.0f} / {item['size'] / 1024**2:.0f} MiB",
                             progress=base + 0.15 * min(size / item["size"], 1))
            except BaseException:
                process.terminate()
                process.wait()
                raise
        if code:
            errors.seek(0)
            raise RuntimeError("镜像下载失败，缓存已保留，可重试；也可以先用其他方式下载，再在安装页选择"
                               "“使用已下载的镜像”：" + errors.read(2000).decode(errors="replace"))
    if part.stat().st_size != item["size"] or digest(part) != item["sha256"]:
        part.unlink()
        raise RuntimeError(f"{name} 下载校验失败；未写入镜像，下次安装将重新下载")
    part.replace(target)
    return target


def unpack(source, destination, expected):
    hasher = hashlib.sha256()
    total = 0
    with destination.open("xb") as out:
        with subprocess.Popen(["/usr/bin/zstd", "-dq", "--stdout", str(source)], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as process:
            try:
                while chunk := process.stdout.read(1024 * 1024):
                    total += len(chunk)
                    if total > 8 * 1024**3:
                        raise RuntimeError("解压镜像超过 8 GiB 限制")
                    out.write(chunk)
                    hasher.update(chunk)
                code = process.wait()
            except BaseException:
                process.kill()
                process.wait()
                raise
        out.flush()
        os.fsync(out.fileno())
    if code or hasher.hexdigest() != expected:
        raise RuntimeError(f"{destination.name} 解压校验失败；未替换现有镜像")
    destination.chmod(0o644)


def publish_images(manifest, local=None):
    """Validate BOTH images before a directory rename; never overwrite user images.
    With `local`, a directory holding the release's .img.zst files is used
    instead of downloading."""
    if IMAGES.exists():
        if all((IMAGES / (name + ".img")).is_file() and
               digest(IMAGES / (name + ".img")) == item["image_sha256"]
               for name, item in manifest["images"].items()):
            emit("log", "已有镜像与本次版本一致，复用镜像")
            return
        raise RuntimeError(f"{IMAGES} 已存在其他镜像；初版不执行覆盖升级，请保留并手动备份")
    IMAGES.parent.mkdir(parents=True, exist_ok=True)
    trusted_path(IMAGES.parent)
    with tempfile.TemporaryDirectory(prefix=".desktop-install-", dir=IMAGES.parent) as temp:
        stage = Path(temp) / "images"
        stage.mkdir(mode=0o755)
        for index, (name, item) in enumerate(manifest["images"].items()):
            emit("step", f"{'导入' if local else '下载'}并校验 {name} 镜像", progress=0.35 + index * 0.2)
            source = fetch(name, item, local)
            emit("log", f"解压并校验 {name} 原始镜像")
            unpack(source, stage / (name + ".img"), item["image_sha256"])
        stage.rename(IMAGES)


def prepare_syscalls(report):
    check = next((item for item in report["checks"] if item["id"] == "syscalls"), None)
    if check and check["state"] == "fix":
        emit("step", "加载内核提供的 LoongArch 系统调用兼容模块", progress=0.05)
        run(["modprobe", "la_ow_syscall"])
        result = doctor.android_syscalls()
        if not result or any(result.values()):
            raise RuntimeError("兼容模块加载后系统调用仍不可用，请检查内核")
        MODULES.parent.mkdir(parents=True, exist_ok=True)
        trusted_path(MODULES.parent)
        if not MODULES.exists():
            MODULES.write_text("# Required by the bundled LoongArch64 Android image.\nla_ow_syscall\n")


def language_tag(name):
    """The Android language tag of a host locale name (zh_CN.UTF-8 ->
    zh-CN), or None for C, POSIX and anything that is not a language."""
    match = re.fullmatch(r"([a-z]{2,3})(?:_([A-Z]{2}))?(?:\.[A-Za-z0-9-]+)?(?:@[A-Za-z0-9]+)?",
                         name or "")
    if not match:
        return None
    return match[1] + ("-" + match[2] if match[2] else "")


def session_language(environ):
    """The language a desktop session shows its messages in, as an Android
    tag: the first entry of LANGUAGE, else LC_ALL, LC_MESSAGES or LANG."""
    names = (environ.get("LANGUAGE", "").split(":")[0], environ.get("LC_ALL"),
             environ.get("LC_MESSAGES"), environ.get("LANG"))
    return next((tag for tag in map(language_tag, names) if tag), None)


def system_language():
    """The system locale's language (LANG in locale.conf or
    /etc/default/locale), for an install started without the session's."""
    for path in LOCALE_FILES:
        try:
            lines = path.read_text().splitlines()
        except OSError:
            continue
        for line in lines:
            key, _, value = line.strip().partition("=")
            if key == "LANG":
                return language_tag(value.strip().strip("\"'"))
    return None


def host_time_zone():
    """The host's IANA time zone: where /etc/localtime points below
    zoneinfo/, else /etc/timezone; None if neither names a zone."""
    try:
        target = os.readlink(LOCALTIME)
    except OSError:
        target = ""
    zone = target.split("zoneinfo/", 1)[1] if "zoneinfo/" in target else ""
    for prefix in ("posix/", "right/"):
        zone = zone.removeprefix(prefix)
    if not zone:
        try:
            zone = TIMEZONE_FILE.read_text().strip()
        except OSError:
            zone = ""
    return zone if TIME_ZONE.fullmatch(zone) else None


DEV_DRI = Path("/dev/dri")
SYS_DRM = Path("/sys/class/drm")
# Kernel drivers whose render nodes Waydroid skips (tools/helpers/gpu.py).
WAYDROID_UNSUPPORTED_DRIVERS = ("nvidia",)
# Kernel drivers of the GPUs that the image's Mesa drives, as release.json
# lists them in "gpu_drivers". Waydroid also takes any other render node;
# Android's composer then finds no driver for it, exits, and Android restarts
# every few seconds. Images up to v0.3.0 do not list theirs: radeonsi and RADV
# (amdgpu, radeon), virgl and svga. Later images add iris and anv (i915, xe).
IMAGE_GPU_DRIVERS = ("amdgpu", "radeon", "virtio_gpu", "vmwgfx")
KERNEL_DRIVER = re.compile(r"[a-z0-9_]+")
# The only hardware gralloc in the image. Waydroid's own GPU choice, "gbm", is
# a gralloc module the image does not ship.
HARDWARE_GRALLOC = "minigbm_gbm_mesa"


def kernel_driver(name):
    """The kernel driver of a DRM device such as renderD128; "" if unknown."""
    try:
        for line in (SYS_DRM / name / "device/uevent").read_text().splitlines():
            if line.startswith("DRIVER="):
                return line[len("DRIVER="):]
    except OSError:
        pass
    return ""


def drives_display(name):
    """Whether the GPU of a DRM device such as renderD128 has a connected
    output (cardN-HDMI-A-1 and so on)."""
    for card in (SYS_DRM / name / "device/drm").glob("card*"):
        for status in SYS_DRM.glob(f"{card.name}-*/status"):
            try:
                if status.read_text().strip() == "connected":
                    return True
            except OSError:
                pass
    return False


def waydroid_node():
    """The render node Waydroid's getDriNode() takes without a configured
    drm_device: the first /dev/dri/renderD* whose driver is not nvidia."""
    for node in sorted(DEV_DRI.glob("renderD*")):
        if kernel_driver(node.name) not in WAYDROID_UNSUPPORTED_DRIVERS:
            return str(node)
    return None


def render_node(drivers=IMAGE_GPU_DRIVERS):
    """The render node Android renders on. None: software rendering.

    Only GPUs whose kernel driver is in drivers, those the image's Mesa
    drives, qualify. Of those, a GPU with a connected display comes first: the
    compositor runs there, and buffers rendered on another GPU must be
    imported across GPUs, which compositors can refuse (KWin closed the
    connection) or which can hang the display GPU (xe on an Intel DG1 with an
    AMD render GPU). Without such a GPU the first one that qualifies renders
    anyway."""
    nodes = [node for node in sorted(DEV_DRI.glob("renderD*"))
             if kernel_driver(node.name) in drivers]
    shown = [node for node in nodes if drives_display(node.name)]
    return str((shown or nodes)[0]) if nodes else None


def gpu_message(software=False, drivers=IMAGE_GPU_DRIVERS):
    """The install log line that says where Android renders, and why."""
    if software:
        return "图形：按选择使用软件渲染"
    node = render_node(drivers)
    if node is None:
        others = sorted({kernel_driver(path.name) or "未知驱动" for path in DEV_DRI.glob("renderD*")})
        if not others:
            return "图形：未找到 GPU，使用软件渲染"
        return (f"图形：镜像不含这台电脑 GPU 的驱动（{'、'.join(others)}），使用软件渲染；"
                f"镜像支持的内核驱动：{'、'.join(drivers)}")
    name = Path(node).name
    message = f"图形：Android 使用 {node}（{kernel_driver(name)}）"
    if not drives_display(name) and any(drives_display(other.name) for other in DEV_DRI.glob("renderD*")):
        message += "；这块 GPU 不接显示器，画面要跨 GPU 交给桌面，部分桌面和驱动不支持"
    return message


def first_boot_properties(language=None, software=False, drivers=IMAGE_GPU_DRIVERS):
    """[properties] for waydroid init, which copies them into the
    waydroid_base.prop that Android loads at every boot. The setup wizard is
    skipped (Google's, which also runs the LineageOS pages): accounts, backup
    and location are set later in Android's settings. Android starts in the
    session's language, a persist.* default, so what the user picks in Android
    later stays. Its time zone follows the host's: the image applies
    HOST_TIME_ZONE while it is set (Google's setup wizard sets its own default
    zone a few minutes after the first boot, completed or skipped), and the
    desktop's settings can turn that off.

    On a GPU Waydroid picks the "gbm" gralloc, which the image lacks: Android
    falls back to gralloc.default, whose buffers the GPU cannot import, and
    surfaceflinger aborts at every boot ("Failed to create a valid texture").
    The image's minigbm gralloc replaces it. Software rendering, chosen by the
    user or when the image drives none of the GPUs, keeps its own gralloc:
    Waydroid still takes the render node of a GPU the image cannot drive, so
    the properties ask for software rendering explicitly.

    A new Android data directory starts its media volume at a third of the 15
    steps, which Android's phone volume curve plays about 33 dB below full
    scale: barely audible with the host at full volume. The host's mixer sets
    the loudness, so media start at full volume. Android reads this default
    only while it has no stored media volume."""
    properties = {"ro.setupwizard.mode": "DISABLED", "ro.config.media_vol_default": "15"}
    language = language or system_language()
    if language:
        properties["persist.sys.locale"] = language
    zone = host_time_zone()
    if zone:
        properties["persist.sys.timezone"] = zone
        properties[HOST_TIME_ZONE] = zone
    if software or render_node(drivers) is None:
        properties.update({"ro.hardware.gralloc": "default", "ro.hardware.egl": "swiftshader"})
    else:
        properties["ro.hardware.gralloc"] = HARDWARE_GRALLOC
    return properties


def first_boot_config(language=None, software=False, drivers=IMAGE_GPU_DRIVERS):
    """The sections of waydroid.cfg written before waydroid init, which keeps
    them in the config it generates. drm_device is set only where Waydroid
    would take another render node than render_node(): render node numbers
    follow the order in which the kernel drivers load, so a fixed one could
    name the other GPU after a reboot."""
    sections = {"properties": first_boot_properties(language, software, drivers)}
    node = None if software else render_node(drivers)
    if node is not None and node != waydroid_node():
        sections["waydroid"] = {"drm_device": node}
    return sections


def write_first_boot_config(language=None, software=False, drivers=IMAGE_GPU_DRIVERS):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    trusted_path(CONFIG.parent)
    CONFIG.write_text("".join(
        f"[{section}]\n" + "".join(f"{key} = {value}\n" for key, value in values.items())
        for section, values in first_boot_config(language, software, drivers).items()))


def install(software=False, images=None, language=None):
    report = doctor.collect()
    doctor.check_for_install(report)
    prepare_syscalls(report)
    if CONFIG.exists():
        receipt = json.loads((STATE / "receipt.json").read_text()) if (STATE / "receipt.json").exists() else {}
        if receipt and receipt.get("phase") != "ready":
            raise RuntimeError("上次初始化未完成，已保留镜像和数据；请根据安装日志修复，初版不自动重置现有安装")
        if not doctor.is_initialized():
            raise RuntimeError("检测到不完整的 Waydroid 配置，初版不会覆盖修复；请先检查原有安装")
        emit("done", "检测到已有 Waydroid 配置，保留现有镜像和数据；可直接使用启动与停止功能", progress=1)
        return
    if USER_DATA.exists() and any(USER_DATA.iterdir()):
        raise RuntimeError("发现已有 Android 数据但缺少配置，初版不会自动重新初始化；请先恢复原配置")
    manifest = validate_manifest(json.loads(trusted_path(DATA / "release.json").read_text()))
    adapter = distributions.for_system(report["distro"])
    if adapter is None:
        raise RuntimeError("当前发行版尚未提供安装适配")
    runtime = DATA / adapter.runtime
    if not runtime.exists():
        raise RuntimeError(f"这个安装包不含 {adapter.title} 的适配版 Waydroid，请安装对应发行版的桌面程序包")
    trusted_path(runtime)
    expected = (DATA / (runtime.stem + ".sha256")).read_text().strip()
    if digest(runtime) != expected:
        raise RuntimeError("适配版 Waydroid 安装包校验失败，请重新安装桌面程序")
    emit("step", "安装容器、网络和图形组件", progress=0.1)
    for args in adapter.dependency_commands(runtime):
        run(args)
    for args in adapter.post_install_commands():
        run(args)
    code, linked = doctor.command(["ldd", "/usr/bin/lxc-start"])
    if code or "libseccomp" not in linked:
        raise RuntimeError("安装的 LXC 未检测到 libseccomp 支持，请检查发行版 LXC 构建")
    publish_images(manifest, images)
    receipt = dict(release=manifest["release"], phase="initializing", software=software)
    atomic_json(STATE / "receipt.json", receipt)
    emit("step", "初始化 Android 容器", progress=0.85)
    drivers = image_gpu_drivers(manifest)
    emit("log", gpu_message(software, drivers))
    write_first_boot_config(language, software, drivers)
    run(["waydroid", "init", "-i", IMAGES])
    config = configparser.ConfigParser()
    config.read(CONFIG)
    if not config.has_section("waydroid") or config.get("waydroid", "images_path", fallback="") != str(IMAGES):
        raise RuntimeError("Waydroid 未生成预期配置；初始化未完成")
    if doctor.binder_probe() != ["ok", "ok", "ok"]:
        raise RuntimeError("初始化后 Binder 设备验证失败；已保留安装日志")
    run(["systemctl", "daemon-reload"])
    run(["systemctl", "enable", "--now", "waydroid-container.service"])
    receipt["phase"] = "ready"
    atomic_json(STATE / "receipt.json", receipt)
    emit("done", "安装完成，请以桌面用户启动 Android；首次启动可能需要几分钟", progress=1)


def privileged_main(argv):
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("install", "start-service"))
    parser.add_argument("--software", action="store_true")
    parser.add_argument("--images", metavar="DIR",
                        help="已下载的 system.img.zst 和 vendor.img.zst 所在的文件夹（代替下载）")
    parser.add_argument("--locale", metavar="TAG",
                        help="Android 首次启动使用的语言，如 zh-CN（默认取系统语言）")
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        parser.error("请通过桌面程序的授权提示或 sudo 执行")
    if args.images is not None and (args.operation != "install" or not os.path.isabs(args.images)
                                    or not os.path.isdir(args.images)):
        parser.error("--images 需要一个已存在文件夹的绝对路径，且只用于 install")
    if args.locale is not None and (args.operation != "install"
                                    or not LANGUAGE_TAG.fullmatch(args.locale)):
        parser.error("--locale 需要 zh-CN 这样的语言标记，且只用于 install")
    os.umask(0o022)
    # A fixed environment also protects subprocess calls made by shared probes.
    os.environ.clear()
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", HOME="/root", LANG="C.UTF-8")
    for path in (STATE, CACHE):
        path.mkdir(parents=True, exist_ok=True, mode=0o755)
        trusted_path(path)
    try:
        with (STATE / "install.lock").open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("另一个安装任务正在运行，请等待其完成") from None
            if args.operation == "install":
                install(args.software, args.images, args.locale)
            else:
                if not CONFIG.exists():
                    raise RuntimeError("请先完成安装")
                report = doctor.collect()
                failures = doctor.runtime_blockers(report)
                if failures:
                    raise RuntimeError("运行环境不满足要求：" + "；".join(item["detail"] for item in failures))
                prepare_syscalls(report)
                run(["systemctl", "start", "waydroid-container.service"])
                emit("done", "容器服务已就绪；Android 启动状态请查看主界面")
    except Exception as exc:
        emit("error", str(exc))
        return 1
    return 0
