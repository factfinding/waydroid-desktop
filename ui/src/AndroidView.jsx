import React, { useEffect, useRef, useState } from "react";
import RFB from "@novnc/novnc";
import {
  ArrowLeft,
  Maximize,
  Minimize,
  Monitor,
  RefreshCw,
  X,
} from "lucide-react";

// noVNC's supported raw-channel interface, backed by bounded Electron IPC.
// This does not create a WebSocket or expose the Unix socket path to web code.
class LocalChannel {
  constructor(api) {
    this.api = api;
    this.readyState = 0;
    this.binaryType = "arraybuffer";
    this.protocol = "binary";
    this.onopen = this.onmessage = this.onerror = this.onclose = null;
    this.unsubscribe = api.onVideo((event) => {
      if (event.id !== this.id || this.readyState === 3) return;
      if (event.error) this.onerror?.({ message: event.error });
      if (event.closed) {
        this.finish();
        return;
      }
      if (event.data) {
        const data = new Uint8Array(event.data);
        this.onmessage?.({ data: data.buffer });
        api.videoReady(this.id);
      }
    });
    api
      .videoOpen()
      .then((id) => {
        this.id = id;
        if (this.readyState === 3) {
          api.videoClose(id);
          return;
        }
        this.readyState = 1;
        this.onopen?.();
        api.videoReady(id);
      })
      .catch((error) => {
        this.onerror?.({ message: error.message });
        this.finish();
      });
  }
  send(data) {
    if (this.readyState === 1)
      this.api.videoSend(this.id, new Uint8Array(data));
  }
  finish() {
    if (this.readyState === 3) return;
    this.readyState = 3;
    this.unsubscribe();
    this.onclose?.({ wasClean: false, code: 1006 });
  }
  close() {
    if (this.id !== undefined) this.api.videoClose(this.id);
    this.finish();
  }
}

export default function AndroidView({
  api,
  display,
  tabs,
  apps,
  busy,
  onFocus,
  onClose,
  onDesktop,
  onFocusWindow,
}) {
  const surface = useRef(null);
  const frame = useRef(null);
  const rfb = useRef(null);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    setConnected(false);
    setError("");
    const channel = new LocalChannel(api);
    const client = new RFB(surface.current, channel, { shared: true });
    rfb.current = client;
    client.scaleViewport = true;
    client.resizeSession = false;
    client.focusOnClick = true;
    client.qualityLevel = 7;
    client.compressionLevel = 2;
    client.addEventListener("connect", () => setConnected(true));
    client.addEventListener("disconnect", () => {
      setConnected(false);
      setError("画面连接已断开。可重连画面，或停止 Android 后重新启动。");
    });
    client.addEventListener("securityfailure", () =>
      setError("本机画面连接失败"),
    );
    return () => {
      client.disconnect();
      channel.close();
      rfb.current = null;
    };
  }, [api, attempt]);
  const title = (window) =>
    window.app_id === "Waydroid"
      ? "Android 桌面"
      : apps.find((app) => "waydroid." + app.package === window.app_id)?.name ||
        window.title;
  const focused = display.windows.find((window) => window.focused);
  const peers =
    focused &&
    display.windows.filter((window) => window.app_id === focused.app_id);
  const tabTitle = (tab) =>
    apps.find((app) => app.package === tab.package)?.name || tab.name;
  return (
    <section
      ref={frame}
      className={`android-stage ${expanded ? "expanded" : ""}`}
      aria-label="Android 页签工作区"
    >
      <div className="android-tabs" role="tablist" aria-label="Android 窗口">
        <div
          className={`android-tab-wrap ${focused?.app_id === "Waydroid" ? "selected" : ""}`}
        >
          <button
            className="android-tab"
            role="tab"
            aria-selected={focused?.app_id === "Waydroid"}
            disabled={busy}
            onClick={async () => {
              if (await onDesktop()) rfb.current?.sendKey(0x1008ff18); // XF86HomePage -> Android HOME.
            }}
          >
            <Monitor size={16} />
            Android 桌面
          </button>
        </div>
        {tabs.map((tab) => (
          <div
            className={`android-tab-wrap ${focused?.app_id === "waydroid." + tab.package ? "selected" : ""}`}
            key={tab.package}
          >
            <button
              className="android-tab"
              role="tab"
              aria-selected={focused?.app_id === "waydroid." + tab.package}
              disabled={busy}
              onClick={() => onFocus(tab)}
              title={tabTitle(tab)}
            >
              <Monitor size={15} />
              <span>{tabTitle(tab)}</span>
            </button>
            {
              <button
                className="tab-close icon-button"
                disabled={busy}
                aria-label={`关闭 ${tabTitle(tab)} 页签`}
                title="关闭页签与当前窗口，保留数据；后台任务可能继续运行"
                onClick={() => onClose(tab)}
              >
                <X size={13} />
              </button>
            }
          </div>
        ))}
        <span className="tabs-spacer" />
        <button
          className="icon-button"
          aria-label={expanded ? "退出专注模式" : "专注模式"}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? <Minimize size={16} /> : <Maximize size={16} />}
        </button>
      </div>
      {display.app_tabs_available === false && (
        <div className="tabs-compatibility" role="status">
          当前 Android 镜像缺少新版 Seamless
          组件。更新配套镜像后才能使用独立应用页签。
        </div>
      )}
      <div className="android-canvas-wrap">
        <div
          className="android-canvas"
          ref={surface}
          aria-label="Android 实时画面"
        />
        {!connected && (
          <div className="android-connection" role="status">
            <Monitor size={32} />
            <strong>{error || "正在连接 Android 画面…"}</strong>
            {error && (
              <button
                className="button"
                onClick={() => setAttempt(attempt + 1)}
              >
                <RefreshCw size={16} />
                重新连接
              </button>
            )}
          </div>
        )}
        {busy && <div className="android-input-shield" />}
      </div>
      <div className="android-toolbar">
        <button
          className="button subtle"
          disabled={!connected || busy}
          onClick={() => {
            rfb.current?.sendKey(0x1008ff26); // XF86Back -> Linux KEY_BACK.
            rfb.current?.focus();
          }}
        >
          <ArrowLeft size={15} />
          返回
        </button>
        <span className={`status-dot ${connected ? "connected" : ""}`} />
        <span>
          {connected
            ? focused
              ? title(focused)
              : "等待 Android 窗口"
            : "画面未连接"}
        </span>
        <span className="tabs-spacer" />
        {peers?.length > 1 && (
          <select
            aria-label="应用窗口"
            value={focused.id}
            disabled={busy}
            onChange={(event) => onFocusWindow(Number(event.target.value))}
          >
            {peers.map((window, index) => (
              <option key={window.id} value={window.id}>
                窗口 {index + 1}
              </option>
            ))}
          </select>
        )}
        <small>页签预览 · 1280 × 800</small>
      </div>
    </section>
  );
}
