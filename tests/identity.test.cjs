const { test } = require("node:test");
const assert = require("node:assert/strict");

// A made-up phone in the formats `adb shell getprop` prints.
const GETPROP = `[ro.product.brand]: [Example]
[ro.product.manufacturer]: [Example Inc]
[ro.product.model]: [EX-2000 Pro]
[ro.product.name]: [sample_cn]
[ro.product.device]: [sample]
[ro.product.board]: [sampleboard]
[ro.soc.manufacturer]: [QTI]
[ro.soc.model]: [SM8650]
[ro.build.fingerprint]: [Example/sample_cn/sample:16/BP2A.250605.031/1234567:user/release-keys]
[ro.build.description]: [sample_cn-user 16 BP2A.250605.031 1234567 release-keys]
[ro.build.display.id]: [BP2A.250605.031]
[ro.build.flavor]: [sample_cn-user]
[ro.build.type]: [user]
[ro.build.tags]: [release-keys]
[ro.build.user]: [builder]
[ro.build.host]: [build-host-01]
[ro.serialno]: [ABC123]
[persist.radio.imei]: [000000000000000]`;

test("a phone's getprop output fills every field and nothing else", async () => {
  const { importIdentity, identityRequest, IDENTITY_FIELDS } = await import("../ui/src/identity.mjs");
  const { values, found } = importIdentity(GETPROP);
  assert.equal(found, IDENTITY_FIELDS.length);
  assert.equal(values.model, "EX-2000 Pro");
  assert.equal(values.fingerprint, "Example/sample_cn/sample:16/BP2A.250605.031/1234567:user/release-keys");
  assert.deepEqual(Object.keys(identityRequest(values)), IDENTITY_FIELDS);
  assert.ok(!JSON.stringify(values).includes("ABC123"));
  // build.prop lines and partition copies also count.
  const partial = importIdentity("# comment\nro.product.vendor.brand=Example\nro.build.tags = release-keys\n");
  assert.equal(partial.found, 2);
  assert.equal(partial.values.brand, "Example");
  assert.equal(partial.values.tags, "release-keys");
  assert.equal(partial.values.model, "");
  assert.deepEqual(identityRequest(partial.values), { brand: "Example", tags: "release-keys" });
  assert.equal(importIdentity("hello").found, 0);
});

test("field rules match the helper's", async () => {
  const { fieldError } = await import("../ui/src/identity.mjs");
  for (const [field, value] of [
    ["brand", "Example"],
    ["brand", ""],
    ["model", "EX-2000 Pro"],
    ["board", "sampleboard"],
    ["type", "userdebug"],
    ["tags", "dev-keys,test"],
    ["fingerprint", "Example/sample_cn/sample:16/BP2A.250605.031/1234567:user/release-keys"],
  ])
    assert.equal(fieldError(field, value), "", `${field}=${value}`);
  for (const [field, value] of [
    ["brand", "50%"],
    ["brand", " Example"],
    ["brand", "小米"],
    ["model", "x".repeat(201)],
    ["device", "two words"],
    ["board", "default"],
    ["board", "Waydroid"],
    ["type", "debug"],
    ["tags", "Release Keys"],
    ["fingerprint", "Example/sample:16/BP2A/1:user/release-keys"],
  ])
    assert.notEqual(fieldError(field, value), "", `${field}=${value}`);
});

test("contradictions in the identity are named", async () => {
  const { identityWarnings, importIdentity } = await import("../ui/src/identity.mjs");
  const { values } = importIdentity(GETPROP);
  assert.deepEqual(identityWarnings(values, {}, "16"), []);
  // The image's current identity fills empty fields.
  const current = {
    brand: "XIAOMI",
    device: "graceltexx",
    fingerprint: "google/tangorpro/tangorpro:16/BP4A.260205.001/14624666:user/release-keys",
    type: "userdebug",
    tags: "test-keys",
    description: "lineage_waydroid_loongarch64-userdebug 16 BP4A.251205.006 eng.noctis test-keys",
  };
  const warnings = identityWarnings({}, current, "16");
  assert.ok(warnings.some((text) => text.includes("品牌是 google")));
  assert.ok(warnings.some((text) => text.includes("构建类型是 user，构建类型字段是 userdebug")));
  assert.ok(warnings.some((text) => text.includes("构建标签是 release-keys")));
  assert.ok(identityWarnings({ ...values, fingerprint: values.fingerprint.replace(":16/", ":15/") }, {}, "16")
    .some((text) => text.includes("Android 版本是 15")));
  assert.ok(identityWarnings({ ...values, description: "sample_cn-userdebug 16 x 1 release-keys" }, {}, "16")
    .some((text) => text.includes("构建描述的开头")));
});

test("the form follows the saved overrides", async () => {
  const { identityDraft, sameIdentity, IDENTITY_FIELDS } = await import("../ui/src/identity.mjs");
  const draft = identityDraft({ brand: "Example", model: null });
  assert.equal(Object.keys(draft).length, IDENTITY_FIELDS.length);
  assert.equal(draft.brand, "Example");
  assert.equal(draft.model, "");
  assert.ok(sameIdentity(draft, { brand: "Example" }));
  assert.ok(!sameIdentity(draft, {}));
});

test("the presets are real, consistent Android 16 identities", async () => {
  const m = await import("../ui/src/identity.mjs");
  const { customGpuError, gpuChoice } = await import("../ui/src/appsettings.mjs");
  assert.ok(m.IDENTITY_PRESETS.length >= 5);
  for (const preset of m.IDENTITY_PRESETS) {
    const { draft, partitions, gpu } = m.presetState(preset);
    for (const field of m.IDENTITY_FIELDS) assert.equal(m.fieldError(field, draft[field]), "", `${preset.id} ${field}`);
    for (const field of ["brand", "model", "device", "fingerprint", "type", "tags"])
      assert.ok(draft[field], `${preset.id} ${field}`);
    assert.match(draft.fingerprint, /:16\//, preset.id);
    assert.equal(draft.tags, "release-keys");
    assert.deepEqual(m.identityWarnings(draft, {}, "16"), [], preset.id);
    for (const [prop, value] of Object.entries(partitions)) {
      const field = m.partitionField(prop);
      assert.ok(field, `${preset.id} ${prop}`);
      assert.equal(m.fieldError(field, value), "", `${preset.id} ${prop}`);
      assert.notEqual(value, draft[field], `${preset.id} ${prop} repeats its field`);
    }
    const choice = gpuChoice(gpu);
    assert.ok(choice.mode && choice.mode !== "native", preset.id);
    if (choice.mode === "custom") assert.equal(customGpuError(choice.vendor, choice.renderer), "", preset.id);
    assert.match(preset.source, /^github\.com\/[^ ]+ \(.+-user-16-.+-release-keys\)$/, preset.id);
    assert.equal(m.matchingPreset(draft, partitions)?.id, preset.id);
  }
});

test("partition values follow an edited field", async () => {
  const m = await import("../ui/src/identity.mjs");
  assert.equal(m.partitionField("ro.product.system.model"), "model");
  assert.equal(m.partitionField("ro.build.product"), "device");
  assert.equal(m.partitionField("ro.vendor.build.fingerprint"), "fingerprint");
  assert.equal(m.partitionField("ro.odm_dlkm.build.tags"), "tags");
  assert.equal(m.partitionField("ro.product.model"), null);
  assert.equal(m.partitionField("ro.serialno"), null);
  const partitions = { "ro.product.system.model": "Generic System", "ro.vendor.build.fingerprint": "x" };
  assert.deepEqual(m.dropPartitions(partitions, "model"), { "ro.vendor.build.fingerprint": "x" });
  assert.ok(m.samePartitions(partitions, { ...partitions }));
  assert.ok(!m.samePartitions(partitions, {}));
  const pixel = m.IDENTITY_PRESETS.find((preset) => preset.id === "pixel-9-pro");
  const state = m.presetState(pixel);
  assert.equal(m.matchingPreset({ ...state.draft, model: "Pixel 9" }, state.partitions), undefined);
});
