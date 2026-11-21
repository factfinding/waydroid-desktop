const { test } = require("node:test");
const assert = require("node:assert/strict");

test("durations use the largest two units", async () => {
  const { formatDuration } = await import("../ui/src/duration.mjs");
  assert.equal(formatDuration(0), "0 秒");
  assert.equal(formatDuration(59.9), "59 秒");
  assert.equal(formatDuration(60), "1 分");
  assert.equal(formatDuration(195), "3 分 15 秒");
  assert.equal(formatDuration(3600), "1 小时");
  // libyuanshen.so's version 2 budget: 319 MiB of code at 20 s per MiB.
  assert.equal(formatDuration(6380), "1 小时 46 分");
  assert.equal(formatDuration(4 * 3600), "4 小时");
});

test("missing or invalid values read as zero", async () => {
  const { formatDuration } = await import("../ui/src/duration.mjs");
  assert.equal(formatDuration(undefined), "0 秒");
  assert.equal(formatDuration(null), "0 秒");
  assert.equal(formatDuration(-5), "0 秒");
  assert.equal(formatDuration("x"), "0 秒");
});
