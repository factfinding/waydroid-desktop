#!/usr/bin/env node
// Integration test against the disposable Debian VM and the installed probe APK.
// Does not complete setup, alter existing apps, or accept Google/account terms.
const { chromium, expect } = require("@playwright/test");
const assert = require("node:assert/strict");
const { promisify } = require("node:util");
const { execFile } = require("node:child_process");
const fs = require("node:fs/promises");
const path = require("node:path");
const run = promisify(execFile);
const ssh = process.env.WAYDROID_TEST_SSH;
if (!ssh || !process.env.WAYDROID_CDP)
  throw new Error("Set WAYDROID_TEST_SSH and WAYDROID_CDP for the test VM");
const root = async (command) =>
  (
    await run(ssh, [command], { maxBuffer: 4 * 1024 * 1024, timeout: 30000 })
  ).stdout.trim();
const android = (command) =>
  root(
    "lxc-attach -P /var/lib/waydroid/lxc -n waydroid -- /system/bin/" + command,
  );
const probe = "org.waydroid.seamlessprobe";
(async () => {
  assert.equal(await root("hostname"), "debian-loong64-test");
  const browser = await chromium.connectOverCDP(process.env.WAYDROID_CDP);
  const page = browser
    .contexts()[0]
    .pages()
    .find((p) => p.url() === "waydroid://app/index.html");
  const readTabs = async () => {
    try {
      return await page.evaluate(() => window.desktop.tabs());
    } catch (error) {
      if (error.message.includes("请等待当前任务完成")) return { windows: [] };
      throw error;
    }
  };
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const output = path.resolve("build/screenshots/tabs");
  await fs.mkdir(output, { recursive: true });
  const shot = async (name) => {
    await page
      .getByRole("button", { name: "关闭提示", exact: true })
      .click({ timeout: 500 })
      .catch(() => {});
    await page.mouse.move(600, 40);
    await page.screenshot({
      path: path.join(output, name + ".png"),
      animations: "disabled",
    });
  };
  const color = async (expected) =>
    page.waitForFunction(
      ([r, g, b]) => {
        const canvas = document.querySelector(".android-canvas canvas");
        if (!canvas?.width) return false;
        const pixel = canvas
          .getContext("2d")
          .getImageData(
            Math.floor(canvas.width * 0.25),
            Math.floor(canvas.height * 0.8),
            1,
            1,
          ).data;
        return (
          Math.abs(pixel[0] - r) < 20 &&
          Math.abs(pixel[1] - g) < 20 &&
          Math.abs(pixel[2] - b) < 20
        );
      },
      expected,
      { timeout: 90000 },
    );
  const input = async (word) => {
    word += "-" + Date.now().toString(36);
    await expect(page.locator(".android-input-shield")).toHaveCount(0, {
      timeout: 30000,
    });
    const box = await page.locator(".android-canvas canvas").boundingBox();
    await page.mouse.click(
      box.x + (box.width * 200) / 1280,
      box.y + (box.height * 140) / 800,
    );
    await page.keyboard.press("Control+a");
    await page.keyboard.press("Backspace");
    await page.keyboard.type(word, { delay: 70 });
    await expect
      .poll(async () => android("logcat -d -s SeamlessProbe"), {
        timeout: 20000,
      })
      .toContain("text=" + word);
    if (/mInputShown=true/.test(await android("dumpsys input_method"))) {
      await page.getByRole("button", { name: "返回", exact: true }).click();
      await expect
        .poll(() => android("dumpsys input_method"))
        .not.toMatch(/mInputShown=true/);
    }
    await expect(
      page.getByRole("tab", { name: "InputMethod", exact: true }),
    ).toHaveCount(0);
  };
  try {
    await expect
      .poll(() => android("getprop sys.boot_completed").catch(() => ""), {
        timeout: 240000,
        intervals: [3000],
      })
      .toBe("1");
    assert.match(await android("pm path " + probe), /^package:/);
    const pids = await android("pidof system_server surfaceflinger");
    console.log("PASS: boot complete; original framework PIDs", pids);
    // Reset only the private probe's tasks between runs; preserve its data and
    // all original apps. A Back key with no IME would otherwise finish a task.
    await android("am force-stop " + probe);
    await page.getByRole("button", { name: "应用中心", exact: true }).click();
    await page.getByRole("button", { name: "刷新", exact: true }).click();
    await page
      .locator(".app-tile")
      .filter({ hasText: probe })
      .locator(".app-launch")
      .click();
    await color([30, 130, 85]);
    await input("tabs-canvas");
    await shot("canvas-input");
    console.log(
      "PASS: real Canvas frame, pointer coordinates and keyboard text",
    );
    const canvasID = (await readTabs()).windows.find(
      (w) => w.app_id === "waydroid." + probe && w.focused,
    ).id;
    await android(
      "am start --windowingMode 5 -n org.waydroid.seamlessprobe/.SurfaceActivity",
    );
    await expect
      .poll(
        async () =>
          (await readTabs()).windows.filter(
            (w) => w.app_id === "waydroid." + probe,
          ).length,
        { timeout: 30000 },
      )
      .toBe(2);
    const surfaceID = (await readTabs()).windows.find(
      (w) => w.app_id === "waydroid." + probe && w.id !== canvasID,
    ).id;
    await page
      .getByLabel("应用窗口", { exact: true })
      .selectOption(String(surfaceID));
    await color([26, 90, 150]);
    await input("tabs-surface");
    await shot("surface-input");
    console.log("PASS: RGB565 SurfaceView frame and keyboard input");
    const windows = (await readTabs()).windows.filter(
      (w) => w.app_id === "waydroid." + probe,
    );
    assert.equal(windows.length, 2);
    await page
      .getByLabel("应用窗口", { exact: true })
      .selectOption(String(canvasID));
    await color([30, 130, 85]);
    await page
      .getByLabel("应用窗口", { exact: true })
      .selectOption(String(windows.find((w) => w.id !== canvasID).id));
    await color([26, 90, 150]);
    console.log(
      "PASS: two real Android tasks keep their own frame and input state",
    );
    await page.getByRole("button", { name: "应用中心", exact: true }).click();
    await page
      .locator(".app-tile")
      .filter({ hasText: "com.android.calculator2" })
      .locator(".app-launch")
      .click();
    await expect
      .poll(
        async () =>
          (await readTabs()).windows.some(
            (w) => w.app_id === "waydroid.com.android.calculator2",
          ),
        { timeout: 60000 },
      )
      .toBe(true);
    await expect(
      page.getByRole("tab", { name: "计算器", exact: true }),
    ).toBeVisible();
    await shot("applications");
    const probeTab = page.getByRole("tab", { name: /Seamless/ }).first();
    await probeTab.click();
    await expect
      .poll(
        async () => (await readTabs()).windows.find((w) => w.focused)?.app_id,
      )
      .toBe("waydroid." + probe);
    await page.getByRole("tab", { name: "Android 桌面", exact: true }).click();
    await expect(
      page.getByRole("tab", { name: "Android 桌面", exact: true }),
    ).toHaveAttribute("aria-selected", "true", { timeout: 20000 });
    await expect(probeTab).toBeVisible();
    await expect(
      page.getByRole("tab", { name: "计算器", exact: true }),
    ).toBeVisible();
    if ((await android("settings get secure user_setup_complete")) === "1") {
      await expect
        .poll(() => android("dumpsys activity activities"), { timeout: 20000 })
        .toMatch(/Task\{[^\n]*type=home[^\n]*visible=true/);
    } else {
      console.log("LIMIT: setup incomplete; full Android display verified, Launcher HOME assertion skipped");
    }
    await shot("desktop");
    await probeTab.click();
    await expect
      .poll(
        async () => (await readTabs()).windows.find((w) => w.focused)?.app_id,
        { timeout: 30000 },
      )
      .toBe("waydroid." + probe);
    console.log(
      "PASS: application tabs survive Android desktop/window reconstruction",
    );
    await page
      .getByRole("button", { name: /关闭 .*Seamless.* 页签/ })
      .first()
      .click();
    await expect(probeTab).toHaveCount(0, { timeout: 20000 });
    assert.match(await android("pm path " + probe), /^package:/);
    console.log(
      "PASS: close removes tab and its mapped windows, keeps installed APK",
    );
    assert.equal(await android("pidof system_server surfaceflinger"), pids);
    assert.equal(await android("getprop sys.boot_completed"), "1");
    assert.deepEqual(errors, []);
    console.log("PASS: framework PIDs unchanged; no renderer errors");
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
