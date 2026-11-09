const { resolve, sep } = require("node:path");

const METHODS = new Set([
  "snapshot",
  "apps",
  "settings",
  "save-settings",
  "logs",
  "start",
  "stop",
  "install",
  "launch",
  "remove",
  "install-apk",
  "export-logs",
  "tabs-start",
  "tabs-state",
  "tabs-focus",
  "tabs-close",
]);
const READS = new Set(["snapshot", "apps", "settings", "logs", "tabs-state"]);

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
    ["tabs-focus", "tabs-close"].includes(method) &&
    (!Number.isSafeInteger(params.id) || params.id < 1)
  )
    throw new Error("无效窗口编号");
  if (
    ["launch", "remove"].includes(method) &&
    (typeof params.package !== "string" ||
      !/^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+$/.test(params.package))
  )
    throw new Error("无效的 Android 包名");
}

module.exports = { METHODS, READS, trustedFrame, assetPath, validate };
