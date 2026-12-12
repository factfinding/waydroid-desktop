const { test } = require("node:test");
const assert = require("node:assert/strict");

const started = new Date(2026, 11, 11, 20, 5, 0).getTime() / 1000;

test("a running compilation shows its stage, percent and time", async () => {
  const { compileStatus } = await import("../ui/src/compile.mjs");
  const running = { state: "running", started, stage: "main", percent: 37 };
  assert.deepEqual(compileStatus(running, started + 95), {
    running: true,
    tone: "",
    text: "正在编译 37% · 已运行 1 分 35 秒",
  });
  assert.equal(
    compileStatus({ ...running, stage: null, percent: 0 }, started + 2).text,
    "正在准备 · 已运行 2 秒",
  );
});

test("the last result reads as one line", async () => {
  const { compileStatus } = await import("../ui/src/compile.mjs");
  const finished = {
    state: "finished",
    started,
    finished: started + 240,
    packages: { performed: 23, skipped: 114, failed: 0, cancelled: 0 },
    failed_packages: [],
    freed: 5 * 1024 * 1024,
  };
  assert.deepEqual(compileStatus(finished), {
    running: false,
    tone: "",
    text: "上次编译：12月11日 20:05，用时 4 分。编译了 23 个应用，114 个没有变化，已跳过；清理了 5.0 MiB 过期文件。",
  });
  assert.equal(
    compileStatus({ ...finished, finished: started + 6, freed: 0, packages: { performed: 0, skipped: 137 } }).text,
    "上次编译：12月11日 20:05，用时 6 秒。137 个应用都没有变化，不需要重新编译。",
  );
  const failed = { ...finished, freed: 0, packages: { performed: 1, skipped: 0, failed: 1 }, failed_packages: ["a.b"] };
  assert.equal(compileStatus(failed).tone, "warning");
  assert.match(compileStatus(failed).text, /编译了 1 个应用，1 个失败（a\.b）。$/);
  assert.match(
    compileStatus({ ...failed, packages: { performed: 0, skipped: 5, failed: 1 } }).text,
    /编译了 0 个应用，5 个没有变化，已跳过，1 个失败（a\.b）。$/,
  );
  assert.equal(compileStatus(null).text, "还没有在这里编译过。");
  assert.match(compileStatus({ state: "interrupted", started }).text, /没有完成/);
  assert.match(compileStatus({ state: "cancelled", started, packages: { performed: 4 } }).text, /已停止，停止前编译了 4 个应用/);
  assert.match(compileStatus({ state: "failed", started, error: "Android 在编译过程中停止了" }).text, /失败：Android 在编译过程中停止了$/);
});
