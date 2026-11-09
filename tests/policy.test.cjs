const { test } = require("node:test");
const assert = require("node:assert/strict");
const { assetPath, trustedFrame, validate } = require("../electron/policy.cjs");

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
  for (const method of ["tabs-video", "shutdown"])
    assert.throws(() => validate(method, {}));
  for (const id of [true, "1] exec id", -1, 0, 2 ** 54])
    assert.throws(() => validate("tabs-focus", { id }));
  for (const name of ["-h", "com.app;id", "../secret", null, 13])
    assert.throws(() => validate("launch", { package: name }));
  assert.doesNotThrow(() =>
    validate("launch", { package: "com.android.settings" }),
  );
});
