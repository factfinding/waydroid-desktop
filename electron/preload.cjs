const { contextBridge, ipcRenderer } = require("electron");

// A fixed vocabulary; no shell, filesystem, arbitrary IPC channel or raw event
// object is exposed to the renderer.
contextBridge.exposeInMainWorld(
  "desktop",
  Object.freeze({
    snapshot: (full) =>
      ipcRenderer.invoke("desktop:call", "snapshot", { full: Boolean(full) }),
    apps: () => ipcRenderer.invoke("desktop:call", "apps", {}),
    settings: () => ipcRenderer.invoke("desktop:call", "settings", {}),
    saveSettings: (values) =>
      ipcRenderer.invoke("desktop:call", "save-settings", values),
    start: () => ipcRenderer.invoke("desktop:call", "start", {}),
    startTabs: () => ipcRenderer.invoke("desktop:call", "tabs-start", {}),
    tabs: () => ipcRenderer.invoke("desktop:call", "tabs-state", {}),
    focusTab: (id) => ipcRenderer.invoke("desktop:call", "tabs-focus", { id }),
    closeTab: (id) => ipcRenderer.invoke("desktop:call", "tabs-close", { id }),
    videoOpen: () => ipcRenderer.invoke("desktop:video-open"),
    videoSend: (id, data) => ipcRenderer.send("desktop:video-data", id, data),
    videoReady: (id) => ipcRenderer.send("desktop:video-ready", id),
    videoClose: (id) => ipcRenderer.send("desktop:video-close", id),
    onVideo: (callback) => {
      const listener = (_event, value) => callback(value);
      ipcRenderer.on("desktop:video", listener);
      return () => ipcRenderer.removeListener("desktop:video", listener);
    },
    stop: () => ipcRenderer.invoke("desktop:call", "stop", {}),
    install: (software) =>
      ipcRenderer.invoke("desktop:call", "install", {
        software: Boolean(software),
      }),
    launch: (packageName) =>
      ipcRenderer.invoke("desktop:call", "launch", { package: packageName }),
    remove: (packageName) =>
      ipcRenderer.invoke("desktop:call", "remove", { package: packageName }),
    installApk: () => ipcRenderer.invoke("desktop:call", "install-apk", {}),
    logs: () => ipcRenderer.invoke("desktop:call", "logs", {}),
    cacheStatus: () => ipcRenderer.invoke("desktop:call", "berberis-status", {}),
    cache: (params) => ipcRenderer.invoke("desktop:call", "berberis", params),
    appSetting: (params) =>
      ipcRenderer.invoke("desktop:call", "app-setting", params),
    exportLogs: () => ipcRenderer.invoke("desktop:call", "export-logs", {}),
    onProgress: (callback) => {
      const listener = (_event, value) => callback(value);
      ipcRenderer.on("desktop:progress", listener);
      return () => ipcRenderer.removeListener("desktop:progress", listener);
    },
  }),
);
