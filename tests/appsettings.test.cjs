const { test } = require("node:test");
const assert = require("node:assert/strict");

test("GPU identity values round-trip and custom names are validated", async () => {
  const { gpuChoice, gpuLabel, customGpuError, customGpuValue } = await import(
    "../ui/src/appsettings.mjs"
  );
  assert.deepEqual(gpuChoice(""), { mode: "", vendor: "", renderer: "" });
  assert.equal(gpuChoice("mali-g77").mode, "mali-g77");
  assert.equal(gpuChoice("mali-g710").mode, "mali-g710");
  assert.equal(gpuLabel("mali-g710"), "Mali-G710");
  assert.deepEqual(gpuChoice("custom:Qualcomm|Adreno (TM) 740"), {
    mode: "custom",
    vendor: "Qualcomm",
    renderer: "Adreno (TM) 740",
  });
  assert.equal(gpuLabel(""), "");
  assert.equal(gpuLabel("adreno-750"), "Adreno 750");
  assert.equal(gpuLabel("custom:Qualcomm|Adreno (TM) 740"), "Adreno (TM) 740");
  assert.equal(customGpuValue("ARM", "Mali-G78"), "custom:ARM|Mali-G78");
  assert.equal(customGpuError("ARM", "Mali-G78"), "");
  for (const [vendor, renderer] of [
    ["", "x"],
    ["x", ""],
    [" ARM", "x"],
    ["A|B", "x"],
    ["ARM", "马里"],
    ["a".repeat(42), "b".repeat(42)],
  ])
    assert.notEqual(customGpuError(vendor, renderer), "", `${vendor} / ${renderer}`);
  assert.equal(customGpuError("a".repeat(41), "b".repeat(42)), "");
});

test("touch compatibility follows the override, then the legacy list", async () => {
  const { legacyTouchMatches, touchState } = await import("../ui/src/appsettings.mjs");
  const list = "com.kurogame.mingchao,com.blizzard.*,com.tencent.tmgp.sgame";
  assert.equal(legacyTouchMatches("com.blizzard.wtcg.hearthstone", list), true);
  assert.equal(legacyTouchMatches("com.kurogame.mingchao", list), true);
  assert.equal(legacyTouchMatches("com.kurogame.mingchaox", list), false);
  // "." is literal, not "any character".
  assert.equal(legacyTouchMatches("comXtencentXtmgpXsgame", list), false);
  assert.equal(legacyTouchMatches("com.a.b", ""), false);
  const props = { touch: { "com.a.b": "1", "com.blizzard.x": "0" }, touch_legacy: list };
  assert.deepEqual(touchState(props, "com.a.b"), { override: "1", legacy: false, enabled: true });
  assert.deepEqual(touchState(props, "com.blizzard.x"), { override: "0", legacy: true, enabled: false });
  assert.deepEqual(touchState(props, "com.blizzard.y"), { override: "", legacy: true, enabled: true });
  assert.equal(touchState(undefined, "com.a.b").enabled, false);
});

test("tiles show only non-default settings", async () => {
  const { appTags } = await import("../ui/src/appsettings.mjs");
  const props = {
    touch: { "com.a.b": "1" },
    touch_legacy: "",
    gpu_identity: { "com.a.b": "mali-g77" },
  };
  assert.deepEqual(
    appTags({
      packageName: "com.a.b",
      row: { policy: "on", jobs: 37, published: 36 },
      props,
      fp: "exact",
      mode: "selected",
    }),
    ["AOT 选中", "AOT 36/37", "精确浮点", "触屏兼容", "GPU Mali-G77"],
  );
  assert.deepEqual(appTags({ packageName: "com.c.d", row: undefined, props, fp: "default" }), []);
});

test("window sizes read as presets or custom sizes and are validated", async () => {
  const { WINDOW_CHOICES, windowChoice, windowLabel, customWindowError, customWindowValue, appTags } =
    await import("../ui/src/appsettings.mjs");
  const keys = WINDOW_CHOICES.map(([key]) => key);
  assert.deepEqual(keys, ["", "16:9", "16:10", "4:3", "3:4", "20:9", "9:20", "9:16", "custom"]);
  // Every drawn shape matches its ratio.
  for (const [key, , , shape] of WINDOW_CHOICES)
    if (shape) assert.equal(`${shape[0]}:${shape[1]}`, key);
  assert.deepEqual(windowChoice(""), { mode: "", width: "", height: "" });
  assert.deepEqual(windowChoice("9:20"), { mode: "9:20", width: "", height: "" });
  assert.deepEqual(windowChoice("1280x720"), { mode: "custom", width: "1280", height: "720" });
  assert.equal(windowChoice("21:9").mode, "custom");
  assert.equal(windowLabel(""), "");
  assert.equal(windowLabel("16:10"), "16:10");
  assert.equal(windowLabel("1600x900"), "1600×900");
  assert.equal(customWindowValue("1280", "0720"), "1280x720");
  assert.equal(customWindowError("1280", "720"), "");
  for (const [width, height] of [["", "720"], ["1280", ""], ["319", "720"], ["7681", "720"], ["1280", "239"], ["1280", "4321"], ["12.5", "720"]])
    assert.notEqual(customWindowError(width, height), "", `${width} x ${height}`);
  assert.deepEqual(
    appTags({ packageName: "com.a.b", props: { window_size: { "com.a.b": "1280x720" } } }),
    ["窗口 1280×720"],
  );
});
