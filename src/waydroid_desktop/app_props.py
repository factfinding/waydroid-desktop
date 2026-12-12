"""Per-application Waydroid settings: the GPU identity, mouse-as-touch and
the window size.

They are independent persist properties per package, one byte or one short
string each, set as the desktop user through `waydroid prop set` (no
administrator authorization) and read back before success is reported. An
application reads them when it next starts. The values follow the contracts
of the paired image (the same as waydroid-helper's):

- persist.waydroid.gpu_identity.<package>: empty (follow the device-wide
  persist.waydroid.gpu_identity, else Mesa's compatibility rules), native (the
  real GPU's strings), mali-g710, mali-g77, adreno-750, or
  custom:<vendor>|<renderer>. Mesa reports it as the GL vendor and renderer,
  and the v0.3.0 images' RADV as the Vulkan device name, with ARM's or
  Qualcomm's vendor and driver IDs for those vendors. Needs
  ro.waydroid.gpu_identity_per_app=1.
- persist.waydroid.gpu_identity: the device-wide GPU identity (same values;
  empty is the real GPU) for apps without their own setting, except Android's
  own UI (com.android.*, org.lineageos.*). Needs the Mesa of 2026-12-12 or
  later, whose GL drivers and RADV fall back to it.
- persist.waydroid.fake_touch.<package>: empty (follow the legacy
  persist.waydroid.fake_touch list), 1 (mouse input becomes touch input) or 0.
  Needs ro.waydroid.fake_touch_per_app=1.
- persist.waydroid.window_size.<package>: empty (Android's own window bounds:
  the size the app last had, the size it declares, or the default), an aspect
  ratio W:H (the largest window of that shape within 80% of the display), or
  WxH, a window size in host logical pixels. It applies when a launch from the
  host creates the app's task, in multi-window mode. Needs
  waydroid.window_size_per_app=1, which the image's WayDroidService sets.
"""

import re

from .runtime import user_command

PACKAGE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+")
PREFIXES = {"gpu": "persist.waydroid.gpu_identity.", "touch": "persist.waydroid.fake_touch.",
            "window": "persist.waydroid.window_size."}
GPU_PRESETS = ("", "native", "mali-g710", "mali-g77", "adreno-750")
GPU_GLOBAL = "persist.waydroid.gpu_identity"
TOUCH_VALUES = ("", "0", "1")
MAX_VALUE = 91  # Android PROP_VALUE_MAX less the terminator.
PRINTABLE = re.compile(r"[\x20-\x7b\x7d\x7e]+")  # Printable ASCII without '|'.
WINDOW_RATIO = re.compile(r"[1-9][0-9]?:[1-9][0-9]?")
WINDOW_PIXELS = re.compile(r"([1-9][0-9]{2,3})x([1-9][0-9]{2,3})")


def property_for(kind, package):
    if kind not in PREFIXES:
        raise ValueError("无效的应用设置类型")
    if not isinstance(package, str) or not PACKAGE.fullmatch(package):
        raise ValueError("无效的 Android 包名")
    return PREFIXES[kind] + package


def validate(kind, value):
    """The property value for a request, or ValueError."""
    if not isinstance(value, str):
        raise ValueError("设置值必须是文本")
    if kind == "touch":
        if value not in TOUCH_VALUES:
            raise ValueError("无效的触屏兼容设置")
        return value
    if kind == "window":
        if value == "" or WINDOW_RATIO.fullmatch(value):
            return value
        size = WINDOW_PIXELS.fullmatch(value)
        if not size or not 320 <= int(size.group(1)) <= 7680 or not 240 <= int(size.group(2)) <= 4320:
            raise ValueError("窗口大小应为比例（如 16:9）或“宽x高”（宽 320–7680，高 240–4320）")
        return value
    if kind != "gpu":
        raise ValueError("无效的应用设置类型")
    if value in GPU_PRESETS:
        return value
    if not value.startswith("custom:") or value.count("|") != 1 or len(value) > MAX_VALUE:
        raise ValueError("自定义 GPU 标识应为“厂商|渲染器”，合计不超过 83 个字符")
    vendor, renderer = value[len("custom:"):].split("|")
    if vendor != vendor.strip() or renderer != renderer.strip() or \
            not PRINTABLE.fullmatch(vendor) or not PRINTABLE.fullmatch(renderer):
        raise ValueError("厂商和渲染器名称只能使用可打印的 ASCII 字符，不能含“|”，首尾不能有空格")
    return value


def read(key):
    """A property as `waydroid prop get` prints it, without gbinder chatter."""
    output = user_command(["prop", "get", key])
    return "\n".join(line for line in output.splitlines()
                     if not line.startswith("[gbinder]")).strip()


def apply_global_gpu(value):
    """Sets the device-wide GPU identity ("" for the real GPU)."""
    value = validate("gpu", value)
    if value == "native":
        value = ""
    user_command(["prop", "set", GPU_GLOBAL, value])
    if read(GPU_GLOBAL) != value:
        raise RuntimeError("Android 没有保存这个设置，请确认 Android 正在运行后重试")
    return {"kind": "gpu-global", "value": value, "property": GPU_GLOBAL}


def apply(package, kind, value):
    key = property_for(kind, package)
    value = validate(kind, value)
    user_command(["prop", "set", key, value])
    if read(key) != value:
        raise RuntimeError("Android 没有保存这个设置，请确认 Android 正在运行后重试")
    return {"package": package, "kind": kind, "value": value, "property": key}
