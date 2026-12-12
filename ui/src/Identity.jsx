import React, { useEffect, useRef, useState } from "react";
import { Check, CircleHelp, ClipboardPaste, RotateCcw, Smartphone, TriangleAlert } from "lucide-react";
import {
  IDENTITY_FIELDS,
  IDENTITY_GROUPS,
  fieldError,
  identityDraft,
  identityRequest,
  identityWarnings,
  importIdentity,
  sameIdentity,
} from "./identity.mjs";

// The device identity Android reports (identity.py): saved overrides of the
// product and build strings, applied when Android next starts.
export function DeviceIdentity({ status, busy, save, Button }) {
  const configured = status?.configured;
  const current = status?.current || {};
  const [draft, setDraft] = useState(() => identityDraft(configured));
  const [pasting, setPasting] = useState(false);
  const [pasted, setPasted] = useState("");
  const [imported, setImported] = useState("");
  // The status is polled; only a change of the saved values replaces the form.
  const savedKey = useRef(JSON.stringify(configured || {}));
  useEffect(() => {
    const key = JSON.stringify(configured || {});
    if (key === savedKey.current) return;
    savedKey.current = key;
    setDraft(identityDraft(configured));
    setImported("");
  }, [configured]);

  if (!status) return null;
  const errors = Object.fromEntries(IDENTITY_FIELDS.map((field) => [field, fieldError(field, draft[field])]));
  const invalid = Object.values(errors).some(Boolean);
  const unchanged = sameIdentity(draft, identityDraft(configured));
  const overridden = IDENTITY_FIELDS.some((field) => configured?.[field]);
  const warnings = identityWarnings(draft, current, status.release);

  function readPasted() {
    const { values, found } = importIdentity(pasted);
    if (!found) {
      setImported("没有找到设备身份属性，请粘贴完整的 getprop 输出");
      return;
    }
    setDraft(values);
    setImported(`读取了 ${found} 项，检查后点“保存”`);
    setPasting(false);
    setPasted("");
  }

  return (
    <section className="panel settings-panel">
      <div className="panel-heading">
        <div>
          <h2>
            <Smartphone size={19} /> 设备身份
          </h2>
          <p>
            应用读到的品牌、型号和系统构建信息。留空的项使用镜像自带的值。
            保存后重启 Android 生效。Android 版本、安全补丁和硬件信息不在这里改。
          </p>
        </div>
        <Button icon={ClipboardPaste} disabled={Boolean(busy)} onClick={() => setPasting(!pasting)}>
          从手机导入
        </Button>
      </div>
      {status.pending && (
        <div className="inline-notice warning">
          <TriangleAlert size={17} /> 已保存的设备身份还没有生效，重启 Android 后生效。
        </div>
      )}
      {pasting && (
        <div className="identity-import">
          <p>
            在一台真实手机上运行 <code>adb shell getprop</code>，把输出整个粘贴到这里。
            只读取上面这些字段，序列号、IMEI 等唯一标识不会被读取。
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
      {imported && !pasting && <p className="identity-note">{imported}</p>}
      <fieldset disabled={Boolean(busy)}>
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
                    placeholder={current[field] || "（空）"}
                    onChange={(e) => setDraft({ ...draft, [field]: e.target.value })}
                  />
                  {errors[field] && <em>{errors[field]}</em>}
                </label>
              ))}
            </div>
          </div>
        ))}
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
          <CircleHelp size={15} /> 灰色文字是 Android 现在报告的值。更换 Fingerprint 后，第一次启动会按系统更新处理：
          所有应用的代码缓存（包括翻译缓存）会清空重建，启动更慢。换身份后，账号可能要求重新验证设备。
        </div>
        <div className="settings-actions">
          <span>{overridden ? "正在使用自定义的设备身份。" : "正在使用镜像自带的设备身份。"}</span>
          <div className="identity-actions">
            <Button
              icon={RotateCcw}
              disabled={!overridden}
              onClick={() => save({}, "恢复镜像的设备身份")}
            >
              恢复镜像默认
            </Button>
            <Button
              kind="primary"
              icon={Check}
              disabled={invalid || unchanged}
              title={invalid ? Object.values(errors).find(Boolean) : undefined}
              onClick={() => save(identityRequest(draft), "保存设备身份")}
            >
              保存
            </Button>
          </div>
        </div>
      </fieldset>
    </section>
  );
}
