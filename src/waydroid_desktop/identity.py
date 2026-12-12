"""Device identity: the product and build strings Android reports.

The image's identity (its build.prop files) can be overridden in Waydroid's
[properties] (waydroid.cfg) and waydroid_base.prop. Waydroid generates
/vendor/waydroid.prop from them at every session start, and init loads that
file after every build.prop, so its ro.* values win. ro.* properties are set
once per start: a change applies when Android next starts.

A field sets one property and its per-partition copies, so that the values
apps can compare agree (Build.BRAND and ro.product.vendor.brand,
Build.FINGERPRINT and ro.vendor.build.fingerprint, ...). An empty field
removes the override and the image's value returns. A real phone's copies
are not all equal (a generic system partition, a vendor partition at an
older Android version): partition values set one copy to another value, as
the presets taken from phones do.

Not managed here:
- the Android version, security patch, build ID and incremental (they stay
  true);
- ro.hardware and ro.board.platform, because hw_get_module finds the Waydroid
  HALs (audio, gatekeeper, hwcomposer, memtrack) through
  ro.board.platform=waydroid;
- unique identifiers.

ro.product.board comes before ro.board.platform in that lookup, so it must
not name a HAL variant the image ships (audio.primary.default.so, ...).

PackageManagerService digests the partition fingerprints at boot. When they
change, it handles the start like a system update and clears the code cache
of every application once, including Berberis' JIT cache.

This module is pure; berberis.py's privileged helper writes the files.
"""

import re

GETPROP_LINE = re.compile(r"\[([^\]]+)\]: \[(.*)\]")
# Partitions whose ro.product.<partition>.* and ro.<partition>.build.* copies a
# device carries (Build.getFingerprintedPartitions() and getprop show them).
PARTITIONS = ("bootimage", "odm", "odm_dlkm", "product", "system", "system_dlkm", "system_ext",
              "vendor", "vendor_dlkm")


def _product(name):
    return [f"ro.product.{name}"] + [f"ro.product.{partition}.{name}" for partition in PARTITIONS]


def _build(name):
    return [f"ro.build.{name}"] + [f"ro.{partition}.build.{name}" for partition in PARTITIONS]


# Field -> the properties it sets; the first one is what Build reports.
FIELDS = {
    "brand": _product("brand"),
    "manufacturer": _product("manufacturer"),
    "model": _product("model"),
    "name": _product("name"),
    "device": _product("device") + ["ro.build.product"],
    "board": ["ro.product.board"],
    "soc_manufacturer": ["ro.soc.manufacturer"],
    "soc_model": ["ro.soc.model"],
    "fingerprint": _build("fingerprint"),
    "description": ["ro.build.description"],
    "display_id": ["ro.build.display.id"],
    "flavor": ["ro.build.flavor"],
    "type": _build("type"),
    "tags": _build("tags"),
    "user": ["ro.build.user"],
    "host": ["ro.build.host"],
}
# Per-partition copy -> its field.
PARTITION_PROPS = {prop: field for field, props in FIELDS.items() for prop in props[1:]}
MAX_LENGTH = 200
# Printable ASCII without "%": Waydroid reads waydroid.cfg with ConfigParser's
# interpolation, which fails on a stray "%".
TEXT = re.compile(r"[\x20-\x24\x26-\x7e]+")
CODENAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*")
TAGS = re.compile(r"[a-z0-9-]+(?:,[a-z0-9-]+)*")
TYPES = ("user", "userdebug", "eng")
# brand/name/device:release/id/incremental:type/tags
FINGERPRINT_PART = r"[\x21-\x24\x26-\x2e\x30-\x39\x3b-\x7e]+"
FINGERPRINT = re.compile(
    rf"({FINGERPRINT_PART})/({FINGERPRINT_PART})/({FINGERPRINT_PART}):({FINGERPRINT_PART})/"
    rf"({FINGERPRINT_PART})/({FINGERPRINT_PART}):({FINGERPRINT_PART})/({FINGERPRINT_PART})")
# The middle names of the HAL modules in the image's /vendor/lib64/hw and
# /system/lib64/hw (<class>.<name>.so) and of its ro.hardware.* choices.
HAL_NAMES = frozenset(("default", "waydroid", "v4l2", "minigbm_gbm_mesa", "drm_minigbm", "mesa", "intel",
                       "lvp", "pastel", "radeon", "virtio", "unknown"))


def check(field, value):
    """Raises ValueError unless `value` is valid for `field` (non-empty)."""
    if field not in FIELDS:
        raise ValueError("无效的设备身份字段：" + str(field))
    if not isinstance(value, str) or not value:
        raise ValueError("设备身份的值必须是非空文本")
    if len(value) > MAX_LENGTH:
        raise ValueError(f"{field} 不能超过 {MAX_LENGTH} 个字符")
    if not TEXT.fullmatch(value) or value != value.strip():
        raise ValueError(f"{field} 只能使用可打印的 ASCII 字符（不含 %），首尾不能有空格")
    if field in ("name", "device", "board") and not CODENAME.fullmatch(value):
        raise ValueError(f"{field} 只能包含字母、数字和 _ . + -")
    if field == "board" and value.lower() in HAL_NAMES:
        raise ValueError(f"主板不能是 {value}：镜像按这个名字查找硬件模块")
    if field == "type" and value not in TYPES:
        raise ValueError("构建类型只能是 user、userdebug 或 eng")
    if field == "tags" and not TAGS.fullmatch(value):
        raise ValueError("构建标签的格式应类似 release-keys")
    if field == "fingerprint" and not FINGERPRINT.fullmatch(value):
        raise ValueError("fingerprint 的格式应为 品牌/产品名/代号:版本/构建号/增量:类型/标签")


def validate(values):
    """{field: value} with only valid, non-empty values, in field order."""
    if not isinstance(values, dict):
        raise ValueError("设备身份必须是对象")
    for field in values:
        if field not in FIELDS:
            raise ValueError("无效的设备身份字段：" + str(field))
    result = {}
    for field in FIELDS:
        value = values.get(field)
        if value is None or value == "":
            continue
        check(field, value)
        result[field] = value
    return result


def validate_props(props):
    """{partition property: value} with only valid, non-empty values, sorted."""
    if props is None:
        return {}
    if not isinstance(props, dict):
        raise ValueError("分区值必须是对象")
    result = {}
    for prop in sorted(props):
        if prop not in PARTITION_PROPS:
            raise ValueError("不是设备身份的分区属性：" + str(prop))
        value = props[prop]
        if value is None or value == "":
            continue
        check(PARTITION_PROPS[prop], value)
        result[prop] = value
    return result


def words(values, props=None):
    """The helper's argv: `identity set [FIELD VALUE]... [PROPERTY VALUE]...`,
    fields in field order, then partition values by property name. Every
    field listed is set (with its copies), every partition value listed
    replaces its copy, and everything else returns to the image's value."""
    result = ["identity", "set"]
    for key, value in [*validate(values).items(), *validate_props(props).items()]:
        result += [key, value]
    return result


def parse_words(argv):
    """(fields, partition values) of the helper's argv after `identity`,
    exactly as words() makes it."""
    if argv[:1] != ["set"] or len(argv) % 2 != 1:
        raise ValueError("用法：waydroid-desktop-berberis identity set [FIELD VALUE]... [PROPERTY VALUE]...")
    pairs = list(zip(argv[1::2], argv[2::2]))
    order = list(FIELDS)
    fields = [(key, value) for key, value in pairs if key in FIELDS]
    props = pairs[len(fields):]
    positions = [order.index(key) for key, _ in fields]
    names = [key for key, _ in props]
    if positions != sorted(set(positions)) or names != sorted(set(names)) or \
            any(key not in PARTITION_PROPS for key in names):
        raise ValueError("设备身份字段无效、重复或顺序不对")
    values, partitions = dict(fields), dict(props)
    if words(values, partitions)[2:] != argv[1:]:
        raise ValueError("无效的设备身份参数")
    return values, partitions


def assignments(values, props=None):
    """(property, value or None) for every managed property: the overrides
    the fields and partition values ask for, None (removed) for the others."""
    values, props = validate(values), validate_props(props)
    return [(prop, props.get(prop, values.get(field))) for field, names in FIELDS.items() for prop in names]


def cfg_properties(cfg_text):
    """The [properties] of waydroid.cfg, keys lower-cased like ConfigParser."""
    result, section = {}, None
    for line in cfg_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip()
        elif section == "properties" and "=" in stripped and not stripped.startswith(("#", ";")):
            key, value = (part.strip() for part in stripped.split("=", 1))
            result[key.lower()] = value
    return result


def prop_file(text):
    """The key=value lines of a property file (waydroid.prop)."""
    result = {}
    for line in text.splitlines():
        stripped = line.strip()
        if "=" in stripped and not stripped.startswith("#"):
            key, value = stripped.split("=", 1)
            result[key.strip()] = value.strip()
    return result


def getprop(text):
    result = {}
    for line in text.splitlines():
        match = GETPROP_LINE.fullmatch(line.strip())
        if match:
            result[match.group(1)] = match.group(2)
    return result


def fields_of(props):
    """{field: value of its first property or None}."""
    return {field: props.get(names[0]) or None for field, names in FIELDS.items()}


def partitions_of(props):
    """The partition values of a set of overrides: copies whose value is not
    their field's."""
    fields = fields_of(props)
    return {prop: props[prop] for prop in sorted(PARTITION_PROPS)
            if props.get(prop) and props[prop] != fields[PARTITION_PROPS[prop]]}


def managed(props):
    return {prop: props[prop] for names in FIELDS.values() for prop in names if props.get(prop)}


def status(cfg_text, session_text, getprop_text):
    """What the desktop shows:
    - configured: the saved field overrides (waydroid.cfg);
    - partitions: the saved partition values;
    - current: what the running Android reports (getprop);
    - pending: the saved overrides differ from those this Android start
      loaded (waydroid.prop, generated at the session start);
    - release: the Android version, which the fingerprint should name."""
    saved = managed(cfg_properties(cfg_text))
    props = getprop(getprop_text)
    return {"configured": fields_of(saved), "partitions": partitions_of(saved), "current": fields_of(props),
            "pending": saved != managed(prop_file(session_text)),
            "release": props.get("ro.build.version.release", "")}
