// Pure helpers of the device identity panel (no React), shared with its tests.
// The property contract (which properties a field sets, the format rules) is
// in identity.py; fieldError() repeats its rules for immediate feedback.
import { IDENTITY_PRESETS } from "./identity-presets.mjs";

export { IDENTITY_PRESETS };

// [group, [[field, label, what apps read]]]
export const IDENTITY_GROUPS = [
  [
    "产品",
    [
      ["brand", "品牌", "Build.BRAND"],
      ["manufacturer", "厂商", "Build.MANUFACTURER"],
      ["model", "型号", "Build.MODEL"],
      ["name", "产品名", "Build.PRODUCT"],
      ["device", "设备代号", "Build.DEVICE"],
      ["board", "主板", "Build.BOARD"],
      ["soc_manufacturer", "SoC 厂商", "Build.SOC_MANUFACTURER"],
      ["soc_model", "SoC 型号", "Build.SOC_MODEL"],
    ],
  ],
  [
    "构建",
    [
      ["fingerprint", "Fingerprint", "Build.FINGERPRINT"],
      ["description", "构建描述", "ro.build.description"],
      ["display_id", "版本号", "Build.DISPLAY"],
      ["flavor", "构建风味", "ro.build.flavor"],
      ["type", "构建类型", "Build.TYPE"],
      ["tags", "构建标签", "Build.TAGS"],
      ["user", "构建用户", "Build.USER"],
      ["host", "构建主机", "Build.HOST"],
    ],
  ],
];
export const IDENTITY_FIELDS = IDENTITY_GROUPS.flatMap(([, fields]) => fields.map(([field]) => field));
const LABELS = Object.fromEntries(
  IDENTITY_GROUPS.flatMap(([, fields]) => fields.map(([field, label]) => [field, label])),
);

const partitions = (name) => [`ro.product.${name}`, `ro.product.vendor.${name}`, `ro.product.system.${name}`];
// Where an import finds each field: the property Build reads, then copies.
const SOURCES = {
  brand: partitions("brand"),
  manufacturer: partitions("manufacturer"),
  model: partitions("model"),
  name: partitions("name"),
  device: partitions("device"),
  board: ["ro.product.board"],
  soc_manufacturer: ["ro.soc.manufacturer"],
  soc_model: ["ro.soc.model"],
  fingerprint: ["ro.build.fingerprint", "ro.vendor.build.fingerprint", "ro.system.build.fingerprint"],
  description: ["ro.build.description"],
  display_id: ["ro.build.display.id"],
  flavor: ["ro.build.flavor"],
  type: ["ro.build.type"],
  tags: ["ro.build.tags"],
  user: ["ro.build.user"],
  host: ["ro.build.host"],
};

const TEXT = /^[\x20-\x24\x26-\x7e]+$/;
const CODENAME = /^[A-Za-z0-9][A-Za-z0-9_.+-]*$/;
const TAGS = /^[a-z0-9-]+(?:,[a-z0-9-]+)*$/;
const PART = "[\\x21-\\x24\\x26-\\x2e\\x30-\\x39\\x3b-\\x7e]+";
// brand/name/device:release/id/incremental:type/tags
const FINGERPRINT = new RegExp(`^(${PART})/(${PART})/(${PART}):(${PART})/(${PART})/(${PART}):(${PART})/(${PART})$`);
const HAL_NAMES = new Set([
  "default", "waydroid", "v4l2", "minigbm_gbm_mesa", "drm_minigbm", "mesa", "intel", "lvp", "pastel",
  "radeon", "virtio", "unknown",
]);

// "" when `value` is valid for `field` (empty means the image's value).
export function fieldError(field, value) {
  const text = String(value ?? "");
  if (!text) return "";
  const label = LABELS[field] || field;
  if (text.length > 200) return `${label}不能超过 200 个字符`;
  if (!TEXT.test(text) || text !== text.trim())
    return `${label}只能使用可打印的 ASCII 字符（不含 %），首尾不能有空格`;
  if (["name", "device", "board"].includes(field) && !CODENAME.test(text))
    return `${label}只能包含字母、数字和 _ . + -`;
  if (field === "board" && HAL_NAMES.has(text.toLowerCase()))
    return `主板不能是 ${text}：镜像按这个名字查找硬件模块`;
  if (field === "type" && !["user", "userdebug", "eng"].includes(text))
    return "构建类型只能是 user、userdebug 或 eng";
  if (field === "tags" && !TAGS.test(text)) return "构建标签的格式应类似 release-keys";
  if (field === "fingerprint" && !FINGERPRINT.test(text))
    return "Fingerprint 的格式应为 品牌/产品名/代号:版本/构建号/增量:类型/标签";
  return "";
}

// The properties in `getprop` output ([key]: [value]) or a build.prop (key=value).
export function parseProps(text) {
  const props = {};
  for (const raw of String(text || "").split(/\r?\n/)) {
    const line = raw.trim();
    const getprop = /^\[([^\]]+)\]: \[(.*)\]$/.exec(line);
    if (getprop) props[getprop[1]] = getprop[2];
    else if (line && !line.startsWith("#") && line.includes("=")) {
      const at = line.indexOf("=");
      props[line.slice(0, at).trim()] = line.slice(at + 1).trim();
    }
  }
  return props;
}

// {values, found}: the identity fields of a phone's properties. Fields the
// text does not have stay empty (the image's value).
export function importIdentity(text) {
  const props = parseProps(text);
  const values = {};
  let found = 0;
  for (const field of IDENTITY_FIELDS) {
    const source = SOURCES[field].find((name) => props[name]);
    values[field] = source ? props[source] : "";
    if (source) found++;
  }
  return { values, found };
}

// The non-empty values, as the helper takes them.
export function identityRequest(values) {
  return Object.fromEntries(IDENTITY_FIELDS.filter((field) => values?.[field]).map((field) => [field, values[field]]));
}

// The form's values for the saved overrides (null: not set).
export function identityDraft(configured) {
  return Object.fromEntries(IDENTITY_FIELDS.map((field) => [field, configured?.[field] || ""]));
}

export const sameIdentity = (a, b) =>
  IDENTITY_FIELDS.every((field) => (a?.[field] || "") === (b?.[field] || ""));

// Where the identity Android would report (the form's values, else what it
// reports now) contradicts itself.
export function identityWarnings(values, current, release) {
  const value = (field) => values?.[field] || current?.[field] || "";
  const warnings = [];
  const fingerprint = FINGERPRINT.exec(value("fingerprint"));
  if (fingerprint) {
    const [, brand, name, device, version, , , type, tags] = fingerprint;
    for (const [field, part] of [["brand", brand], ["name", name], ["device", device], ["type", type], ["tags", tags]])
      if (value(field) && value(field) !== part)
        warnings.push(`Fingerprint 里的${LABELS[field]}是 ${part}，${LABELS[field]}字段是 ${value(field)}`);
    if (release && version !== release)
      warnings.push(`Fingerprint 里的 Android 版本是 ${version}，这个系统是 Android ${release}`);
  }
  const description = value("description").split(" ");
  if (description[0] && value("type") && !description[0].endsWith("-" + value("type")))
    warnings.push(`构建描述的开头 ${description[0]} 和构建类型 ${value("type")} 不一致`);
  if (description.length > 1 && value("tags") && description.at(-1) !== value("tags"))
    warnings.push(`构建描述的结尾 ${description.at(-1)} 和构建标签 ${value("tags")} 不一致`);
  if (value("flavor") && value("type") && !value("flavor").endsWith("-" + value("type")))
    warnings.push(`构建风味 ${value("flavor")} 和构建类型 ${value("type")} 不一致`);
  return warnings;
}

// The field a partition copy belongs to (identity.py PARTITION_PROPS).
export function partitionField(prop) {
  if (prop === "ro.build.product") return "device";
  const product = /^ro\.product\.[a-z_]+\.(brand|manufacturer|model|name|device)$/.exec(prop);
  if (product) return product[1];
  const build = /^ro\.[a-z_]+\.build\.(fingerprint|type|tags)$/.exec(prop);
  return build ? build[1] : null;
}

// Partition values without those of `field` (they follow an edited field).
export function dropPartitions(partitions, field) {
  return Object.fromEntries(Object.entries(partitions || {}).filter(([prop]) => partitionField(prop) !== field));
}

export const samePartitions = (a, b) => {
  const left = Object.entries(a || {}).filter(([, value]) => value);
  const right = Object.entries(b || {}).filter(([, value]) => value);
  return left.length === right.length && left.every(([prop, value]) => b[prop] === value);
};

// {draft, partitions, gpu} of a preset.
export function presetState(preset) {
  return { draft: identityDraft(preset.fields), partitions: { ...preset.props }, gpu: preset.gpu };
}

// The preset the form equals, if any.
export function matchingPreset(draft, partitions) {
  return IDENTITY_PRESETS.find(
    (preset) => sameIdentity(draft, preset.fields) && samePartitions(partitions, preset.props),
  );
}

// The device-wide GPU identity choices: the per-app presets without "native"
// and "follow", with "" as the real GPU.
export const GLOBAL_GPU_CHOICES = [
  ["", "真实 GPU", "报告这台机器真实的 GPU"],
  ["mali-g710", "Mali-G710", "ARM / Mali-G710"],
  ["mali-g77", "Mali-G77", "ARM / Mali-G77MC9"],
  ["adreno-750", "Adreno 750", "Qualcomm / Adreno (TM) 750"],
  ["custom", "自定义", "自己填写厂商和渲染器名称"],
];
