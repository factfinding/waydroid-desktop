const {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  protocol,
  session,
} = require("electron");
const fs = require("node:fs/promises");
const path = require("node:path");
const { Backend } = require("./backend.cjs");
const { READS, trustedFrame, assetPath, validate } = require("./policy.cjs");

if (process.getuid?.() === 0) {
  console.error("请以桌面用户运行 Waydroid Desktop");
  app.exit(1);
}
app.setName("Waydroid Desktop");
app.setDesktopName("io.github.factfinding.WaydroidDesktop.desktop");
if (process.env.WAYLAND_DISPLAY && !app.commandLine.hasSwitch("ozone-platform"))
  app.commandLine.appendSwitch("ozone-platform", "wayland");
if (process.argv.includes("--software-ui")) app.disableHardwareAcceleration();
protocol.registerSchemesAsPrivileged([
  {
    scheme: "waydroid",
    privileges: {
      standard: true,
      secure: true,
      supportFetchAPI: true,
      corsEnabled: true,
    },
  },
]);
let window,
  backend,
  working = false;
const root = path.resolve(__dirname, "..");
const uiRoot = path.join(root, "build/ui");

function progress(event) {
  if (window && !window.isDestroyed())
    window.webContents.send("desktop:progress", event);
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("second-instance", () => {
    window?.restore();
    window?.focus();
  });
  app
    .whenReady()
    .then(async () => {
      protocol.handle("waydroid", async (request) => {
        const file = assetPath(request.url, uiRoot);
        if (!file) return new Response("Not found", { status: 404 });
        try {
          const types = {
            ".html": "text/html; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
          };
          return new Response(await fs.readFile(file), {
            headers: {
              "Content-Type": types[path.extname(file)],
              "X-Content-Type-Options": "nosniff",
            },
          });
        } catch {
          return new Response("Not found", { status: 404 });
        }
      });
      session.defaultSession.setPermissionRequestHandler(
        (_web, _permission, callback) => callback(false),
      );
      session.defaultSession.setPermissionCheckHandler(() => false);
      session.defaultSession.on("will-download", (event) =>
        event.preventDefault(),
      );
      session.defaultSession.webRequest.onBeforeRequest((details, callback) => {
        callback({
          cancel:
            !details.url.startsWith("waydroid://app/") &&
            !details.url.startsWith("data:image/"),
        });
      });
      window = new BrowserWindow({
        title: "Waydroid Desktop",
        width: 1240,
        height: 840,
        minWidth: 900,
        minHeight: 650,
        backgroundColor: "#f5f7f7",
        autoHideMenuBar: true,
        webPreferences: {
          preload: path.join(__dirname, "preload.cjs"),
          contextIsolation: true,
          nodeIntegration: false,
          sandbox: true,
          webSecurity: true,
          spellcheck: false,
        },
      });
      window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
      window.webContents.on("will-navigate", (event) => event.preventDefault());
      window.webContents.on("will-attach-webview", (event) =>
        event.preventDefault(),
      );
      // Android and its application windows belong to the desktop session,
      // not to this window: closing it leaves them running.
      window.on("close", (event) => {
        if (!working) return;
        event.preventDefault();
        progress({
          event: "notice",
          message: "任务正在进行，请完成后再关闭窗口",
        });
      });
      backend = new Backend(root, progress);
      ipcMain.handle("desktop:call", async (event, method, params) => {
        if (!trustedFrame(event.senderFrame, window))
          throw new Error("无效请求来源");
        validate(method, params);
        const mutation = !READS.has(method);
        if (working) throw new Error("请等待当前任务完成");
        if (mutation) working = true;
        try {
          if (method === "install") {
            const software = Boolean(params.software);
            if (!params.local) return await backend.request("install", { software });
            const selection = await dialog.showOpenDialog(window, {
              title: "选择已下载镜像所在的文件夹（含 system.img.zst 和 vendor.img.zst）",
              properties: ["openDirectory"],
            });
            if (selection.canceled) return { canceled: true };
            return await backend.request("install", {
              software,
              images: selection.filePaths[0],
            });
          }
          if (method === "install-apk") {
            const selection = await dialog.showOpenDialog(window, {
              title: "安装 Android 应用",
              filters: [{ name: "Android 应用", extensions: ["apk"] }],
              properties: ["openFile"],
            });
            if (selection.canceled) return { canceled: true };
            return await backend.request("install-apk", {
              path: selection.filePaths[0],
            });
          }
          if (method === "launch") {
            // Window settings saved during this Android start apply only after
            // a restart: an application opened before it may get no window.
            const current = await backend.request("snapshot", {});
            if (current?.state?.restart_pending) {
              const answer = await dialog.showMessageBox(window, {
                type: "question",
                message: "先重启 Android 再打开？",
                detail:
                  "窗口和显示设置的更改要重启 Android 后才生效，不重启时这个应用可能不会出现在新窗口中。\n重启会关闭打开的 Android 应用，请先保存应用内的工作。",
                buttons: ["取消", "直接打开", "重启并打开"],
                defaultId: 2,
                cancelId: 0,
                noLink: true,
              });
              if (answer.response === 0) return { canceled: true };
              if (answer.response === 2)
                return await backend.request("launch", { ...params, restart: true });
            }
          }
          if (method === "remove") {
            const answer = await dialog.showMessageBox(window, {
              type: "warning",
              message: "卸载这个应用？",
              detail:
                params.package + "\n该应用在 Android 中的数据也会被删除。",
              buttons: ["取消", "卸载应用"],
              defaultId: 0,
              cancelId: 0,
              noLink: true,
            });
            if (answer.response !== 1) return { canceled: true };
          }
          if (
            method === "berberis" &&
            ["clear", "rebuild"].includes(params.action)
          ) {
            const scope = {
              aot: "AOT 预编译缓存",
              jit: "JIT 持久缓存",
              all: "AOT 预编译缓存和 JIT 持久缓存",
            }[params.action === "rebuild" ? "aot" : params.scope || "all"];
            const answer = await dialog.showMessageBox(window, {
              type: "question",
              message:
                params.action === "rebuild"
                  ? "删除并重新编译这个应用的预编译缓存？"
                  : "清理这个应用的翻译缓存？",
              detail:
                params.package +
                "\n将删除：" +
                scope +
                "。应用照常运行，在缓存重建前首次运行会慢一些。" +
                (params.stop
                  ? "\n应用正在运行，会先被强制停止，请先保存应用内的工作。"
                  : ""),
              buttons: ["取消", params.action === "rebuild" ? "重新编译" : "清理"],
              defaultId: 0,
              cancelId: 0,
              noLink: true,
            });
            if (answer.response !== 1) return { canceled: true };
          }
          if (method === "export-logs") {
            const selection = await dialog.showSaveDialog(window, {
              title: "导出诊断日志",
              defaultPath: "waydroid-desktop-diagnostics.txt",
              filters: [{ name: "文本日志", extensions: ["txt"] }],
            });
            if (selection.canceled) return { canceled: true };
            const logs = await backend.request("logs");
            await fs.writeFile(selection.filePath, logs, { mode: 0o600 });
            return { message: "诊断日志已导出" };
          }
          return await backend.request(method, params);
        } finally {
          if (mutation) working = false;
        }
      });
      await window.loadURL("waydroid://app/index.html");
    })
    .catch((error) => {
      console.error(error);
      app.exit(1);
    });
}
app.on("window-all-closed", () => {
  backend?.close();
  app.quit();
});
