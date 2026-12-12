import React from "react";
import {
  Check,
  Cpu,
  Database,
  Gauge,
  Grid2X2,
  HardDrive,
  Layers,
  LoaderCircle,
  Pause,
  Play,
  RefreshCw,
  Square,
  TriangleAlert,
  Zap,
} from "lucide-react";
import { compileStatus, formatBytes } from "./compile.mjs";
import { formatDuration } from "./duration.mjs";

export { formatBytes };

// Berberis translation: the global AOT policy and FP defaults (settings page)
// and one application's translation settings and caches (app center).

export const basename = (path) => String(path || "").split("/").pop();

// The guest system libraries (status.aot.system): progress, size, queue and
// failures in one line.
export function systemSummary(system) {
  if (!system) return "";
  const parts = [`已编译 ${system.published}/${system.jobs}`];
  if (system.bytes) parts.push(formatBytes(system.bytes));
  if (system.queued) parts.push(`排队 ${system.queued}`);
  if (system.failed) parts.push(`失败 ${system.failed}`);
  if (system.no_entry) parts.push(`无入口 ${system.no_entry}`);
  const failures = (system.failures || [])
    .slice(0, 3)
    .map((failure) => `${basename(failure.path)}：${failure.reason}`);
  return [parts.join(" · "), ...failures].join("；");
}

// One row per package: AOT state from the broker, JIT sizes measured by root
// inside the container, names and icons from the launcher list.
export function cacheRows(status, apps) {
  const names = new Map((apps || []).map((app) => [app.package, app]));
  const jit = status?.jit || {};
  const rows = new Map();
  for (const entry of status?.aot?.apps || []) {
    rows.set(entry.package, { ...entry, jit: jit[entry.package] || null });
  }
  for (const [name, size] of Object.entries(jit)) {
    if (!rows.has(name))
      rows.set(name, {
        package: name,
        policy: "default",
        compile: status?.aot?.mode === "all",
        sources: 0,
        jobs: 0,
        published: 0,
        bytes: 0,
        queued: 0,
        failed: 0,
        no_entry: 0,
        profile_waiting: 0,
        profile_offsets: 0,
        private_bytes: 0,
        failures: [],
        jit: size,
      });
  }
  return [...rows.values()]
    .map((row) => ({
      ...row,
      app: names.get(row.package),
      total: row.bytes + row.private_bytes + (row.jit?.bytes || 0),
    }))
    .sort((a, b) => b.total - a.total || a.package.localeCompare(b.package));
}

export function Segmented({ value, options, disabled, onChange, label }) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      {options.map(([key, title, hint]) => (
        <button
          key={key}
          role="radio"
          aria-checked={value === key}
          className={value === key ? "selected" : ""}
          disabled={disabled}
          title={hint}
          onClick={() => value !== key && onChange(key)}
        >
          {title}
        </button>
      ))}
    </div>
  );
}

// The per-application choice reads differently in the two modes: in "all"
// the default compiles, in "selected" only the "on" choice does.
export function policyOptions(mode) {
  return mode === "selected"
    ? [
        ["default", "不编译", "只编译选中的应用：这个应用不预编译"],
        ["on", "选中", "预编译这个应用，并排在最前"],
        ["off", "关闭", "无论哪种模式都不预编译"],
      ]
    : [
        ["default", "编译", "跟随全局：在空闲时预编译"],
        ["on", "优先", "排在最前预编译"],
        ["off", "关闭", "无论哪种模式都不预编译"],
      ];
}

// berberis.fz_ignore as persisted: "1" ignore, "0" exact, unset default.
export function fzChoice(value) {
  return value === "1" ? "ignore" : value === "0" ? "exact" : "default";
}

// Per-app keys are lower case (Waydroid's ConfigParser lower-cases them).
export function appFz(fz, pkg) {
  return fzChoice(fz?.apps?.[String(pkg).toLowerCase()]);
}

// One per-app choice covers FZ, NaN and estimate handling; "custom" when
// they were set apart (e.g. by hand), which the segmented control shows
// unselected. Settings the helper does not report (older helpers) are ignored.
export function appFp(fz, nan, pkg, estimate) {
  const choices = [fz, nan, estimate].filter(Boolean).map((settings) => appFz(settings, pkg));
  return choices.every((choice) => choice === choices[0]) ? choices[0] : "custom";
}

export function fpOptions(fzGlobal, nanGlobal, estimateGlobal) {
  const describe = (choice, fast, exact) => (choice === "exact" ? exact : fast);
  const fallback = [
    describe(fzGlobal, "忽略 FZ", "精确 FZ"),
    describe(nanGlobal, "快速 NaN", "精确 NaN"),
    ...(estimateGlobal === undefined ? [] : [describe(estimateGlobal, "精确倒数", "ARM 估算值")]),
  ].join("、");
  return [
    ["default", "跟随", `跟随默认设置（${fallback}）`],
    ["ignore", "快速", "FZ/DN 只记录不生效，NaN 结果只保证仍是 NaN，倒数估算直接算精确值：速度与普通浮点相同"],
    ["exact", "精确", "按 ARM 精确模拟 FZ、DN、NaN 结果和倒数估算值：结果一致，较慢"],
  ];
}

// The FP settings of a status: {fz, nan, estimate} and the global choices.
export function fpSettings(status) {
  const fz = status?.fz;
  const nan = status?.nan;
  const estimate = status?.estimate;
  return {
    fz,
    nan,
    estimate,
    fzGlobal: fzChoice(fz?.global),
    nanGlobal: fzChoice(nan?.global),
    estimateGlobal: estimate ? fzChoice(estimate.global) : undefined,
  };
}

// Settings page: what applies to every application. `act` runs one
// translation request as a job and reloads the status.
export function TranslationSettings({ status, error, busy, act, Button }) {
  const aot = status?.aot;
  // Older helpers report no FP settings; the controls stay hidden then.
  const { fz, nan, estimate, fzGlobal, nanGlobal, estimateGlobal } = fpSettings(status);
  const jitTotal = Object.values(status?.jit || {}).reduce((sum, size) => sum + (size?.bytes || 0), 0);
  const disabled = Boolean(busy) || !aot;
  // Older translation libraries report only "active".
  const running = aot?.running || (aot?.active ? [aot.active] : []);

  return (
    <>
      {error && (
        <div className="inline-notice warning">
          <TriangleAlert size={17} /> {error}
        </div>
      )}
      <section className="panel settings-panel">
        <div className="panel-heading">
          <div>
            <h2>
              <Database size={19} /> 翻译：预编译
            </h2>
            <p>
              ARM 应用的代码会被提前翻译成本机代码（AOT），减少首次运行的卡顿。
              更换翻译库后，缓存会按这里的策略重新编译。每个应用的设置和缓存在“应用中心”的应用设置里。
            </p>
          </div>
          <Button
            icon={aot?.paused ? Play : Pause}
            disabled={disabled}
            onClick={() =>
              act(
                aot?.paused ? "继续预编译" : "暂停预编译",
                { action: aot?.paused ? "resume" : "pause" },
                aot?.paused ? "预编译已继续" : "预编译已暂停，正在运行的编译已停止",
              )
            }
          >
            {aot?.paused ? "继续编译" : "暂停编译"}
          </Button>
        </div>
        <fieldset disabled={disabled}>
          <div className="mode-grid">
            {[
              ["all", Grid2X2, "全部应用", "安装的所有 ARM 应用都在空闲时预编译；可在应用设置里单独关闭某个应用。"],
              ["selected", Zap, "只编译选中的应用", "只预编译在应用设置里设为“选中”的应用，节省时间和磁盘；其他应用照常用 JIT 运行。"],
            ].map(([key, Icon, title, detail]) => (
              <button
                key={key}
                className={`mode-card compact ${aot?.mode === key ? "selected" : ""}`}
                aria-pressed={aot?.mode === key}
                onClick={() =>
                  aot?.mode !== key &&
                  act("切换预编译范围", { action: "mode", mode: key }, "预编译范围已更新")
                }
              >
                <div className="mode-title">
                  <strong>
                    <Icon size={16} /> {title}
                  </strong>
                  <span className="radio-indicator">
                    {aot?.mode === key && <Check size={12} />}
                  </span>
                </div>
                <p>{detail}</p>
              </button>
            ))}
          </div>
          {aot?.max_workers > 1 && (
            <div className="setting-row cache-workers">
              <div>
                <strong>同时编译</strong>
                <p>
                  同时运行几个编译任务，一个应用的多个库可以并行编译。越多编得越快，
                  但编译虽然只用空闲 CPU，仍会和正在使用的应用共享处理器核心、缓存和内存带宽。
                  单个大库的耗时不会缩短。
                </p>
              </div>
              <Segmented
                label="同时编译的任务数"
                value={aot.workers}
                disabled={disabled}
                options={Array.from({ length: aot.max_workers }, (_, i) => [
                  i + 1,
                  `${i + 1} 个`,
                  i === 0 ? "默认，对正在使用的应用影响最小" : `同时编译 ${i + 1} 个库`,
                ])}
                onChange={(workers) =>
                  act("修改同时编译数", { action: "workers", workers }, `已改为同时编译 ${workers} 个`)
                }
              />
            </div>
          )}
          {aot?.system && (
            <div className="setting-row cache-workers">
              <div>
                <strong>系统库</strong>
                <p>
                  所有 ARM 应用都会加载的系统库（libc、libm、动态链接器等，共 {aot.system.sources} 个）。
                  只编译一次、所有应用共享，不受上面的范围选择影响，并且最先编译。
                </p>
                <p>{systemSummary(aot.system)}</p>
              </div>
              <div className="cache-system-actions">
                <Segmented
                  label="系统库预编译"
                  value={aot.system.policy}
                  disabled={disabled}
                  options={[
                    ["on", "编译", "默认，所有应用共享，最先编译"],
                    ["off", "不编译", "系统库照常用 JIT 运行；已有的编译结果继续使用"],
                  ]}
                  onChange={(value) =>
                    act(
                      "设置系统库预编译",
                      { action: "system", value },
                      value === "on" ? "系统库会优先预编译" : "系统库不再预编译",
                    )
                  }
                />
                <Button
                  icon={RefreshCw}
                  disabled={disabled || aot.system.policy !== "on"}
                  onClick={() =>
                    act("重新编译系统库", { action: "system-rebuild" }, "已清除系统库的编译结果，正在重新编译")
                  }
                >
                  重新编译
                </Button>
              </div>
            </div>
          )}
        </fieldset>
        <div className="stats-grid cache-stats">
          <div className="stat-card">
            <span className="stat-icon">
              <Database size={21} />
            </span>
            <div>
              <span>AOT 预编译缓存</span>
              <strong>
                {aot ? `${formatBytes(aot.store.bytes + aot.store.private_bytes)} · ${aot.store.artifacts} 个产物` : "读取中"}
              </strong>
            </div>
          </div>
          <div className="stat-card">
            <span className="stat-icon">
              <Cpu size={21} />
            </span>
            <div>
              <span>JIT 持久缓存</span>
              <strong>{status ? (status.jit ? formatBytes(jitTotal) : "无法读取") : "读取中"}</strong>
            </div>
          </div>
          <div className="stat-card">
            <span className="stat-icon">
              <HardDrive size={21} />
            </span>
            <div>
              <span>Android 数据分区剩余</span>
              <strong>{aot ? formatBytes(aot.store.free) : "读取中"}</strong>
            </div>
          </div>
        </div>
        <div className="cache-activity">
          {!aot ? (
            <span>
              <LoaderCircle size={15} className="spin" /> 正在读取翻译缓存状态
            </span>
          ) : aot.paused ? (
            <span>
              <Pause size={15} /> 预编译已暂停。排队任务会在继续后开始。
            </span>
          ) : running.length ? (
            <span className="cache-running">
              {running.map((task) => (
                <span key={`${task.path}@${task.offset}`} title={task.path}>
                  <LoaderCircle size={15} className="spin" /> 正在编译{" "}
                  <strong>{task.system ? "系统库" : task.packages.join("、") || basename(task.path)}</strong> 的{" "}
                  {basename(task.path)}
                  {task.rebuild ? "（重新编译）" : ""}
                  {Number.isFinite(task.elapsed) ? ` · 已运行 ${formatDuration(task.elapsed)}` : ""}
                  {` · CPU ${formatDuration(task.cpu)}，上限 ${formatDuration(task.budget)}`}
                </span>
              ))}
            </span>
          ) : (
            <span>
              <Check size={15} /> 没有正在运行的系统预编译。
            </span>
          )}
          {aot && (
            <span className="cache-queue">
              待编译 {aot.queue.priority + aot.queue.jobs} 个
              {aot.queue.priority ? `（优先 ${aot.queue.priority}）` : ""}
              {aot.queue.retries ? `，待重试 ${aot.queue.retries}` : ""}
              {aot.private_active ? `；应用私有编译：${aot.private_active.packages.join("、") || aot.private_active.uid}` : ""}
            </span>
          )}
        </div>
      </section>

      {fz && (
        <section className="panel settings-panel">
          <div className="panel-heading">
            <div>
              <h2>
                <Gauge size={19} /> 翻译：浮点精度
              </h2>
              <p>
                游戏、音视频和图像类应用常会打开 ARM 的 FZ（把极小的非规格化数清零）和 DN（默认 NaN）。
                LoongArch 没有这些模式，精确模拟要逐条检查，最多会慢十倍；乘加指令还要单独检查 NaN 才能得到和
                ARM 一样的 NaN 位模式。快速模式只记录这些设置：极小数值（绝对值小于约 1e-38）保留原值，
                NaN 结果仍是 NaN、只是位模式可能不同，其余结果完全相同，这也是 box64 等转译器的默认做法。
                倒数和平方根倒数估算（FRECPE/FRSQRTE）在快速模式下直接算出精确值，比 ARM 的估算值更准，
                但位模式不同。
                这里是默认值，个别应用可以在应用设置里单独设置。修改在应用下次启动时生效。
              </p>
            </div>
          </div>
          <div className="setting-row">
            <div>
              <strong>FZ 处理</strong>
              <p>FZ（非规格化数清零）对没有单独设置的应用的处理方式。</p>
            </div>
            <Segmented
              label="FZ 的默认处理方式"
              value={fzGlobal === "exact" ? "exact" : "ignore"}
              disabled={Boolean(busy)}
              options={[
                ["ignore", "忽略 FZ（推荐）", "只记录，不清零，速度与普通浮点相同"],
                ["exact", "精确模拟", "和 ARM 完全一致地清零，开启 FZ 的代码明显变慢"],
              ]}
              onChange={(value) =>
                act(
                  "修改 FZ 默认处理方式",
                  // The translator default is to ignore FZ: store nothing for it.
                  { action: "fz", value: value === "ignore" ? "default" : "exact" },
                  "已保存，应用下次启动时生效",
                )
              }
            />
          </div>
          {nan && (
            <div className="setting-row">
              <div>
                <strong>NaN 处理</strong>
                <p>DN（默认 NaN）只记录不生效，乘加不再单独检查 NaN。只影响 NaN 结果的位模式。</p>
              </div>
              <Segmented
                label="NaN 的默认处理方式"
                value={nanGlobal === "exact" ? "exact" : "ignore"}
                disabled={Boolean(busy)}
                options={[
                  ["ignore", "快速（推荐）", "NaN 结果只保证仍是 NaN，速度更快"],
                  ["exact", "精确模拟", "NaN 位模式和 ARM 一致，开启 DN 或乘加较多的代码变慢"],
                ]}
                onChange={(value) =>
                  act(
                    "修改 NaN 默认处理方式",
                    { action: "nan", value: value === "ignore" ? "default" : "exact" },
                    "已保存，应用下次启动时生效",
                  )
                }
              />
            </div>
          )}
          {estimate && (
            <div className="setting-row">
              <div>
                <strong>倒数估算</strong>
                <p>
                  ARM 的 FRECPE/FRSQRTE 只给出约 8 位精度的估算值，通常再经牛顿迭代修正。LoongArch
                  没有对应指令，查表模拟较慢；快速模式直接算出精确的倒数和平方根倒数。
                </p>
              </div>
              <Segmented
                label="倒数估算的默认处理方式"
                value={estimateGlobal === "exact" ? "exact" : "ignore"}
                disabled={Boolean(busy)}
                options={[
                  ["ignore", "精确值（推荐）", "比 ARM 估算值更准，位模式不同，速度更快"],
                  ["exact", "ARM 估算值", "和 ARM 位模式一致，大量使用估算的代码变慢"],
                ]}
                onChange={(value) =>
                  act(
                    "修改倒数估算默认处理方式",
                    { action: "estimate", value: value === "ignore" ? "default" : "exact" },
                    "已保存，应用下次启动时生效",
                  )
                }
              />
            </div>
          )}
        </section>
      )}
    </>
  );
}

// App center: one application's translation settings and caches. `row` is
// its cacheRows() entry (undefined while the status is being read).
export function AppTranslation({ packageName, name, row, status, error, busy, act, Button }) {
  const aot = status?.aot;
  const { fz, nan, estimate, fzGlobal, nanGlobal, estimateGlobal } = fpSettings(status);
  const named = !packageName.startsWith("uid:");
  const disabled = Boolean(busy) || !aot;
  if (!status)
    return (
      <p className="drawer-note">
        {error ? (
          <>
            <TriangleAlert size={14} /> {error}
          </>
        ) : (
          <>
            <LoaderCircle size={14} className="spin" /> 正在读取翻译状态
          </>
        )}
      </p>
    );
  const reasons = (row?.failures || []).map((f) => `${basename(f.path)}：${f.reason}`).join("\n");
  const total = row?.total || 0;
  return (
    <>
      <div className="setting-row">
        <div>
          <strong>预编译</strong>
          <p>
            {aot?.mode === "selected"
              ? "当前只编译选中的应用：选中后这个应用会排在最前预编译。"
              : "当前编译全部应用：可以把这个应用设为优先，或单独关闭。"}
            “关闭”只停止新的预编译，已有缓存继续使用。
          </p>
        </div>
        <Segmented
          label={`${packageName} 的预编译设置`}
          value={row?.policy || "default"}
          disabled={disabled || !named}
          options={policyOptions(aot?.mode)}
          onChange={(policy) =>
            act(
              "修改应用预编译设置",
              { action: "app", package: packageName, policy },
              policy === "on"
                ? aot?.mode === "selected"
                  ? "已选中，会排在最前预编译"
                  : "已设为优先预编译"
                : policy === "off"
                  ? "已关闭预编译；已有缓存仍会使用"
                  : aot?.mode === "selected"
                    ? "已取消选中；已有缓存仍会使用"
                    : "已恢复跟随全局设置",
            )
          }
        />
      </div>
      {fz && (
        <div className="setting-row">
          <div>
            <strong>浮点精度</strong>
            <p>FZ、NaN 和倒数估算的处理方式。默认值在“设置 → 翻译：浮点精度”。</p>
          </div>
          <Segmented
            label={`${packageName} 的浮点精度`}
            value={appFp(fz, nan, packageName, estimate)}
            disabled={Boolean(busy) || !named}
            options={fpOptions(fzGlobal, nanGlobal, estimateGlobal)}
            onChange={(value) =>
              act(
                "修改应用浮点设置",
                nan
                  ? { action: "fp-app", package: packageName, value }
                  : { action: "fz-app", package: packageName, value },
                "已保存，应用下次启动时生效",
              )
            }
          />
        </div>
      )}
      <div className="app-cache-stats">
        <div className="cache-cell">
          <span className="cache-label">AOT 预编译</span>
          <strong>
            {row?.jobs ? `${row.published}/${row.jobs}` : "—"}{" "}
            <small>{formatBytes((row?.bytes || 0) + (row?.private_bytes || 0))}</small>
          </strong>
          <span className="cache-flags">
            {row?.queued > 0 && <span className="badge">排队 {row.queued}</span>}
            {row?.failed > 0 && (
              <span className="badge amber" title={reasons}>
                失败 {row.failed}
              </span>
            )}
            {row?.no_entry > 0 && (
              <span className="badge" title={`没有可静态发现的函数入口，运行时使用 JIT：\n${reasons}`}>
                无入口 {row.no_entry}
              </span>
            )}
            {row?.profile_waiting > 0 && (
              <span
                className="badge"
                title={`代码超过 32 MiB 的库只编译实际运行过的函数：运行时收集到 1024 个函数位置后才开始编译，之前使用 JIT。已收集 ${row.profile_offsets || 0} 个。`}
              >
                等待 profile {row.profile_waiting}
              </span>
            )}
            {row && !row.compile && row.jobs > 0 && <span className="badge">未启用</span>}
          </span>
        </div>
        <div className="cache-cell">
          <span className="cache-label">JIT 持久缓存</span>
          <strong>{row?.jit ? formatBytes(row.jit.bytes) : "—"}</strong>
        </div>
        <div className="cache-actions">
          <Button
            disabled={disabled || !named || !row?.jobs}
            title="删除并按优先级重新预编译"
            onClick={() =>
              act(
                `重新编译 ${name}`,
                { action: "rebuild", package: packageName },
                "已删除旧缓存并排到最前重新编译",
              )
            }
          >
            重新编译
          </Button>
          <select
            aria-label={`清理 ${packageName} 的缓存`}
            disabled={disabled || !named || !total}
            value=""
            onChange={(e) =>
              e.target.value &&
              act(
                `清理 ${name} 的缓存`,
                { action: "clear", package: packageName, scope: e.target.value },
                "缓存已清理",
              )
            }
          >
            <option value="">清理…</option>
            <option value="aot">AOT 预编译</option>
            <option value="jit">JIT 缓存</option>
            <option value="all">全部</option>
          </select>
        </div>
      </div>
      <p className="drawer-note">翻译设置的修改需要管理员授权；清理 JIT 缓存需要先停止应用。</p>
    </>
  );
}

// Settings page: the ART compilation of the applications' Java/Kotlin code,
// which Android's daily idle job would do. `compile("start" | "cancel")`.
// Hidden when the helper reports no state (an older desktop helper).
export function AppCompile({ status, busy, compile, Button }) {
  if (!status || !Object.hasOwn(status, "dexopt")) return null;
  const view = compileStatus(status.dexopt);
  return (
    <section className="panel settings-panel">
      <div className="panel-heading">
        <div>
          <h2>
            <Layers size={19} /> 应用预编译（ART）
          </h2>
          <p>
            Android 应用的 Java/Kotlin 代码由 ART 提前编译成本机代码，启动更快、更省 CPU。
            Android 原本每天在设备空闲时，按使用应用时记录下的常用代码自动编译一次，
            但 Waydroid 里的 Android 不会进入空闲状态，所以要在这里运行。
            装了新应用、更新了应用，或常用的应用用了一段时间后点一次即可，没有变化的应用会被跳过。
            编译在后台进行，可能需要几分钟，期间 CPU 较忙；关闭本窗口不会中断。
          </p>
        </div>
        <Button
          icon={view.running ? Square : Play}
          disabled={Boolean(busy)}
          onClick={() => compile(view.running ? "cancel" : "start")}
        >
          {view.running ? "停止编译" : "开始编译"}
        </Button>
      </div>
      <div className="cache-activity">
        <span className={view.tone === "warning" ? "compile-warning" : ""}>
          {view.running ? (
            <LoaderCircle size={15} className="spin" />
          ) : view.tone === "warning" ? (
            <TriangleAlert size={15} />
          ) : (
            <Check size={15} />
          )}{" "}
          {view.text}
        </span>
      </div>
    </section>
  );
}
