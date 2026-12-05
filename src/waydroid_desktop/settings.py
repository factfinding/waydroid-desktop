"""A small, validated settings surface shared by the desktop shells."""

import json
import os
from pathlib import Path

from .installer import HOST_TIME_ZONE, TIME_ZONE, host_time_zone
from .runtime import user_command


PROPERTIES = {
    "seamless": "persist.waydroid.multi_windows",
    "cursor": "persist.waydroid.cursor_on_subsurface",
    "width": "persist.waydroid.width",
    "height": "persist.waydroid.height",
    # The host's zone while Android follows it, else empty.
    "timezone": HOST_TIME_ZONE,
}
SWITCHES = ("seamless", "cursor")
# The image applies the time zone within a minute; the others need a restart.
LIVE = ("timezone",)
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "waydroid-desktop"
# Settings saved during the running Android start that it has not applied: the
# start (init's start time) and the values of the restart-only settings it
# started with.
RESTART_FILE = STATE_DIR / "restart.json"


def android_start():
    """Identifies the running Android start: init sets ro.boottime.init once
    per container start."""
    return user_command(["prop", "get", "ro.boottime.init"]).strip()


def clear_restart():
    try:
        RESTART_FILE.unlink()
    except FileNotFoundError:
        pass


def started_values(start):
    """The restart-only values the Android start `start` uses, recorded when
    a setting first changed during it; None when nothing waits for a restart
    (a record of another start is removed)."""
    try:
        record = json.loads(RESTART_FILE.read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        record = None
    values = record.get("values") if isinstance(record, dict) else None
    if not isinstance(values, dict) or record.get("start") != start:
        clear_restart()
        return None
    return values


def restart_pending(state):
    """Whether saved settings wait for Android to restart. A stopped session
    applies them at its next start. A paused Android is not asked (a frozen
    container blocks property reads) and keeps the record; one still booting
    reports nothing yet."""
    if not RESTART_FILE.exists():
        return False
    if state.get("session") != "RUNNING":
        clear_restart()
        return False
    if state.get("container") == "FROZEN":
        return True
    if not state.get("boot"):
        return False
    return started_values(android_start()) is not None


def read_raw():
    values = {}
    for key, prop in PROPERTIES.items():
        raw = user_command(["prop", "get", prop]).strip()
        if key in SWITCHES:
            valid = raw in ("", "true", "false", "1", "0")
        elif key == "timezone":
            valid = raw == "" or bool(TIME_ZONE.fullmatch(raw))
        else:
            valid = raw == "" or (raw.isascii() and raw.isdecimal())
        if not valid:
            raise RuntimeError("无法读取显示设置：" + key + "；" + raw[:200])
        values[key] = raw
    return values


def read():
    values = {}
    for key, raw in read_raw().items():
        if key in SWITCHES:
            values[key] = raw in ("true", "1")
        elif key == "timezone":
            values[key] = raw != ""
        else:
            values[key] = int(raw or 0)
    return values


def validate(values):
    if not isinstance(values, dict) or set(values) != set(PROPERTIES):
        raise ValueError("设置字段不完整或包含未知字段")
    result = {}
    for key, value in values.items():
        if key in SWITCHES:
            if type(value) is not bool:
                raise ValueError("窗口和光标设置必须是布尔值")
            result[key] = "true" if value else "false"
        elif key == "timezone":
            if type(value) is not bool:
                raise ValueError("时区设置必须是布尔值")
            zone = host_time_zone() if value else ""
            if zone is None:
                raise ValueError("无法确定主机时区（/etc/localtime 未指向时区）")
            result[key] = zone
        else:
            if type(value) is not int or (value != 0 and not 320 <= value <= 3840):
                raise ValueError("分辨率应为 320–3840，或设为 0 使用默认值")
            result[key] = str(value) if value else ""
    if bool(values["width"]) != bool(values["height"]):
        raise ValueError("宽度和高度需要同时填写，或同时设为 0")
    return result


def _stored(key, raw):
    """What validate() makes of the value read() reports for a property. A
    new install has none of them set: an unset switch is off and an unset size
    is the default, and saving must leave such a property alone."""
    if key in SWITCHES:
        return "true" if raw in ("true", "1") else "false"
    if key == "timezone":
        return raw
    return str(int(raw)) if raw and int(raw) else ""


def apply(values):
    desired = validate(values)
    previous = read_raw()
    try:
        start = android_start()
    except Exception:
        start = ""
    # What the running Android uses: the values when a restart-only setting
    # first changed during this start, else the current ones.
    started = started_values(start) if start else None
    if started is None:
        started = {key: _stored(key, previous[key]) for key in PROPERTIES if key not in LIVE}
    changed = []
    try:
        for key, value in desired.items():
            if value == _stored(key, previous[key]):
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
    waiting = [key for key, value in started.items() if desired[key] != value]
    if start and waiting:
        STATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        RESTART_FILE.write_text(json.dumps({"start": start, "values": started}))
    elif start:
        clear_restart()
    # Changing a setting back to what Android started with needs no restart.
    return {"values": read(), "changed": bool(changed), "restart_required": bool(waiting)}


_followed = None


def follow_host_time_zone(booted):
    """While Android follows the host's time zone (HOST_TIME_ZONE is set),
    keeps the property at the host's current zone; the image applies it.
    Checked once per boot and host zone. Returns the zone it set, if any."""
    global _followed
    zone = host_time_zone()
    if not booted or not zone or zone == _followed:
        if not booted:
            _followed = None
        return None
    _followed = zone
    current = user_command(["prop", "get", HOST_TIME_ZONE]).strip()
    if not current or current == zone:
        return None
    user_command(["prop", "set", HOST_TIME_ZONE, zone])
    if user_command(["prop", "get", HOST_TIME_ZONE]).strip() != zone:
        raise RuntimeError("未能更新 Android 跟随的主机时区")
    return zone
