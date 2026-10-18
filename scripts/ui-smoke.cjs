#!/usr/bin/env node
// Runs against real Electron + the Python bridge; no demonstration data.
const { _electron: electron, chromium, expect } = require("@playwright/test");
const fs = require("node:fs/promises");
const path = require("node:path");
const assert = require("node:assert/strict");

(async () => {
  const root = path.resolve(__dirname, "..");
  const output = path.join(root, "build/screenshots");
  await fs.mkdir(output, { recursive: true });
  let instance, browser, page;
  if (process.env.WAYDROID_CDP) {
    browser = await chromium.connectOverCDP(process.env.WAYDROID_CDP);
    page = browser
      .contexts()[0]
      .pages()
      .find((p) => p.url() === "waydroid://app/index.html");
    if (!page) throw new Error("Desktop page not found");
  } else {
    const env = { ...process.env };
    delete env.ELECTRON_RUN_AS_NODE;
    instance = await electron.launch({
      args: [
        root,
        "--software-ui",
        "--user-data-dir=" + path.join(root, "build/ui-test-profile"),
      ],
      env,
      chromiumSandbox: true,
      timeout: 30000,
    });
    page = await instance.firstWindow();
    const prefs = await instance.evaluate(({ BrowserWindow }) =>
      BrowserWindow.getAllWindows()[0].webContents.getLastWebPreferences(),
    );
    assert.equal(prefs.sandbox, true);
    assert.equal(prefs.contextIsolation, true);
    assert.equal(prefs.nodeIntegration, false);
  }
  try {
    const errors = [];
    const screenshot = async (name) => {
      const close = page.getByRole("button", { name: "关闭提示", exact: true });
      if (await close.isVisible()) await close.click();
      await page.mouse.move(600, 40);
      await page.screenshot({
        path: path.join(output, name + ".png"),
        fullPage: true,
        animations: "disabled",
      });
    };
    page.on("pageerror", (e) => errors.push(e.message));
    await expect(page.getByText("本地服务已连接")).toBeVisible({
      timeout: 60000,
    });
    assert.equal(await page.evaluate(() => typeof window.require), "undefined");
    assert.equal(await page.evaluate(() => typeof window.process), "undefined");
    if (instance) {
      await instance.evaluate(({ dialog }) => {
        global.originalDialogs = {
          open: dialog.showOpenDialog,
          message: dialog.showMessageBox,
          save: dialog.showSaveDialog,
        };
        dialog.showOpenDialog = async () => ({ canceled: true });
        dialog.showMessageBox = async () => ({ response: 0 });
      });
      assert.deepEqual(await page.evaluate(() => window.desktop.installApk()), {
        canceled: true,
      });
      assert.deepEqual(
        await page.evaluate(() =>
          window.desktop.remove("com.example.privateprobe"),
        ),
        { canceled: true },
      );
      const exported = path.join(output, "diagnostics-test.txt");
      await instance.evaluate(({ dialog }, filePath) => {
        dialog.showSaveDialog = async () => ({ canceled: false, filePath });
      }, exported);
      await page.evaluate(() => window.desktop.exportLogs());
      assert.match(await fs.readFile(exported, "utf8"), /Waydroid Desktop/);
      await instance.evaluate(({ dialog }) => {
        dialog.showOpenDialog = global.originalDialogs.open;
        dialog.showMessageBox = global.originalDialogs.message;
        dialog.showSaveDialog = global.originalDialogs.save;
        delete global.originalDialogs;
      });
      console.log(
        "PASS: canceled install/uninstall does not execute; diagnostic export writes the selected file",
      );
    }
    const state = await page.evaluate(() => window.desktop.snapshot(false));
    console.log(
      JSON.stringify({
        version: state.version,
        state: state.state,
        kernel: state.report.kernel,
      }),
    );
    await page.getByRole("button", { name: "工作台", exact: true }).click();
    await expect(
      page.getByRole("heading", { name: "工作台", exact: true }),
    ).toBeVisible();
    await screenshot("home");
    await page.getByRole("button", { name: "应用中心", exact: true }).click();
    if (state.state.boot) {
      await expect(page.locator(".app-tile").first()).toBeVisible({
        timeout: 60000,
      });
      const count = await page.locator(".app-tile").count();
      assert(count > 0);
      await page
        .getByRole("textbox", { name: "搜索应用" })
        .fill("this.package.does.not.exist");
      await expect(page.getByText("没有找到这个应用")).toBeVisible();
      await page.getByRole("button", { name: "清空搜索" }).click();
      assert.equal(await page.locator(".app-tile").count(), count);
      console.log("apps=" + count);
    } else {
      await expect(
        page.getByRole("button", { name: "安装 APK", exact: true }),
      ).toBeDisabled();
    }
    await screenshot("apps");
    await page.getByRole("button", { name: "设置", exact: true }).click();
    if (state.state.boot) {
      await expect(
        page.getByRole("button", { name: "保存设置", exact: true }),
      ).toBeDisabled();
      await expect(
        page.getByRole("switch", { name: "独立光标图层" }),
      ).toBeEnabled({ timeout: 60000 });
      if (process.env.WAYDROID_TEST_SETTINGS === "1") {
        const original = await page.evaluate(() => window.desktop.settings());
        try {
          await page.getByRole("switch", { name: "独立光标图层" }).click();
          await page
            .getByRole("button", { name: "保存设置", exact: true })
            .click();
          await expect(
            page.getByRole("button", { name: "保存设置", exact: true }),
          ).toBeDisabled();
          await expect(
            page.getByText("设置已保存，重启 Android 后完整生效", {
              exact: true,
            }),
          ).toBeVisible({ timeout: 30000 });
          const changed = await page.evaluate(() => window.desktop.settings());
          assert.equal(changed.cursor, !original.cursor);
        } finally {
          await page.evaluate(
            (value) => window.desktop.saveSettings(value),
            original,
          );
        }
        assert.deepEqual(
          await page.evaluate(() => window.desktop.settings()),
          original,
        );
        console.log(
          "PASS: native settings write/readback/restore (no Android restart)",
        );
        await page.getByRole("button", { name: "工作台", exact: true }).click();
        await page.getByRole("button", { name: "设置", exact: true }).click();
      }
    }
    await screenshot("settings");
    await page.getByRole("button", { name: "深色", exact: true }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await screenshot("settings-dark");
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await expect(page.getByText("本地服务已连接")).toBeVisible({
      timeout: 60000,
    });
    await page.getByRole("button", { name: "设置", exact: true }).click();
    await page.getByRole("button", { name: "浅色", exact: true }).click();
    await page.getByRole("button", { name: "安装与环境", exact: true }).click();
    await expect(page.locator(".check-row")).toHaveCount(10);
    await screenshot("install");
    await page.getByRole("button", { name: "诊断", exact: true }).click();
    await page.getByRole("button", { name: "读取已保存日志" }).click();
    await expect(page.getByLabel("任务日志")).toContainText(
      "Waydroid Desktop",
      { timeout: 30000 },
    );
    await screenshot("logs");
    await page.getByRole("button", { name: "工作台", exact: true }).click();
    await screenshot("home");
    assert.deepEqual(errors, []);
    console.log(
      "PASS: navigation, live bridge, capabilities, search, theme persistence, checks and logs",
    );
  } finally {
    if (instance) await instance.close();
    if (browser) await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
