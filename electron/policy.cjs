const { resolve, sep } = require("node:path");

const METHODS = new Set([
  "snapshot",
  "apps",
  "settings",
  "save-settings",
  "logs",
  "start",
  "desktop",
  "stop",
  "restart",
  "install",
  "launch",
  "remove",
  "install-apk",
  "export-logs",
  "berberis-status",
  "berberis",
  "app-setting",
  "dexopt",
  "identity",
  "identity-status",
  "gpu-identity",
]);
const READS = new Set([
  "snapshot",
  "apps",
  "settings",
  "logs",
  "berberis-status",
  "identity-status",
]);
const PACKAGE = /^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+$/;
// Translation-cache requests: a fixed action vocabulary with enumerated values.
const BERBERIS = {
  mode: { mode: ["all", "selected"] },
  pause: {},
  resume: {},
  workers: { workers: [1, 2, 3, 4] },
  app: { package: PACKAGE, policy: ["on", "off", "default"] },
  clear: { package: PACKAGE, scope: ["aot", "jit", "all"], stop: "boolean" },
  rebuild: { package: PACKAGE },
  // The guest system libraries every ARM application loads.
  system: { value: ["on", "off"] },
  "system-rebuild": {},
  "system-clear": {},
  // berberis.fz_ignore globally and per application.
  fz: { value: ["ignore", "exact", "default"] },
  "fz-app": { package: PACKAGE, value: ["ignore", "exact", "default"] },
  // berberis.fast_nan globally; fp-app sets FZ and NaN handling of one app.
  nan: { value: ["ignore", "exact", "default"] },
  // berberis.fast_estimate globally; fp-app also sets it for one app.
  estimate: { value: ["ignore", "exact", "default"] },
  "fp-app": { package: PACKAGE, value: ["ignore", "exact", "default"] },
};

function validateBerberis(params) {
  const fields = BERBERIS[params.action];
  if (!fields || !Object.hasOwn(BERBERIS, params.action))
    throw new Error("无效的缓存操作");
  for (const key of Object.keys(params)) {
    if (key === "action") continue;
    const rule = fields[key];
    const value = params[key];
    if (!Object.hasOwn(fields, key)) throw new Error("无效的缓存操作参数");
    if (rule === "boolean" ? typeof value !== "boolean"
        : rule instanceof RegExp ? typeof value !== "string" || !rule.test(value)
        : !rule.includes(value))
      throw new Error("无效的缓存操作参数");
  }
  for (const key of Object.keys(fields))
    if (key !== "stop" && key !== "scope" && !Object.hasOwn(params, key))
      throw new Error("缓存操作缺少参数");
}

// Per-application Waydroid properties (app_props.py): GPU identity presets or
// custom:<vendor>|<renderer> in printable ASCII, touch compatibility, and the
// window size: empty, an aspect ratio W:H or a host window size WxH.
const GPU_IDENTITY = /^(?:|native|mali-g710|mali-g77|adreno-750|custom:[\x20-\x7b\x7d\x7e]+\|[\x20-\x7b\x7d\x7e]+)$/;

const WINDOW_RATIO = /^[1-9][0-9]?:[1-9][0-9]?$/;
const WINDOW_PIXELS = /^([1-9][0-9]{2,3})x([1-9][0-9]{2,3})$/;

function validWindowSize(value) {
  if (typeof value !== "string") return false;
  if (value === "" || WINDOW_RATIO.test(value)) return true;
  const size = WINDOW_PIXELS.exec(value);
  return (
    Boolean(size) &&
    +size[1] >= 320 &&
    +size[1] <= 7680 &&
    +size[2] >= 240 &&
    +size[2] <= 4320
  );
}

function validateAppSetting(params) {
  const keys = Object.keys(params).sort().join(",");
  if (keys !== "kind,package,value") throw new Error("无效的应用设置参数");
  if (typeof params.package !== "string" || !PACKAGE.test(params.package))
    throw new Error("无效的 Android 包名");
  const value = params.value;
  if (params.kind === "touch") {
    if (!["", "0", "1"].includes(value)) throw new Error("无效的触屏兼容设置");
  } else if (params.kind === "gpu") {
    if (typeof value !== "string" || value.length > 91 || !GPU_IDENTITY.test(value))
      throw new Error("无效的 GPU 标识");
  } else if (params.kind === "window") {
    if (!validWindowSize(value)) throw new Error("无效的窗口大小");
  } else throw new Error("无效的应用设置类型");
}

// The device identity overrides (identity.py checks each field's format):
// known fields, printable ASCII without "%", at most 200 characters.
const IDENTITY_FIELDS = new Set([
  "brand",
  "manufacturer",
  "model",
  "name",
  "device",
  "board",
  "soc_manufacturer",
  "soc_model",
  "fingerprint",
  "description",
  "display_id",
  "flavor",
  "type",
  "tags",
  "user",
  "host",
]);

const plainObject = (value) =>
  Boolean(value) && typeof value === "object" && !Array.isArray(value);
const identityValue = (value) =>
  typeof value === "string" &&
  value.length <= 200 &&
  /^[\x20-\x24\x26-\x7e]*$/.test(value);

// values: {field: value}; props: partition copies {ro.*: value} that differ
// from their field (identity.py checks which properties these may be).
function validateIdentity(params) {
  const keys = Object.keys(params).sort().join(",");
  if (!["values", "props,values"].includes(keys) || !plainObject(params.values))
    throw new Error("无效的设备身份参数");
  for (const [field, value] of Object.entries(params.values)) {
    if (!IDENTITY_FIELDS.has(field)) throw new Error("无效的设备身份字段");
    if (!identityValue(value)) throw new Error("无效的设备身份");
  }
  if (keys === "values") return;
  if (!plainObject(params.props)) throw new Error("无效的设备身份参数");
  for (const [name, value] of Object.entries(params.props))
    if (!/^ro\.[a-z0-9_]+(?:\.[a-z0-9_]+)+$/.test(name) || !identityValue(value))
      throw new Error("无效的设备身份分区值");
}

function trustedFrame(frame, window) {
  return Boolean(
    frame &&
    window &&
    frame === window.webContents.mainFrame &&
    frame.url === "waydroid://app/index.html",
  );
}

function assetPath(url, root) {
  let parsed, name;
  try {
    parsed = new URL(url);
    name = decodeURIComponent(parsed.pathname);
  } catch {
    return null;
  }
  if (parsed.protocol !== "waydroid:" || parsed.host !== "app" || parsed.search)
    return null;
  if (!/^\/(?:index\.html|assets\/[a-zA-Z0-9_.-]+\.(?:js|css))$/.test(name))
    return null;
  const path = resolve(root, "." + name);
  return path.startsWith(resolve(root) + sep) ? path : null;
}

function validate(method, params) {
  if (
    !METHODS.has(method) ||
    !params ||
    typeof params !== "object" ||
    Array.isArray(params)
  )
    throw new Error("无效操作");
  if (JSON.stringify(params).length > 16000) throw new Error("请求过长");
  if (
    ["launch", "remove"].includes(method) &&
    (Object.keys(params).some((key) => key !== "package") ||
      typeof params.package !== "string" ||
      !/^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+$/.test(params.package))
  )
    throw new Error("无效的 Android 包名");
  if (method === "berberis") validateBerberis(params);
  if (method === "app-setting") validateAppSetting(params);
  if (method === "identity") validateIdentity(params);
  if (
    method === "gpu-identity" &&
    (Object.keys(params).join(",") !== "value" ||
      typeof params.value !== "string" ||
      params.value.length > 91 ||
      !GPU_IDENTITY.test(params.value))
  )
    throw new Error("无效的 GPU 标识");
  // The renderer chooses software rendering and whether to use downloaded
  // images; the folder itself comes from the main process's dialog.
  if (
    method === "install" &&
    (Object.keys(params).some((key) => !["software", "local"].includes(key)) ||
      Object.values(params).some((value) => typeof value !== "boolean"))
  )
    throw new Error("无效的安装参数");
  if (
    ["berberis-status", "identity-status", "restart"].includes(method) &&
    Object.keys(params).length
  )
    throw new Error("无效操作");
  // The ART compilation of the applications: start or cancel, nothing else.
  if (
    method === "dexopt" &&
    (Object.keys(params).join(",") !== "action" ||
      !["start", "cancel"].includes(params.action))
  )
    throw new Error("无效的预编译操作");
}

module.exports = { METHODS, READS, trustedFrame, assetPath, validate };
