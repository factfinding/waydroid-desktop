import React, { useEffect, useRef, useState } from "react";
import {
  Check,
  CircleHelp,
  ClipboardPaste,
  MonitorSmartphone,
  RefreshCw,
  RotateCcw,
  Smartphone,
  TriangleAlert,
} from "lucide-react";
import { Segmented } from "./Translation.jsx";
import { customGpuError, customGpuValue, gpuChoice, gpuLabel } from "./appsettings.mjs";
import {
  GLOBAL_GPU_CHOICES,
  IDENTITY_FIELDS,
  IDENTITY_GROUPS,
  IDENTITY_PRESETS,
  dropPartitions,
  fieldError,
  identityDraft,
  identityRequest,
  identityWarnings,
  importIdentity,
  matchingPreset,
  presetState,
  sameIdentity,
  samePartitions,
} from "./identity.mjs";

// The device identity Android reports (identity.py): saved overrides of the
// product and build strings, applied when Android next starts, and the
// device-wide GPU identity (app_props.py), applied when an app next starts.
// The identity can be set while Android is stopped; the GPU identity is an
// Android property and needs `android` (running, its properties read).
export function DeviceIdentity({ status, android, gpuGlobal, busy, save, restart, Button }) {
  const configured = status?.configured;
  const savedPartitions = status?.partitions || {};
  const savedGpu = android ? gpuGlobal || "" : "";
  const current = status?.current || {};
  const [draft, setDraft] = useState(() => identityDraft(configured));
  const [partitions, setPartitions] = useState(savedPartitions);
  const [gpu, setGpu] = useState(savedGpu);
  const [customGpu, setCustomGpu] = useState(false);
  const [pasting, setPasting] = useState(false);
  const [pasted, setPasted] = useState("");
  const [imported, setImported] = useState("");
  // The status is polled; only a change of the saved values replaces the form.
  // The GPU is read once Android runs, which leaves identity edits alone.
  const savedKey = useRef(JSON.stringify([configured || {}, savedPartitions]));
  useEffect(() => {
    const key = JSON.stringify([configured || {}, savedPartitions]);
    if (key === savedKey.current) return;
    savedKey.current = key;
    setDraft(identityDraft(configured));
    setPartitions(savedPartitions);
    setImported("");
  }, [configured, savedPartitions]);
  useEffect(() => {
    setGpu(savedGpu);
    setCustomGpu(false);
  }, [savedGpu]);

  if (!status) return null;
  const errors = Object.fromEntries(IDENTITY_FIELDS.map((field) => [field, fieldError(field, draft[field])]));
  const choice = gpuChoice(gpu);
  const gpuMode = customGpu ? "custom" : choice.mode === "native" ? "" : choice.mode;
  const gpuError = android && gpuMode === "custom" ? customGpuError(choice.vendor, choice.renderer) : "";
  const invalid = Object.values(errors).some(Boolean) || Boolean(gpuError);
  const identityChanged =
    !sameIdentity(draft, identityDraft(configured)) || !samePartitions(partitions, savedPartitions);
  const gpuChanged = android && gpu !== savedGpu;
  const overridden = IDENTITY_FIELDS.some((field) => configured?.[field]) || Object.keys(savedPartitions).length > 0;
  const warnings = identityWarnings(draft, current, status.release);
  const preset = matchingPreset(draft, partitions);
  const savedPreset = matchingPreset(identityDraft(configured), savedPartitions);
  const partitionCount = Object.keys(partitions).length;

  function choosePreset(entry) {
    const state = presetState(entry);
    setDraft(state.draft);
    setPartitions(state.partitions);
    setGpu(state.gpu);
    setCustomGpu(false);
    setImported("");
  }
  function readPasted() {
    const { values, found } = importIdentity(pasted);
    if (!found) {
      setImported("没有找到设备身份属性，请粘贴完整的 getprop 输出");
      return;
    }
    setDraft(values);
    setPartitions({});
    setImported(`读取了 ${found} 项，检查后点“保存”`);
    setPasting(false);
    setPasted("");
  }
  function request(values, props, gpuValue) {
    return {
      values,
      props,
      gpu: gpuValue,
      identityChanged: !sameIdentity(values, identityDraft(configured)) || !samePartitions(props, savedPartitions),
      gpuChanged: android && gpuValue !== savedGpu,
    };
  }

  return (
    <section className="panel settings-panel">
      <div className="panel-heading">
        <div>
          <h2>
            <Smartphone size={19} /> 设备身份
          </h2>
          <p>
            应用读到的品牌、型号、系统构建信息和 GPU。可以选一款常见机型，也可以从自己的手机导入。
            留空的项使用镜像自带的值。品牌和构建信息重启 Android 后生效，GPU 在应用下次启动时生效。
            Android 版本、安全补丁和硬件信息不在这里改。
          </p>
        </div>
        <Button icon={ClipboardPaste} disabled={Boolean(busy)} onClick={() => setPasting(!pasting)}>
          从手机导入
        </Button>
      </div>
      {status.pending && (
        <div className="inline-notice warning identity-pending">
          <TriangleAlert size={17} />
          <span>
            {restart ? "已保存的设备身份还没有生效，重启 Android 后生效。" : "已保存的设备身份在下次启动 Android 时生效。"}
          </span>
          {restart && (
            <Button icon={RefreshCw} disabled={Boolean(busy)} onClick={restart}>
              立即重启 Android
            </Button>
          )}
        </div>
      )}
      {pasting && (
        <div className="identity-import">
          <p>
            在一台真实手机上运行 <code>adb shell getprop</code>，把输出整个粘贴到这里。
            只读取下面这些字段，序列号、IMEI 等唯一标识不会被读取。
          </p>
          <textarea
            value={pasted}
            rows={6}
            spellCheck={false}
            aria-label="getprop 输出"
            placeholder="[ro.product.brand]: [...]"
            onChange={(e) => setPasted(e.target.value)}
          />
          <Button icon={Check} disabled={!pasted.trim()} onClick={readPasted}>
            读取
          </Button>
        </div>
      )}
      <fieldset disabled={Boolean(busy)}>
        <div className="identity-group">
          <h3>常见机型</h3>
          <div className="identity-presets" role="radiogroup" aria-label="常见机型">
            {IDENTITY_PRESETS.map((entry) => (
              <button
                key={entry.id}
                role="radio"
                aria-checked={preset?.id === entry.id}
                className={`identity-preset ${preset?.id === entry.id ? "selected" : ""}`}
                onClick={() => choosePreset(entry)}
              >
                <strong>{entry.label}</strong>
                <span>{entry.note}</span>
                <small>GPU：{gpuLabel(entry.gpu)}</small>
              </button>
            ))}
          </div>
          {preset && <p className="identity-note">取自真机固件的属性：{preset.source}</p>}
          {imported && !pasting && <p className="identity-note">{imported}</p>}
        </div>
        {IDENTITY_GROUPS.map(([group, fields]) => (
          <div key={group} className="identity-group">
            <h3>{group}</h3>
            <div className="identity-grid">
              {fields.map(([field, label, source]) => (
                <label key={field} className={errors[field] ? "invalid" : ""}>
                  <span>
                    {label} <small>{source}</small>
                  </span>
                  <input
                    value={draft[field]}
                    maxLength={200}
                    spellCheck={false}
                    placeholder={current[field] || (android ? "（空）" : "镜像默认")}
                    onChange={(e) => {
                      setDraft({ ...draft, [field]: e.target.value });
                      setPartitions(dropPartitions(partitions, field));
                    }}
                  />
                  {errors[field] && <em>{errors[field]}</em>}
                </label>
              ))}
            </div>
          </div>
        ))}
        {partitionCount > 0 && (
          <p className="identity-note">
            另有 {partitionCount} 项分区属性使用真机的原始值（例如 system 或 vendor 分区自己的型号和 fingerprint）；
            改动对应字段后，这些分区跟随字段。
          </p>
        )}
        <div className="identity-group">
          <h3>
            <MonitorSmartphone size={14} /> GPU
          </h3>
          <p className="identity-note">
            没有单独设置 GPU 标识的应用使用这里的值，OpenGL ES 和 Vulkan 报告同一个身份。
            在应用设置里单独设置过的应用（例如原神）不受影响；Android 自带的应用始终使用真实 GPU。
          </p>
          {!android && (
            <div className="inline-notice">
              <CircleHelp size={17} /> GPU 标识保存在 Android 里，启动 Android 后在这里设置。
              {preset && ` ${preset.label} 的 GPU 是 ${gpuLabel(preset.gpu)}。`}
            </div>
          )}
          {android && (
            <Segmented
              label="全局 GPU 标识"
              value={gpuMode}
              options={GLOBAL_GPU_CHOICES}
              onChange={(mode) => {
                setCustomGpu(mode === "custom");
                setGpu(mode === "custom" ? customGpuValue(choice.vendor || "", choice.renderer || "") : mode);
              }}
            />
          )}
          {android && gpuMode === "custom" && (
            <div className="gpu-custom identity-gpu-custom">
              <label>
                <span>厂商</span>
                <input
                  value={choice.vendor}
                  maxLength={82}
                  onChange={(e) => setGpu(customGpuValue(e.target.value, choice.renderer))}
                  placeholder="例如 ARM、Qualcomm"
                />
              </label>
              <label>
                <span>渲染器（Vulkan 设备名）</span>
                <input
                  value={choice.renderer}
                  maxLength={82}
                  onChange={(e) => setGpu(customGpuValue(choice.vendor, e.target.value))}
                  placeholder="例如 Adreno (TM) 750"
                />
              </label>
              {gpuError && (choice.vendor || choice.renderer) && <span className="field-error">{gpuError}</span>}
            </div>
          )}
        </div>
        {warnings.length > 0 && (
          <div className="inline-notice warning identity-warnings">
            <TriangleAlert size={17} />
            <ul>
              {warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          </div>
        )}
        <div className="subtle-note">
          <CircleHelp size={15} />{" "}
          {android ? "灰色文字是 Android 现在报告的值。" : "Android 没有运行，留空的项使用镜像自带的值。"}
          更换 Fingerprint 后，第一次启动会按系统更新处理：
          所有应用的代码缓存（包括翻译缓存）会清空重建，启动更慢。换身份后，账号可能要求重新验证设备。
        </div>
        <div className="settings-actions">
          <span>
            {overridden
              ? savedPreset
                ? `已保存 ${savedPreset.label} 的设备身份。`
                : "已保存自定义的设备身份。"
              : "使用镜像自带的设备身份。"}
            {savedGpu ? ` 全局 GPU：${gpuLabel(savedGpu)}。` : ""}
          </span>
          <div className="identity-actions">
            <Button
              icon={RotateCcw}
              disabled={!overridden && !savedGpu}
              onClick={() => save(request({}, {}, ""), "恢复默认的设备身份")}
            >
              恢复镜像默认
            </Button>
            <Button
              kind="primary"
              icon={Check}
              disabled={invalid || (!identityChanged && !gpuChanged)}
              title={invalid ? Object.values(errors).find(Boolean) || gpuError : undefined}
              onClick={() => save(request(identityRequest(draft), partitions, gpu), "保存设备身份")}
            >
              保存
            </Button>
          </div>
        </div>
      </fieldset>
    </section>
  );
}
