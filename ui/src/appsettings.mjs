// Pure helpers of the per-application settings (no React), shared by the app
// center and its tests. The property contracts are in app_props.py.

// persist.waydroid.gpu_identity.<package>: the GPU an app sees, as the GL
// vendor/renderer and as the Vulkan device (the image's RADV reads it too).
export const GPU_CHOICES = [
  ["", "跟随全局", "不单独设置：使用“设置 → 设备身份”里的全局 GPU 标识，没有全局值时报告真实 GPU"],
  ["native", "真实 GPU", "报告这台机器真实的 GPU，其他驱动兼容设置照常生效"],
  ["mali-g710", "Mali-G710", "ARM / Mali-G710"],
  ["mali-g77", "Mali-G77", "ARM / Mali-G77MC9"],
  ["adreno-750", "Adreno 750", "Qualcomm / Adreno (TM) 750"],
  ["custom", "自定义", "自己填写厂商和渲染器名称"],
];

const GPU_NAMES = {
  native: "真实 GPU",
  "mali-g710": "Mali-G710",
  "mali-g77": "Mali-G77",
  "adreno-750": "Adreno 750",
};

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

// persist.waydroid.window_size.<package>: the window an app opens in. A ratio
// gets the largest window of that shape within 80% of the screen (Android
// computes it, so it follows the monitor); custom is a size in logical pixels.
// [value, label, use, [width, height] of the shape drawn for it]
export const WINDOW_CHOICES = [
  ["", "默认", "由 Android 决定：上次的大小，或应用自己声明的大小", null],
  ["16:9", "16:9", "电脑、电视横屏", [16, 9]],
  ["16:10", "16:10", "笔记本、平板横屏", [16, 10]],
  ["4:3", "4:3", "平板横屏", [4, 3]],
  ["3:4", "3:4", "平板竖屏", [3, 4]],
  ["20:9", "20:9", "手机横屏，适合手机横屏游戏", [20, 9]],
  ["9:20", "9:20", "手机竖屏（现在的主流手机）", [9, 20]],
  ["9:16", "9:16", "手机竖屏（较早的手机）", [9, 16]],
  ["custom", "自定义", "自己填写宽和高", null],
];

const WINDOW_PRESETS = new Set(WINDOW_CHOICES.map(([key]) => key).filter((key) => key && key !== "custom"));
const WINDOW_PIXELS = /^(\d+)x(\d+)$/;

// {mode, width, height} of a stored value; a size or an unknown ratio reads as custom.
export function windowChoice(value) {
  const text = String(value || "");
  if (!text) return { mode: "", width: "", height: "" };
  if (WINDOW_PRESETS.has(text)) return { mode: text, width: "", height: "" };
  const size = WINDOW_PIXELS.exec(text);
  return { mode: "custom", width: size ? size[1] : "", height: size ? size[2] : "" };
}

export function windowLabel(value) {
  const text = String(value || "");
  const size = WINDOW_PIXELS.exec(text);
  return size ? `${size[1]}×${size[2]}` : text;
}

// "" when width and height make a valid custom size, else the reason.
export function customWindowError(width, height) {
  if (!/^\d+$/.test(String(width)) || !/^\d+$/.test(String(height))) return "请填写宽和高（整数，逻辑像素）";
  if (Number(width) < 320 || Number(width) > 7680) return "宽应在 320–7680 之间";
  if (Number(height) < 240 || Number(height) > 4320) return "高应在 240–4320 之间";
  return "";
}

export const customWindowValue = (width, height) => `${Number(width)}x${Number(height)}`;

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
    const size = windowLabel(props.window_size?.[packageName]);
    if (size) tags.push(`窗口 ${size}`);
  }
  return tags;
}
