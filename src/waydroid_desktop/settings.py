"""A small, validated settings surface shared by the desktop shells."""

from .runtime import user_command


PROPERTIES = {
    "seamless": "persist.waydroid.multi_windows",
    "cursor": "persist.waydroid.cursor_on_subsurface",
    "width": "persist.waydroid.width",
    "height": "persist.waydroid.height",
}


def read_raw():
    values = {}
    for key, prop in PROPERTIES.items():
        raw = user_command(["prop", "get", prop]).strip()
        if key in ("seamless", "cursor"):
            valid = raw in ("", "true", "false", "1", "0")
        else:
            valid = raw == "" or (raw.isascii() and raw.isdecimal())
        if not valid:
            raise RuntimeError("无法读取显示设置：" + key + "；" + raw[:200])
        values[key] = raw
    return values


def read():
    return {key: raw in ("true", "1") if key in ("seamless", "cursor") else int(raw or 0)
            for key, raw in read_raw().items()}


def validate(values):
    if not isinstance(values, dict) or set(values) != set(PROPERTIES):
        raise ValueError("设置字段不完整或包含未知字段")
    result = {}
    for key, value in values.items():
        if key in ("seamless", "cursor"):
            if type(value) is not bool:
                raise ValueError("窗口和光标设置必须是布尔值")
            result[key] = "true" if value else "false"
        else:
            if type(value) is not int or (value != 0 and not 320 <= value <= 3840):
                raise ValueError("分辨率应为 320–3840，或设为 0 使用默认值")
            result[key] = str(value) if value else ""
    if bool(values["width"]) != bool(values["height"]):
        raise ValueError("宽度和高度需要同时填写，或同时设为 0")
    return result


def apply(values):
    desired = validate(values)
    previous = read_raw()
    changed = []
    try:
        for key, value in desired.items():
            if value == previous[key]:
                continue
            # Include a failed write: the command can change the property before
            # reporting failure, and upstream can silently ignore operations.
            changed.append(key)
            prop = PROPERTIES[key]
            user_command(["prop", "set", prop, value])
            if user_command(["prop", "get", prop]).strip() != value:
                raise RuntimeError("设置未生效：" + key)
    except Exception as exc:
        failed = []
        for key in reversed(changed):
            try:
                prop = PROPERTIES[key]
                user_command(["prop", "set", prop, previous[key]])
                if user_command(["prop", "get", prop]).strip() != previous[key]:
                    failed.append(key)
            except Exception:
                failed.append(key)
        suffix = "；未能恢复：" + ", ".join(failed) if failed else "；已恢复原设置"
        raise RuntimeError(str(exc) + suffix) from exc
    return {"values": read(), "restart_required": bool(changed)}
