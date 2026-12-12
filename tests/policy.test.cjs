const { test } = require("node:test");
const assert = require("node:assert/strict");
const { READS, assetPath, trustedFrame, validate } = require("../electron/policy.cjs");

test("only bundled assets are readable through the custom scheme", () => {
  assert.equal(
    assetPath("waydroid://app/index.html", "/shell/build/ui"),
    "/shell/build/ui/index.html",
  );
  assert.equal(
    assetPath("waydroid://app/assets/index-ABC.js", "/shell/build/ui"),
    "/shell/build/ui/assets/index-ABC.js",
  );
  for (const url of [
    "file:///etc/passwd",
    "waydroid://evil/index.html",
    "waydroid://app/%2e%2e/etc/passwd",
    "waydroid://app/assets/%2fetc%2fpasswd",
    "waydroid://app/index.html?file=/etc/passwd",
    "waydroid://app/src/main.jsx",
  ])
    assert.equal(assetPath(url, "/shell/build/ui"), null);
});
test("IPC rejects other frames and origins", () => {
  const frame = { url: "waydroid://app/index.html" };
  const window = { webContents: { mainFrame: frame } };
  assert.equal(trustedFrame(frame, window), true);
  assert.equal(trustedFrame({ url: frame.url }, window), false);
  frame.url = "https://example.com";
  assert.equal(trustedFrame(frame, window), false);
});
test("no generic command or shell is callable", () => {
  for (const method of ["shell", "exec", "open-url", "__proto__"])
    assert.throws(() => validate(method, {}));
  // The removed tab workspace: no private display, video or window control.
  for (const method of ["tabs-start", "tabs-state", "tabs-focus", "tabs-close", "tabs-video", "shutdown"])
    assert.throws(() => validate(method, {}));
  for (const method of ["start", "desktop", "stop"])
    assert.doesNotThrow(() => validate(method, {}));
  for (const name of ["-h", "com.app;id", "../secret", null, 13])
    assert.throws(() => validate("launch", { package: name }));
  assert.doesNotThrow(() =>
    validate("launch", { package: "com.android.settings" }),
  );
});
test("per-application settings accept only the property contracts", () => {
  for (const params of [
    { package: "com.a.b", kind: "touch", value: "" },
    { package: "com.a.b", kind: "touch", value: "1" },
    { package: "com.a.b", kind: "touch", value: "0" },
    { package: "com.a.b", kind: "gpu", value: "" },
    { package: "com.a.b", kind: "gpu", value: "adreno-750" },
    { package: "com.a.b", kind: "gpu", value: "mali-g710" },
    { package: "com.a.b", kind: "gpu", value: "mali-g77" },
    { package: "com.a.b", kind: "gpu", value: "custom:Qualcomm|Adreno (TM) 740" },
    { package: "com.a.b", kind: "window", value: "" },
    { package: "com.a.b", kind: "window", value: "16:9" },
    { package: "com.a.b", kind: "window", value: "9:20" },
    { package: "com.a.b", kind: "window", value: "1280x720" },
    { package: "com.a.b", kind: "window", value: "7680x4320" },
    { package: "com.a.b", kind: "window", value: "320x240" },
  ])
    assert.doesNotThrow(() => validate("app-setting", params), JSON.stringify(params));
  for (const params of [
    {},
    { package: "com.a.b", kind: "touch" },
    { package: "com.a.b", kind: "touch", value: "true" },
    { package: "com.a.b", kind: "touch", value: "1", extra: 1 },
    { package: "-h", kind: "touch", value: "1" },
    { package: "com.a.b;id", kind: "gpu", value: "" },
    { package: "com.a.b", kind: "prop", value: "1" },
    { package: "com.a.b", kind: "gpu", value: "mali" },
    { package: "com.a.b", kind: "gpu", value: "custom:A|B|C" },
    { package: "com.a.b", kind: "gpu", value: "custom:A|" },
    { package: "com.a.b", kind: "gpu", value: "custom:A\n|B" },
    { package: "com.a.b", kind: "gpu", value: "custom:" + "a".repeat(80) + "|bbbb" },
    { package: "com.a.b", kind: "gpu", value: 1 },
    { package: "com.a.b", kind: "window", value: "16:0" },
    { package: "com.a.b", kind: "window", value: "0:9" },
    { package: "com.a.b", kind: "window", value: "100:9" },
    { package: "com.a.b", kind: "window", value: "1280X720" },
    { package: "com.a.b", kind: "window", value: "1280x720x1" },
    { package: "com.a.b", kind: "window", value: "319x720" },
    { package: "com.a.b", kind: "window", value: "1280x239" },
    { package: "com.a.b", kind: "window", value: "7681x720" },
    { package: "com.a.b", kind: "window", value: "01280x720" },
    { package: "com.a.b", kind: "window", value: " 16:9" },
    { package: "com.a.b", kind: "window", value: 16 },
  ])
    assert.throws(() => validate("app-setting", params), JSON.stringify(params));
});
test("translation-cache requests use a fixed vocabulary", () => {
  for (const params of [
    { action: "mode", mode: "selected" },
    { action: "pause" },
    { action: "resume" },
    { action: "workers", workers: 3 },
    { action: "app", package: "com.miHoYo.ys", policy: "off" },
    { action: "clear", package: "com.a.b", scope: "jit", stop: true },
    { action: "clear", package: "com.a.b" },
    { action: "rebuild", package: "com.a.b" },
    { action: "system", value: "off" },
    { action: "system-rebuild" },
    { action: "system-clear" },
    { action: "fz", value: "exact" },
    { action: "fz", value: "default" },
    { action: "fz-app", package: "com.miHoYo.ys", value: "ignore" },
    { action: "nan", value: "exact" },
    { action: "estimate", value: "default" },
    { action: "fp-app", package: "com.miHoYo.ys", value: "default" },
  ])
    assert.doesNotThrow(() => validate("berberis", params), JSON.stringify(params));
  for (const params of [
    {},
    { action: "shell" },
    { action: "__proto__" },
    { action: "toString" },
    { action: "mode", mode: "fast" },
    { action: "mode" },
    { action: "pause", extra: 1 },
    { action: "workers" },
    { action: "workers", workers: 0 },
    { action: "workers", workers: 5 },
    { action: "workers", workers: "2" },
    { action: "app", package: "com.a.b", policy: "maybe" },
    { action: "app", package: "-rf", policy: "on" },
    { action: "app", policy: "on" },
    { action: "clear", package: "com.a.b;id" },
    { action: "clear", package: "com.a.b", scope: "everything" },
    { action: "clear", package: "com.a.b", stop: "yes" },
    { action: "rebuild", package: ["com.a.b"] },
    { action: "rebuild", package: "system" },
    { action: "system" },
    { action: "system", value: "default" },
    { action: "system-rebuild", package: "com.a.b" },
    { action: "system-clear", scope: "jit" },
    { action: "fz" },
    { action: "fz", value: "fast" },
    { action: "fz", value: "exact", package: "com.a.b" },
    { action: "fz-app", value: "exact" },
    { action: "fz-app", package: "com.a.b;id", value: "exact" },
    { action: "nan", value: "fast" },
    { action: "estimate", value: "on" },
    { action: "estimate", package: "com.a.b", value: "exact" },
    { action: "fp-app", value: "exact" },
    { action: "fp-app", package: "com.a.b", value: "exact", extra: 1 },
  ])
    assert.throws(() => validate("berberis", params), JSON.stringify(params));
  assert.doesNotThrow(() => validate("berberis-status", {}));
  assert.throws(() => validate("berberis-status", { command: "id" }));
});
test("the renderer never names the folder of downloaded images", () => {
  for (const params of [{}, { software: true }, { software: false, local: true }])
    assert.doesNotThrow(() => validate("install", params));
  for (const params of [
    { images: "/home/user/Downloads" },
    { software: true, local: "true" },
    { local: 1 },
    { software: false, path: "/tmp" },
  ])
    assert.throws(() => validate("install", params), /无效的安装参数/);
});

test("only the main process asks for a restart before a launch", () => {
  assert.throws(() =>
    validate("launch", { package: "org.lineageos.jelly", restart: true }),
  );
  assert.throws(() =>
    validate("remove", { package: "org.lineageos.jelly", restart: true }),
  );
  assert.doesNotThrow(() => validate("launch", { package: "org.lineageos.jelly" }));
});
test("the ART compilation takes only start or cancel", () => {
  for (const action of ["start", "cancel"])
    assert.doesNotThrow(() => validate("dexopt", { action }));
  for (const params of [
    {},
    { action: "status" },
    { action: "run" },
    { action: "start", package: "com.example.app" },
    { action: ["start"] },
  ])
    assert.throws(() => validate("dexopt", params), /预编译/);
});
test("device identity requests carry known fields with plain values", () => {
  assert.doesNotThrow(() =>
    validate("identity", { values: { brand: "Example", model: "EX-2000 Pro" } }),
  );
  assert.doesNotThrow(() => validate("identity", { values: {} }));
  for (const params of [
    {},
    { values: [] },
    { values: null },
    { values: { serial: "123" } },
    { values: { brand: 3 } },
    { values: { brand: "50%" } },
    { values: { brand: "小米" } },
    { values: { brand: "a\nb" } },
    { values: { brand: "x".repeat(201) } },
    { values: { brand: "Example" }, extra: true },
  ])
    assert.throws(() => validate("identity", params), JSON.stringify(params));
});
test("partition values and the device-wide GPU identity are checked", () => {
  assert.doesNotThrow(() =>
    validate("identity", {
      values: { brand: "Example" },
      props: { "ro.product.system.model": "Generic System", "ro.vendor.build.fingerprint": "a/b/c:14/X/1:user/release-keys" },
    }),
  );
  for (const props of [[], null, { "persist.sys.x": "1" }, { "ro.product.system.model": "50%" }, { "ro.": "x" }])
    assert.throws(() => validate("identity", { values: {}, props }), JSON.stringify(props));
  for (const value of ["", "mali-g710", "adreno-750", "custom:Qualcomm|Adreno (TM) 840"])
    assert.doesNotThrow(() => validate("gpu-identity", { value }), value);
  for (const params of [{}, { value: "mali" }, { value: 1 }, { value: "", package: "com.a.b" }])
    assert.throws(() => validate("gpu-identity", params), JSON.stringify(params));
});
test("the saved identity is a read without parameters", () => {
  assert.ok(READS.has("identity-status"));
  assert.doesNotThrow(() => validate("identity-status", {}));
  assert.throws(() => validate("identity-status", { full: true }));
  assert.ok(!READS.has("identity"));
});
test("a restart takes no parameters and is a mutation", () => {
  assert.doesNotThrow(() => validate("restart", {}));
  assert.throws(() => validate("restart", { desktop: true }));
  assert.ok(!READS.has("restart"));
});
