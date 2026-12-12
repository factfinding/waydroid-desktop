import React, { useEffect, useState } from "react";
import { AppWindow, Check, Cpu, MonitorSmartphone, MousePointerClick, Play, Trash2, X } from "lucide-react";
import { AppTranslation, Segmented } from "./Translation.jsx";
import {
  GPU_CHOICES,
  WINDOW_CHOICES,
  customGpuError,
  customGpuValue,
  customWindowError,
  customWindowValue,
  gpuChoice,
  gpuLabel,
  touchState,
  windowChoice,
} from "./appsettings.mjs";

// One application's settings, as a side panel of the app center: translation
// (AOT policy, FP handling, caches), window size, GL identity and touch
// compatibility. `props` is status.app_props; translation changes go through
// `act`, the Waydroid properties through `onSetting(kind, value, message)`.
export default function AppSettings({
  app,
  launchable,
  row,
  status,
  error,
  busy,
  act,
  onSetting,
  onLaunch,
  onRemove,
  onClose,
  Button,
  AppIcon,
}) {
  const packageName = app.package;
  const props = status?.app_props;
  const stored = props?.gpu_identity?.[packageName] || "";
  const current = gpuChoice(stored);
  const [custom, setCustom] = useState(current.mode === "custom");
  const [vendor, setVendor] = useState(current.vendor);
  const [renderer, setRenderer] = useState(current.renderer);
  const touch = touchState(props, packageName);
  const storedWindow = props?.window_size?.[packageName] || "";
  const windowCurrent = windowChoice(storedWindow);
  const [customWindow, setCustomWindow] = useState(windowCurrent.mode === "custom");
  const [windowWidth, setWindowWidth] = useState(windowCurrent.width);
  const [windowHeight, setWindowHeight] = useState(windowCurrent.height);

  useEffect(() => {
    setCustom(current.mode === "custom");
    setVendor(current.vendor);
    setRenderer(current.renderer);
  }, [packageName, stored]);

  useEffect(() => {
    setCustomWindow(windowCurrent.mode === "custom");
    setWindowWidth(windowCurrent.width);
    setWindowHeight(windowCurrent.height);
  }, [packageName, storedWindow]);

  useEffect(() => {
    const close = (event) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [onClose]);

  const customError = customGpuError(vendor, renderer);
  const gpuMode = custom ? "custom" : current.mode;
  const unavailable = (supported) =>
    !props ? "正在读取 Android 设置" : !supported ? "当前 Android 镜像不支持按应用设置，请更新镜像" : "";
  const gpuUnavailable = unavailable(props?.capabilities?.gpu_identity);
  const touchUnavailable = unavailable(props?.capabilities?.touch);
  const windowUnavailable = unavailable(props?.capabilities?.window_size);
  const windowMode = customWindow ? "custom" : windowCurrent.mode;
  const windowError = customWindowError(windowWidth, windowHeight);
  const windowSaved = "窗口大小已保存，完全退出并重新打开应用后生效";

  return (
    <div className="drawer-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={`${app.name} 的应用设置`}>
        <header className="drawer-header">
          <AppIcon app={app} />
          <div>
            <strong title={app.name}>{app.name}</strong>
            <span title={packageName}>{packageName}</span>
          </div>
          <button className="icon-button" aria-label="关闭应用设置" onClick={onClose}>
            <X size={16} />
          </button>
        </header>
        {launchable && (
          <div className="drawer-actions">
            <Button kind="primary" icon={Play} disabled={Boolean(busy)} onClick={() => onLaunch(app)}>
              打开应用
            </Button>
            <Button icon={Trash2} disabled={Boolean(busy)} onClick={() => onRemove(app)}>
              卸载
            </Button>
          </div>
        )}

        <section className="drawer-section">
          <h3>
            <Cpu size={16} /> 翻译
          </h3>
          <AppTranslation
            packageName={packageName}
            name={app.name}
            row={row}
            status={status}
            error={error}
            busy={busy}
            act={act}
            Button={Button}
          />
        </section>

        <section className="drawer-section">
          <h3>
            <AppWindow size={16} /> 窗口
          </h3>
          <div className="setting-row">
            <div>
              <strong>打开时的窗口大小</strong>
              <p>
                选一个比例时，窗口取这块屏幕八成范围内能放下的最大尺寸，换显示器也不用重设；也可以自己填写宽和高。
                每次重新打开应用都按这里的大小；选“默认”则由 Android 决定。只在独立窗口模式下有效。应用不支持的比例，
                Android 可能会调整窗口或给画面加黑边。
              </p>
            </div>
          </div>
          <div className="window-choices" role="radiogroup" aria-label={`${packageName} 的窗口大小`}>
            {WINDOW_CHOICES.map(([key, title, use, shape]) => (
              <button
                key={key || "default"}
                role="radio"
                aria-checked={windowMode === key}
                className={windowMode === key ? "selected" : ""}
                disabled={Boolean(busy) || Boolean(windowUnavailable)}
                onClick={() => {
                  if (key === "custom") {
                    setCustomWindow(true);
                    return;
                  }
                  setCustomWindow(false);
                  if (key !== windowCurrent.mode || windowCurrent.mode === "custom")
                    onSetting("window", key, windowSaved);
                }}
              >
                <span className="window-shape" aria-hidden="true">
                  {shape && (
                    <i
                      style={
                        shape[0] >= shape[1]
                          ? { width: 26, height: Math.round((26 * shape[1]) / shape[0]) }
                          : { width: Math.round((26 * shape[0]) / shape[1]), height: 26 }
                      }
                    />
                  )}
                </span>
                <span className="window-text">
                  <strong>{title}</strong>
                  <small>{use}</small>
                </span>
              </button>
            ))}
          </div>
          {windowMode === "custom" && (
            <div className="gpu-custom">
              <label>
                <span>宽（逻辑像素）</span>
                <input
                  inputMode="numeric"
                  value={windowWidth}
                  maxLength={4}
                  onChange={(e) => setWindowWidth(e.target.value.replace(/\D/g, ""))}
                  placeholder="例如 1280"
                />
              </label>
              <label>
                <span>高（逻辑像素）</span>
                <input
                  inputMode="numeric"
                  value={windowHeight}
                  maxLength={4}
                  onChange={(e) => setWindowHeight(e.target.value.replace(/\D/g, ""))}
                  placeholder="例如 720"
                />
              </label>
              <Button
                icon={Check}
                disabled={
                  Boolean(busy) ||
                  Boolean(windowError) ||
                  Boolean(windowUnavailable) ||
                  customWindowValue(windowWidth, windowHeight) === storedWindow
                }
                title={windowError}
                onClick={() => onSetting("window", customWindowValue(windowWidth, windowHeight), windowSaved)}
              >
                保存
              </Button>
              {windowError && (windowWidth || windowHeight) && <span className="field-error">{windowError}</span>}
            </div>
          )}
          {windowUnavailable && <p className="drawer-note">{windowUnavailable}</p>}
        </section>

        <section className="drawer-section">
          <h3>
            <MonitorSmartphone size={16} /> 图形
          </h3>
          <div className="setting-row">
            <div>
              <strong>GPU 标识</strong>
              <p>
                应用读到的 GPU 厂商和名称，OpenGL ES 和 Vulkan 报告同一个身份。有的游戏按名称选择渲染路径，
                换一个常见的移动 GPU 名称可能更稳定，效果需要逐个应用试。只改身份，不改功能、扩展和实际的 GPU。
              </p>
            </div>
          </div>
          <Segmented
            label={`${packageName} 的 GPU 标识`}
            value={gpuMode}
            disabled={Boolean(busy) || Boolean(gpuUnavailable)}
            options={GPU_CHOICES}
            onChange={(mode) => {
              if (mode === "custom") {
                setCustom(true);
                return;
              }
              setCustom(false);
              onSetting("gpu", mode, "GPU 标识已保存，完全退出并重新打开应用后生效");
            }}
          />
          {gpuMode === "" && !gpuUnavailable && (
            <p className="drawer-note">
              跟随全局：{gpuLabel(props?.gpu_identity_global) || "真实 GPU"}
              {/^(?:com\.android|org\.lineageos)\./.test(packageName) && "（Android 自带的应用不跟随全局值，使用真实 GPU）"}
            </p>
          )}
          {gpuMode === "custom" && (
            <div className="gpu-custom">
              <label>
                <span>厂商</span>
                <input value={vendor} maxLength={82} onChange={(e) => setVendor(e.target.value)} placeholder="例如 ARM、Qualcomm" />
              </label>
              <label>
                <span>渲染器（Vulkan 设备名）</span>
                <input value={renderer} maxLength={82} onChange={(e) => setRenderer(e.target.value)} placeholder="例如 Adreno (TM) 740" />
              </label>
              <Button
                icon={Check}
                disabled={Boolean(busy) || Boolean(customError) || customGpuValue(vendor, renderer) === stored}
                title={customError}
                onClick={() =>
                  onSetting("gpu", customGpuValue(vendor, renderer), "GPU 标识已保存，完全退出并重新打开应用后生效")
                }
              >
                保存
              </Button>
              {customError && (vendor || renderer) && <span className="field-error">{customError}</span>}
            </div>
          )}
          {gpuMode === "custom" && (
            <p className="drawer-note">
              厂商是 ARM 或 Qualcomm 时，Vulkan 也报告这家的厂商和驱动标识；其他厂商在 Vulkan 里只改设备名。
            </p>
          )}
          {gpuUnavailable && <p className="drawer-note">{gpuUnavailable}</p>}
        </section>

        <section className="drawer-section">
          <h3>
            <MousePointerClick size={16} /> 输入
          </h3>
          <div className="setting-row">
            <div>
              <strong>触屏兼容</strong>
              <p>
                把鼠标的按下、拖动和抬起当作触摸，适合只认触摸的游戏。手柄和其他输入不受影响。
                {touch.enabled ? "当前：开启。" : "当前：关闭。"}
              </p>
            </div>
            <Segmented
              label={`${packageName} 的触屏兼容`}
              value={touch.override}
              disabled={Boolean(busy) || Boolean(touchUnavailable)}
              options={[
                ["", `默认（${touch.legacy ? "开" : "关"}）`, "跟随 Waydroid 的 persist.waydroid.fake_touch 列表"],
                ["1", "开", "鼠标输入当作触摸"],
                ["0", "关", "保持鼠标输入，即使旧列表里有这个应用"],
              ]}
              onChange={(value) =>
                onSetting("touch", value, "触屏兼容已保存，完全退出并重新打开应用后生效")
              }
            />
          </div>
          {touchUnavailable && <p className="drawer-note">{touchUnavailable}</p>}
        </section>
        <p className="drawer-note">
          所有设置都在应用下次启动时生效：请先完全退出应用再打开。窗口大小、GPU 标识和触屏兼容不需要密码。
        </p>
      </aside>
    </div>
  );
}
