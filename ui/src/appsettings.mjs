// Pure helpers of the per-application settings (no React), shared by the app
// center and its tests. The property contracts are in app_props.py.

// persist.waydroid.gpu_identity.<package>: the GL vendor/renderer an app sees.
export const GPU_CHOICES = [
  ["", "默认规则", "使用 Mesa 现有的兼容规则（包括原神国服的配置）"],
  ["native", "真实 GPU", "报告这台机器真实的 GPU 名称，其他驱动兼容设置照常生效"],
  ["mali-g77", "Mali-G77", "ARM / Mali-G77MC9"],
  ["adreno-750", "Adreno 750", "Qualcomm / Adreno (TM) 750"],
  ["custom", "自定义", "自己填写 GL 厂商和渲染器名称"],
];

const GPU_NAMES = { native: "真实 GPU", "mali-g77": "Mali-G77", "adreno-750": "Adreno 750" };

// {mode, vendor, renderer} of a stored value; unknown values read as custom.
export function gpuChoice(value) {
  const text = String(value || "");
  if (!text) return { mode: "", vendor: "", renderer: "" };
  if (GPU_NAMES[text]) return { mode: text, vendor: "", renderer: "" };
  const body = text.startsWith("custom:") ? text.slice("custom:".length) : text;
  const [vendor = "", renderer = ""] = body.split("|");
  return { mode: "custom", vendor, renderer };
}

export function gpuLabel(value) {
  const choice = gpuChoice(value);
  if (!choice.mode) return "";
  return choice.mode === "custom" ? choice.renderer || "自定义" : GPU_NAMES[choice.mode];
}

// "" when vendor and renderer make a valid custom value, else the reason.
export function customGpuError(vendor, renderer) {
  for (const [name, text] of [["厂商", vendor], ["渲染器", renderer]]) {
    if (!text) return `请填写${name}名称`;
    if (text !== text.trim()) return `${name}名称首尾不能有空格`;
    if (!/^[\x20-\x7b\x7d\x7e]+$/.test(text)) return `${name}名称只能使用可打印的 ASCII 字符，不能含“|”`;
  }
  if (vendor.length + renderer.length > 83) return "厂商和渲染器名称合计不能超过 83 个字符";
  return "";
}

export const customGpuValue = (vendor, renderer) => `custom:${vendor}|${renderer}`;

// The legacy persist.waydroid.fake_touch list: comma-separated package names
// where "*" matches any text (Android SIMPLE_GLOB as Waydroid uses it).
export function legacyTouchMatches(packageName, list) {
  return String(list || "")
    .split(",")
    .filter(Boolean)
    .some((pattern) => {
      const regex = pattern
        .split("*")
        .map((part) => part.replace(/[.+?^${}()|[\]\\]/g, "\\$&"))
        .join(".*");
      return new RegExp(`^${regex}$`).test(packageName);
    });
}

// The app's touch override ("", "0", "1") and whether mouse input becomes
// touch input for it.
export function touchState(props, packageName) {
  const override = props?.touch?.[packageName] || "";
  const legacy = legacyTouchMatches(packageName, props?.touch_legacy);
  return { override, legacy, enabled: override === "1" || (override === "" && legacy) };
}

// Short tags of an app's non-default settings for its tile.
export function appTags({ packageName, row, props, fp, mode }) {
  const tags = [];
  if (row?.policy === "on") tags.push(mode === "selected" ? "AOT 选中" : "AOT 优先");
  else if (row?.policy === "off") tags.push("AOT 关闭");
  if (row?.jobs) tags.push(`AOT ${row.published}/${row.jobs}`);
  if (fp === "ignore") tags.push("快速浮点");
  else if (fp === "exact") tags.push("精确浮点");
  else if (fp === "custom") tags.push("浮点已改");
  if (packageName && props) {
    if (touchState(props, packageName).enabled) tags.push("触屏兼容");
    const gpu = gpuLabel(props.gpu_identity?.[packageName]);
    if (gpu) tags.push(`GPU ${gpu}`);
  }
  return tags;
}
