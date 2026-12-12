"""Berberis translation: AOT compile policy, cache status and cleanup, and
per-application floating-point settings.

The Android image's AOT service (`berberis_aot ctl`, inside the container)
owns the caches. The desktop reaches it only through a fixed privileged helper
that runs `lxc-attach` with validated words; the renderer never supplies a
command. Reading the status needs no password (polkit allow_active), changing
anything asks for administrator authorization.

FP settings are Android properties that Berberis reads when an app starts.
The helper keeps them in Waydroid's [properties] (waydroid.cfg) and in
waydroid_base.prop, from which every session's properties are generated, and
sets the live property when Android runs.

The status also carries the per-application Waydroid settings (GPU identity,
touch compatibility) read with getprop, so that one call describes every app;
app_props.py changes them. It also carries the state of the ART compilation of
the applications (dexopt.py), which the same helper starts and cancels:
`waydroid-desktop-berberis dexopt status|start|cancel`, and the device identity
(identity.py), which the helper saves like the FP settings:
`waydroid-desktop-berberis identity set [FIELD VALUE]... [PROPERTY VALUE]...`.
"""

import json
import os
import re
import stat
import subprocess

from . import dexopt, identity

HELPER = "/usr/libexec/waydroid-desktop-berberis"
LXC_ATTACH = ("/usr/bin/lxc-attach", "--clear-env", "-P", "/var/lib/waydroid/lxc", "-n", "waydroid", "--")
LXC = (*LXC_ATTACH, "/system/bin/berberis_aot", "ctl")
PACKAGE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+")
ACTIONS = ("mode", "pause", "resume", "workers", "app", "clear", "rebuild", "fz", "fz-app", "nan",
           "estimate", "fp-app", "system", "system-rebuild", "system-clear")
# The guest system libraries (libc, libm, the guest linker, ...) that every ARM
# application loads: `ctl system on|off`, `ctl rebuild system`, `ctl clear system`.
SYSTEM_ACTIONS = {"system-rebuild": ["rebuild", "system"], "system-clear": ["clear", "system"]}
GLOBAL_FP_ACTIONS = ("fz", "nan", "estimate")
FP_ACTIONS = (*GLOBAL_FP_ACTIONS, "fz-app", "fp-app")
MAX_WORKERS = 4  # berberis::aot::kMaxCompileWorkers
MODES = ("all", "selected")
POLICIES = ("on", "off", "default")
SCOPES = ("aot", "jit", "all")
# berberis.fz_ignore: "ignore" records FPCR.FZ without flushing (fast; the
# translator default), "exact" emulates flush-to-zero, "default" removes the
# setting (globally: the translator default; per app: follow the global one).
FZ_CHOICES = {"ignore": "1", "exact": "0", "default": None}
FZ_PROPERTY = "berberis.fz_ignore"
# berberis.fast_nan: NaN results may differ from Arm only in their bits
# (FPCR.DN recorded but not applied, no FMA NaN-addend guard). Same choices.
NAN_PROPERTY = "berberis.fast_nan"
# berberis.fast_estimate: FRECPE/FRSQRTE return the host's full-precision
# 1/x and 1/sqrt(x) instead of Arm's 8-bit estimate. Same choices.
ESTIMATE_PROPERTY = "berberis.fast_estimate"
CFG = "/var/lib/waydroid/waydroid.cfg"
BASE_PROP = "/var/lib/waydroid/waydroid_base.prop"
# Generated from BASE_PROP at every session start; init loads it last.
SESSION_PROP = "/var/lib/waydroid/waydroid.prop"
# Per-application Waydroid settings the status also reports (app_props.py
# changes them as the desktop user): GL vendor/renderer, mouse-as-touch and
# the window size.
GPU_IDENTITY_PREFIX = "persist.waydroid.gpu_identity."
GPU_IDENTITY_GLOBAL = "persist.waydroid.gpu_identity"
TOUCH_PREFIX = "persist.waydroid.fake_touch."
TOUCH_LEGACY = "persist.waydroid.fake_touch"
WINDOW_SIZE_PREFIX = "persist.waydroid.window_size."
GPU_IDENTITY_CAPABILITY = "ro.waydroid.gpu_identity_per_app"
TOUCH_CAPABILITY = "ro.waydroid.fake_touch_per_app"
# Set at boot by a WayDroidService that reads the window sizes.
WINDOW_SIZE_CAPABILITY = "waydroid.window_size_per_app"
GETPROP_LINE = re.compile(r"\[([^\]]+)\]: \[(.*)\]")


def fz_property(package=None, prop=FZ_PROPERTY):
    """Waydroid's ConfigParser lower-cases [properties] keys whenever it
    rewrites waydroid.cfg, so per-app keys are lower case; Berberis looks
    the package up in lower case as well."""
    return prop + ("." + package.lower() if package else "")


def ctl_words(action, params):
    """The `berberis_aot ctl` words for a management request, validated."""
    if not isinstance(params, dict):
        raise ValueError("参数必须是对象")
    package = params.get("package")
    if action in ("app", "clear", "rebuild", "fz-app", "fp-app") and (
            not isinstance(package, str) or not PACKAGE.fullmatch(package)):
        raise ValueError("无效的 Android 包名")
    if action == "mode":
        if params.get("mode") not in MODES:
            raise ValueError("无效的编译模式")
        return ["mode", params["mode"]]
    if action == "system":
        if params.get("value") not in ("on", "off"):
            raise ValueError("无效的系统库编译设置")
        return ["system", params["value"]]
    if action in SYSTEM_ACTIONS:
        if params:
            raise ValueError("无效的缓存操作参数")
        return list(SYSTEM_ACTIONS[action])
    if action == "workers":
        workers = params.get("workers")
        if type(workers) is not int or not 1 <= workers <= MAX_WORKERS:
            raise ValueError("并行编译数应为 1–4")
        return ["workers", str(workers)]
    if action in ("pause", "resume", "rebuild"):
        return [action] + ([package] if action == "rebuild" else [])
    if action == "app":
        if params.get("policy") not in POLICIES:
            raise ValueError("无效的应用编译设置")
        return ["app", package, params["policy"]]
    if action == "clear":
        scope = params.get("scope", "all")
        stop = params.get("stop", False)
        if scope not in SCOPES or type(stop) is not bool:
            raise ValueError("无效的清理范围")
        return ["clear", package, scope] + (["stop"] if stop else [])
    if action in FP_ACTIONS:
        if params.get("value") not in FZ_CHOICES:
            raise ValueError("无效的浮点设置")
        if action in GLOBAL_FP_ACTIONS:
            return [action, params["value"]]
        return [action, package, params["value"]]
    raise ValueError("不支持的缓存操作")


def set_cfg_property(text, name, value):
    """waydroid.cfg with `name` in [properties] set to `value`, or removed
    for None. Keys compare case-insensitively, like ConfigParser; every
    other line stays as it is."""
    out, section, written, has_properties = [], None, False, False
    entry = f"{name} = {value}\n"
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if section == "properties" and value is not None and not written:
                out.append(entry)
                written = True
            section = stripped[1:-1].strip()
            has_properties |= section == "properties"
        elif section == "properties" and "=" in stripped and not stripped.startswith(("#", ";")):
            if stripped.split("=", 1)[0].strip().lower() == name.lower():
                if value is not None and not written:
                    out.append(entry)
                    written = True
                continue
        out.append(line)
    if value is not None and not written:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        if not has_properties:
            out.append("[properties]\n")
        out.append(entry)
    return "".join(out)


def set_prop_line(text, name, value):
    """A key=value property file with `name` set to `value`, or removed."""
    out, written = [], False
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if "=" in stripped and not stripped.startswith("#") and \
                stripped.split("=", 1)[0].strip().lower() == name.lower():
            if value is not None and not written:
                out.append(f"{name}={value}\n")
                written = True
            continue
        out.append(line)
    if value is not None and not written:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.append(f"{name}={value}\n")
    return "".join(out)


def fz_settings(cfg_text, prop=FZ_PROPERTY):
    """The persisted settings of `prop`: {"global": "0"/"1"/None, "apps": {pkg: v}}."""
    result, section = {"global": None, "apps": {}}, None
    prefix = prop + "."
    for line in cfg_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip()
        elif section == "properties" and "=" in stripped and not stripped.startswith(("#", ";")):
            key, value = (part.strip() for part in stripped.split("=", 1))
            key = key.lower()
            if key == prop:
                result["global"] = value
            elif key.startswith(prefix) and PACKAGE.fullmatch(key[len(prefix):]):
                result["apps"][key[len(prefix):]] = value
    return result


def replace_file(path, text):
    """Atomically replaces `path`, keeping its owner and mode."""
    info = os.stat(path)
    temporary = path + ".waydroid-desktop.tmp"
    with open(temporary, "w", encoding="utf-8") as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())
    os.chown(temporary, info.st_uid, info.st_gid)
    os.chmod(temporary, stat.S_IMODE(info.st_mode))
    os.replace(temporary, path)


def read_text(path):
    with open(path, encoding="utf-8") as file:
        return file.read()


def fp_properties(words):
    """The properties one FP request sets: fz, nan, estimate (global),
    fz-app, or fp-app (FZ, NaN and estimate handling of one application)."""
    action = words[0]
    package = words[1] if action in ("fz-app", "fp-app") else None
    props = {"fz": [FZ_PROPERTY], "fz-app": [FZ_PROPERTY], "nan": [NAN_PROPERTY],
             "estimate": [ESTIMATE_PROPERTY],
             "fp-app": [FZ_PROPERTY, NAN_PROPERTY, ESTIMATE_PROPERTY]}[action]
    return [fz_property(package, prop) for prop in props]


def fp_status(cfg_text):
    return {"fz": fz_settings(cfg_text), "nan": fz_settings(cfg_text, NAN_PROPERTY),
            "estimate": fz_settings(cfg_text, ESTIMATE_PROPERTY)}


def persist(assignments):
    """Writes (property, value or None to remove) pairs into waydroid.cfg's
    [properties] and waydroid_base.prop."""
    for path, edit in ((CFG, set_cfg_property), (BASE_PROP, set_prop_line)):
        if not os.path.exists(path):
            raise RuntimeError("找不到 Waydroid 配置：" + path)
        text = read_text(path)
        changed = text
        for name, value in assignments:
            changed = edit(changed, name, value)
        if changed != text:
            replace_file(path, changed)


def apply_fz(words, state):
    """Persists one FP setting and, when Android runs, sets the live
    properties. Apps read them when they start."""
    value = FZ_CHOICES[words[-1]]
    names = fp_properties(words)
    persist([(name, value) for name in names])
    live = state == "RUNNING"
    if live:
        for name in names:
            result = subprocess.run([*LXC_ATTACH, "/system/bin/setprop", name, value or ""],
                                    text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
            live &= result.returncode == 0
    return {"ok": True, "properties": names, "property": names[0], "value": value, "live": live,
            **fp_status(read_text(CFG))}


def app_properties(output):
    """The per-application GPU identity, touch and window size settings in
    `getprop` output, with the image's capabilities and the legacy touch
    list."""
    result = {"gpu_identity": {}, "gpu_identity_global": "", "touch": {}, "touch_legacy": "", "window_size": {},
              "capabilities": {"gpu_identity": False, "touch": False, "window_size": False}}
    for line in output.splitlines():
        match = GETPROP_LINE.fullmatch(line.strip())
        if not match:
            continue
        key, value = match.groups()
        if key == GPU_IDENTITY_CAPABILITY:
            result["capabilities"]["gpu_identity"] = value == "1"
        elif key == TOUCH_CAPABILITY:
            result["capabilities"]["touch"] = value == "1"
        elif key == WINDOW_SIZE_CAPABILITY:
            result["capabilities"]["window_size"] = value == "1"
        elif key == TOUCH_LEGACY:
            result["touch_legacy"] = value
        elif key == GPU_IDENTITY_GLOBAL:
            result["gpu_identity_global"] = value
        elif key.startswith(GPU_IDENTITY_PREFIX):
            package = key[len(GPU_IDENTITY_PREFIX):]
            if PACKAGE.fullmatch(package) and value:
                result["gpu_identity"][package] = value
        elif key.startswith(TOUCH_PREFIX):
            package = key[len(TOUCH_PREFIX):]
            if PACKAGE.fullmatch(package) and value in ("0", "1"):
                result["touch"][package] = value
        elif key.startswith(WINDOW_SIZE_PREFIX):
            package = key[len(WINDOW_SIZE_PREFIX):]
            if PACKAGE.fullmatch(package) and value:
                result["window_size"][package] = value
    return result


def parse(output):
    """The helper prints exactly one JSON object; anything else is an error."""
    try:
        value = json.loads(output)
    except ValueError:
        raise RuntimeError("翻译缓存服务返回了无法识别的数据：" + output[-300:]) from None
    if not isinstance(value, dict):
        raise RuntimeError("翻译缓存服务返回了无法识别的数据")
    errors = [value.get("error")]
    if isinstance(value.get("aot"), dict):
        errors.append(value["aot"].get("error"))
    error = next((item for item in errors if item), None)
    if error:
        raise RuntimeError(str(error))
    return value


def call(words, timeout=180):
    """Runs the helper through pkexec as the desktop user."""
    if not os.path.exists(HELPER):
        raise RuntimeError("翻译缓存管理需要安装后的桌面程序（缺少特权助手）")
    args = ["pkexec", HELPER, *words]
    try:
        result = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError("翻译缓存服务没有及时响应") from None
    if result.returncode in (126, 127) and not result.stdout.strip():
        raise RuntimeError("授权已取消或被拒绝")
    if not result.stdout.strip():
        raise RuntimeError("翻译缓存服务没有返回结果：" + result.stderr.strip()[-300:])
    return parse(result.stdout)


def status():
    return call(["status"], timeout=60)


def manage(action, params):
    if action not in ACTIONS:
        raise ValueError("不支持的缓存操作")
    return call(["manage", *ctl_words(action, params)])


def set_identity(values, props=None):
    """Saves the device identity overrides {field: value} and partition
    values {property: value}; everything else returns to the image's values.
    Applies when Android next starts."""
    return call(identity.words(values, props), timeout=60)


def identity_status(getprop_text):
    """identity.status() from the files the helper can read."""
    cfg = read_text(CFG) if os.path.exists(CFG) else ""
    session = read_text(SESSION_PROP) if os.path.exists(SESSION_PROP) else ""
    return identity.status(cfg, session, getprop_text)


def compile_apps(action):
    """Starts or cancels the ART compilation of the applications, or reads
    its state: {"dexopt": state or None}."""
    if action not in dexopt.ACTIONS:
        raise ValueError("不支持的预编译操作")
    return call(["dexopt", action], timeout=90)


def container_state():
    result = subprocess.run(["/usr/bin/lxc-info", "-P", "/var/lib/waydroid/lxc", "-n", "waydroid", "-sH"],
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15)
    return result.stdout.strip() if result.returncode == 0 else "UNKNOWN"


def helper_words(argv):
    """Validates the helper's own argv (it runs as root): `status` or
    `manage ACTION ...`, exactly as produced by ctl_words()."""
    if argv == ["status"]:
        return ["status"]
    if len(argv) < 2 or argv[0] != "manage" or argv[1] not in ACTIONS:
        raise ValueError("用法：waydroid-desktop-berberis status | manage ACTION ...")
    words = argv[1:]
    action = words[0]
    params = {}
    system = next((name for name, fixed in SYSTEM_ACTIONS.items() if fixed == words), None)
    if system:
        action = system
    elif action == "system" and len(words) == 2:
        params["value"] = words[1]
    elif action == "mode" and len(words) == 2:
        params["mode"] = words[1]
    elif action in ("pause", "resume") and len(words) == 1:
        pass
    elif action == "workers" and len(words) == 2 and words[1].isdecimal() and len(words[1]) == 1:
        params["workers"] = int(words[1])
    elif action == "rebuild" and len(words) == 2:
        params["package"] = words[1]
    elif action == "app" and len(words) == 3:
        params.update(package=words[1], policy=words[2])
    elif action == "clear" and len(words) in (3, 4) and (len(words) == 3 or words[3] == "stop"):
        params.update(package=words[1], scope=words[2], stop=len(words) == 4)
    elif action in GLOBAL_FP_ACTIONS and len(words) == 2:
        params["value"] = words[1]
    elif action in ("fz-app", "fp-app") and len(words) == 3:
        params.update(package=words[1], value=words[2])
    else:
        raise ValueError("无效的缓存操作参数")
    expected = ctl_words(action, params)
    if expected != words:
        raise ValueError("无效的缓存操作参数")
    return words


def privileged_main(argv):
    """Entry point of /usr/libexec/waydroid-desktop-berberis (via pkexec)."""
    try:
        if argv[:1] == ["dexopt"]:
            return dexopt_main(argv[1:])
        if argv[:1] == ["identity"]:
            return identity_main(argv[1:])
        words = helper_words(argv)
        if os.geteuid() != 0:
            raise RuntimeError("请通过桌面程序的授权提示或 sudo 执行")
        os.environ.clear()
        os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LANG="C.UTF-8")
        state = container_state()
        if words[0] in FP_ACTIONS:
            # Persisting needs no running Android; the property takes effect
            # when an app next starts.
            print(json.dumps(apply_fz(words, state), ensure_ascii=False), flush=True)
            return 0
        if state == "FROZEN":
            raise RuntimeError("Android 已暂停（没有打开的 Android 窗口时会自动暂停），请先打开 Android 桌面")
        if state != "RUNNING":
            raise RuntimeError("Android 未运行，请先启动 Android")
        result = subprocess.run([*LXC, *words], text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=150)
        output = result.stdout.strip()
        if result.returncode == 2 and not output.startswith("{"):
            raise RuntimeError("当前 Android 镜像的 Berberis 不支持缓存管理，请更新镜像或翻译库")
        value = json.loads(output)  # Never forward anything but the service's JSON.
        if words == ["status"] and isinstance(value, dict):
            if os.path.exists(CFG):
                value.update(fp_status(read_text(CFG)))
            props = subprocess.run([*LXC_ATTACH, "/system/bin/getprop"], text=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
            if props.returncode == 0:
                value["app_props"] = app_properties(props.stdout)
                value["identity"] = identity_status(props.stdout)
            try:
                value["dexopt"] = dexopt.status()
            except OSError:
                value["dexopt"] = None
            output = json.dumps(value, ensure_ascii=False)
        print(output, flush=True)
        return 0 if result.returncode == 0 else 1
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        message = str(exc) if not isinstance(exc, subprocess.TimeoutExpired) else "翻译缓存服务没有及时响应"
        print(json.dumps({"error": message}, ensure_ascii=False), flush=True)
        return 1


def dexopt_main(argv):
    """`dexopt status|start|cancel` of the privileged helper."""
    try:
        if argv not in (["status"], ["start"], ["cancel"]):
            raise ValueError("用法：waydroid-desktop-berberis dexopt status|start|cancel")
        if os.geteuid() != 0:
            raise RuntimeError("请通过桌面程序的授权提示或 sudo 执行")
        os.environ.clear()
        os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LANG="C.UTF-8")
        result = dexopt.privileged_main(argv, container_state)
        print(json.dumps({"dexopt": result}, ensure_ascii=False), flush=True)
        return 0
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        message = str(exc) if not isinstance(exc, subprocess.TimeoutExpired) else "Android 没有及时响应"
        print(json.dumps({"error": message}, ensure_ascii=False), flush=True)
        return 1


def identity_main(argv):
    """`identity set [FIELD VALUE]...` of the privileged helper: persists the
    overrides like the FP settings. ro.* properties are set once per start,
    so nothing changes in a running Android."""
    try:
        values, props = identity.parse_words(argv)
        if os.geteuid() != 0:
            raise RuntimeError("请通过桌面程序的授权提示或 sudo 执行")
        os.environ.clear()
        os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LANG="C.UTF-8")
        persist(identity.assignments(values, props))
        result = identity_status("")
        running = container_state() in ("RUNNING", "FROZEN")
        print(json.dumps({"identity": {key: result[key] for key in ("configured", "partitions", "pending")},
                          "running": running}, ensure_ascii=False), flush=True)
        return 0
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), flush=True)
        return 1
