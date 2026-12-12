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
    desktop: () => ipcRenderer.invoke("desktop:call", "desktop", {}),
    stop: () => ipcRenderer.invoke("desktop:call", "stop", {}),
    // Stops Android, waits until it has stopped and starts it again.
    restart: () => ipcRenderer.invoke("desktop:call", "restart", {}),
    install: (software) =>
      ipcRenderer.invoke("desktop:call", "install", {
        software: Boolean(software),
      }),
    // The main process asks for the folder of the downloaded images.
    installLocal: (software) =>
      ipcRenderer.invoke("desktop:call", "install", {
        software: Boolean(software),
        local: true,
      }),
    launch: (packageName) =>
      ipcRenderer.invoke("desktop:call", "launch", { package: packageName }),
    remove: (packageName) =>
      ipcRenderer.invoke("desktop:call", "remove", { package: packageName }),
    installApk: () => ipcRenderer.invoke("desktop:call", "install-apk", {}),
    logs: () => ipcRenderer.invoke("desktop:call", "logs", {}),
    cacheStatus: () => ipcRenderer.invoke("desktop:call", "berberis-status", {}),
    cache: (params) => ipcRenderer.invoke("desktop:call", "berberis", params),
    // The ART compilation of the applications: "start" or "cancel".
    dexopt: (action) => ipcRenderer.invoke("desktop:call", "dexopt", { action }),
    // Device identity overrides {field: value}; applies at the next start.
    identity: (values, props) =>
      ipcRenderer.invoke("desktop:call", "identity", { values, props: props || {} }),
    // The saved device identity, also while Android is stopped.
    identityStatus: () => ipcRenderer.invoke("desktop:call", "identity-status", {}),
    // The device-wide GPU identity for apps without their own setting.
    gpuIdentity: (value) =>
      ipcRenderer.invoke("desktop:call", "gpu-identity", { value }),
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
