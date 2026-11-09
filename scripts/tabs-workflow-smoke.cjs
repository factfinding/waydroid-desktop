#!/usr/bin/env node
// Ordinary installed applications; no test APK, setup completion, or data reset.
const { chromium, expect } = require("@playwright/test");
const assert = require("node:assert/strict");
const { promisify } = require("node:util");
const { execFile } = require("node:child_process");
const fs = require("node:fs/promises");
const run = promisify(execFile);
const ssh = process.env.WAYDROID_TEST_SSH;
if (!ssh || !process.env.WAYDROID_CDP) throw new Error("Test SSH/CDP required");
const root = async (command) =>
  (
    await run(ssh, [command], { timeout: 20000, maxBuffer: 4 * 1024 * 1024 })
  ).stdout.trim();
const android = (command) =>
  root(
    "lxc-attach -P /var/lib/waydroid/lxc -n waydroid -- /system/bin/" + command,
  );
(async () => {
  assert.equal(await root("hostname"), "debian-loong64-test");
  const browser = await chromium.connectOverCDP(process.env.WAYDROID_CDP);
  const page = browser
    .contexts()[0]
    .pages()
    .find((p) => p.url() === "waydroid://app/index.html");
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const state = async () => {
    try {
      return await page.evaluate(() => desktop.tabs());
    } catch (error) {
      if (error.message.includes("请等待当前任务完成")) return { windows: [] };
      throw error;
    }
  };
  const focused = async (pkg) => {
    await expect
      .poll(
        async () => (await state()).windows.find((w) => w.focused)?.app_id,
        { timeout: 45000 },
      )
      .toBe("waydroid." + pkg);
    await expect(page.locator(".android-input-shield")).toHaveCount(0, {
      timeout: 30000,
    });
  };
  const open = async (pkg) => {
    await page.getByRole("button", { name: "应用中心", exact: true }).click();
    await page.getByRole("button", { name: "刷新", exact: true }).click();
    await page
      .locator(".app-tile")
      .filter({ hasText: pkg })
      .locator(".app-launch")
      .click();
    await focused(pkg);
  };
  const shot = async (name) => {
    await page
      .getByRole("button", { name: "关闭提示", exact: true })
      .click({ timeout: 500 })
      .catch(() => {});
    await page.mouse.move(600, 40);
    await page.screenshot({
      path: "build/screenshots/tabs/" + name + ".png",
      animations: "disabled",
    });
  };
  try {
    await fs.mkdir("build/screenshots/tabs", { recursive: true });
    await expect
      .poll(() => android("getprop sys.boot_completed").catch(() => ""), {
        timeout: 300000,
        intervals: [3000],
      })
      .toBe("1");
    await page.getByRole("button", { name: "应用中心", exact: true }).click();
    await expect(page.locator(".app-tile").first()).toBeVisible({
      timeout: 300000,
    });
    const pids = await android("pidof system_server surfaceflinger");
    console.log("START: framework", pids);
    await page.evaluate(() => {
      window.videoGenerations = [];
      window.stopVideoTest = desktop.onVideo((event) => {
        if (event.data && !videoGenerations.includes(event.id))
          videoGenerations.push(event.id);
      });
    });
    await open("com.android.calculator2");
    await open("com.android.documentsui");
    await shot("files-tabs");
    await page.getByRole("tab", { name: "计算器", exact: true }).click();
    await focused("com.android.calculator2");
    await shot("calculator-tabs");
    console.log("PASS: launch and switch Calculator/Files inside real canvas");
    await page.getByRole("tab", { name: "Android 桌面", exact: true }).click();
    await expect(
      page.getByRole("tab", { name: "Android 桌面", exact: true }),
    ).toHaveAttribute("aria-selected", "true", { timeout: 30000 });
    if ((await android("settings get secure user_setup_complete")) === "1") {
      await expect
        .poll(() => android("dumpsys activity activities"), { timeout: 20000 })
        .toMatch(/Task\{[^\n]*type=home[^\n]*visible=true/);
    } else {
      console.log("LIMIT: setup incomplete; full Android display verified, Launcher HOME assertion skipped");
    }
    await expect(
      page.getByRole("tab", { name: "计算器", exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("tab", { name: "文件", exact: true }),
    ).toBeVisible();
    await shot("desktop-tabs");
    await page.getByRole("tab", { name: "计算器", exact: true }).click();
    await focused("com.android.calculator2");
    console.log(
      "PASS: full Android display and application tabs survive native window reconstruction",
    );
    await page
      .getByRole("button", { name: "关闭 文件 页签", exact: true })
      .click();
    await expect(
      page.getByRole("tab", { name: "文件", exact: true }),
    ).toHaveCount(0, { timeout: 20000 });
    assert.match(await android("pm path com.android.documentsui"), /^package:/);
    if ((await android("settings get global device_provisioned")) === "1") {
      await open("com.android.settings");
      await shot("settings-tabs");
    } else {
      // SettingsHomepageActivity explicitly finishes on unprovisioned Android.
      console.log("LIMIT: Settings home requires provisioning; no setup state changed");
    }
    assert.equal(await android("pidof system_server surfaceflinger"), pids);
    assert.equal(await android("getprop sys.boot_completed"), "1");
    const generations = await page.evaluate(() => {
      stopVideoTest();
      return videoGenerations;
    });
    assert.equal(
      generations.length,
      1,
      "navigation must keep the same video/input connection",
    );
    assert.deepEqual(errors, []);
    console.log(
      "PASS: close keeps APK; framework PIDs unchanged; navigation keeps one video/input connection; no renderer errors",
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
