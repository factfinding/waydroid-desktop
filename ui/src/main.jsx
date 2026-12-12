import React, { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  ArrowDownToLine,
  ArrowRight,
  Box,
  Check,
  CheckCircle2,
  ChevronRight,
  CircleHelp,
  CirclePause,
  CircleX,
  Command,
  Database,
  Download,
  ExternalLink,
  FileText,
  FolderOpen,
  Grid2X2,
  HardDrive,
  LayoutDashboard,
  LoaderCircle,
  Monitor,
  Moon,
  MousePointer2,
  Play,
  Plus,
  Power,
  RefreshCw,
  Search,
  Settings2,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Sun,
  Terminal,
  Trash2,
  TriangleAlert,
  Wifi,
  X,
} from "lucide-react";
import "./style.css";
import AppSettings from "./AppSettings.jsx";
import { DeviceIdentity } from "./Identity.jsx";
import { AppCompile, TranslationSettings, appFp, cacheRows, formatBytes } from "./Translation.jsx";
import { appTags } from "./appsettings.mjs";

const api = window.desktop;
const NAV = [
  ["home", LayoutDashboard, "工作台", "你的 Android，从这里开始"],
  ["apps", Grid2X2, "应用中心", "打开、安装和设置 Android 应用"],
  ["settings", Settings2, "设置", "显示、翻译和外观，调整每一处细节"],
  ["install", Download, "安装与环境", "为 Android 准备一个舒适的运行环境"],
  ["logs", Activity, "诊断", "了解任务进度，找到问题的线索"],
];
const errorText = (error) =>
  String(error?.message || error).replace(
    /^Error invoking remote method '[^']+': Error: /,
    "",
  );

function Button({ children, icon: Icon, kind = "", className = "", ...props }) {
  return (
    <button className={`button ${kind} ${className}`} {...props}>
      {Icon && <Icon size={17} />}
      {children}
    </button>
  );
}
function StateBadge({ state }) {
  const paused = state?.container === "FROZEN";
  const running = state?.boot === true;
  const starting = !paused && state?.session === "RUNNING";
  return (
    <span className={`badge ${running ? "success" : paused ? "amber" : ""}`}>
      <span className={`status-dot ${starting ? "pulse" : ""}`} />
      {running
        ? "Android 已启动"
        : paused
          ? "Android 已暂停"
          : starting
            ? "Android 启动中"
            : state?.initialized
              ? "Android 未运行"
              : "等待安装"}
    </span>
  );
}
function Empty({ icon: Icon = Box, title, detail, children }) {
  return (
    <div className="empty">
      <div className="empty-icon">
        <Icon size={30} strokeWidth={1.5} />
      </div>
      <h3>{title}</h3>
      <p>{detail}</p>
      {children}
    </div>
  );
}
function AppIcon({ app }) {
  return (
    <div className="app-icon">
      {app.icon ? (
        <img src={app.icon} alt="" />
      ) : (
        <span>{(app.name || app.package).slice(0, 1)}</span>
      )}
    </div>
  );
}
function AppTile({ app, disabled, onLaunch, onRemove, onSettings, tags }) {
  return (
    <article className="app-tile">
      <button
        className="app-launch"
        disabled={disabled}
        onClick={() => onLaunch(app)}
        aria-label={`打开 ${app.name}`}
      >
        <AppIcon app={app} />
        <strong title={app.name}>{app.name}</strong>
        <span title={app.package}>{app.package}</span>
        {tags?.length > 0 && (
          <span className="app-tags" title={tags.join("、")}>
            {tags.slice(0, 3).map((tag) => (
              <i key={tag}>{tag}</i>
            ))}
          </span>
        )}
        <span className="app-open">
          <Play size={12} fill="currentColor" /> 打开应用
        </span>
      </button>
      {onSettings && (
        <button
          className="app-settings-button icon-button"
          title={`${app.name} 的应用设置`}
          aria-label={`${app.name} 的应用设置`}
          onClick={() => onSettings(app)}
        >
          <Settings2 size={14} />
        </button>
      )}
      {onRemove && (
        <button
          className="remove-app icon-button"
          title={`卸载 ${app.name}`}
          aria-label={`卸载 ${app.name}`}
          disabled={disabled}
          onClick={() => onRemove(app)}
        >
          <Trash2 size={14} />
        </button>
      )}
    </article>
  );
}

function Desktop() {
  const [page, setPage] = useState("home");
  const [snapshot, setSnapshot] = useState(null);
  const [busy, setBusy] = useState("");
  const busyRef = useRef(false);
  const operation = useRef(0);
  const refreshing = useRef(false);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const [progress, setProgress] = useState(null);
  const [events, setEvents] = useState([]);
  const [apps, setApps] = useState([]);
  const [appsLoaded, setAppsLoaded] = useState(false);
  const [search, setSearch] = useState("");
  const [software, setSoftware] = useState(false);
  const [saved, setSaved] = useState(null);
  const [draft, setDraft] = useState(null);
  const [logs, setLogs] = useState("");
  // Translation status (AOT, JIT, FP) with the per-app Waydroid settings; read
  // through the status helper while the app center or the settings show it.
  const [translation, setTranslation] = useState(null);
  const [translationError, setTranslationError] = useState("");
  // The saved device identity without Android (identity-status): the panel
  // is usable before Android starts; translation.identity adds what the
  // running Android reports.
  const [savedIdentity, setSavedIdentity] = useState(null);
  const translationLoading = useRef(false);
  const [selectedApp, setSelectedApp] = useState(null);
  const [showPackages, setShowPackages] = useState(false);
  const [theme, setTheme] = useState(
    () => localStorage.getItem("desktop-theme") || "light",
  );
  const state = snapshot?.state || {};
  const report = snapshot?.report;
  const release = snapshot?.release;
  const boot = state.boot === true;
  // Waydroid freezes Android when no Android window is open and its screen
  // timeout passes. Opening an application or the Android desktop resumes it,
  // so the applications listed before the pause stay listed.
  const paused = state.container === "FROZEN";
  // Window settings saved during this Android start, applied at the next.
  const restartPending = state.restart_pending === true;
  const identityPending = state.identity_pending === true;
  // The setup wizard runs in the Android desktop. Until it finishes, Android
  // opens no application.
  const unprovisioned = boot && state.provisioned === false;
  const blockers = snapshot?.runtime_blockers || [];
  const canStart = Boolean(state.initialized && blockers.length === 0 && !busy);
  const checks = report?.checks || [];
  const installBlocked = checks.some((c) =>
    ["blocked", "unknown"].includes(c.state),
  );
  const currentNav = NAV.find((item) => item[0] === page);

  useEffect(() => {
    localStorage.setItem("desktop-theme", theme);
    const media = matchMedia("(prefers-color-scheme: dark)");
    const update = () =>
      (document.documentElement.dataset.theme =
        theme === "system" ? (media.matches ? "dark" : "light") : theme);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, [theme]);

  const refresh = useCallback(async (full = false) => {
    if (!api || busyRef.current || refreshing.current) return;
    refreshing.current = true;
    const revision = operation.current;
    try {
      const value = await api.snapshot(full);
      if (!busyRef.current && revision === operation.current) setSnapshot(value);
    } catch (error) {
      setProblem(errorText(error));
    } finally {
      refreshing.current = false;
    }
  }, []);

  useEffect(() => {
    if (!api) {
      setProblem("桌面服务未连接。请使用 waydroid-desktop 启动此应用。");
      return;
    }
    refresh(true);
    const timer = setInterval(() => refresh(), 8000);
    const unsubscribe = api.onProgress((event) => {
      if (event.event === "notice") {
        setNotice(event.message);
        return;
      }
      setEvents((previous) => [...previous.slice(-199), event.message]);
      if (typeof event.progress === "number")
        setProgress({ value: event.progress, message: event.message });
    });
    return () => {
      clearInterval(timer);
      unsubscribe();
    };
  }, [refresh]);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 7000);
    return () => clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (!boot) {
      setSaved(null);
      setDraft(null);
      if (paused) return;
      setAppsLoaded(false);
      setApps([]);
      return;
    }
    let active = true;
    api
      .apps()
      .then((values) => {
        if (active) {
          setApps(values);
          setAppsLoaded(true);
        }
      })
      .catch((error) => {
        if (active) setProblem(errorText(error));
      });
    return () => {
      active = false;
    };
  }, [boot, paused]);

  useEffect(() => {
    if (page !== "settings" || !boot) return;
    let active = true;
    api
      .settings()
      .then((values) => {
        if (active) {
          setSaved(values);
          setDraft(values);
        }
      })
      .catch((error) => {
        if (active) setProblem(errorText(error));
      });
    return () => {
      active = false;
    };
  }, [page, boot]);

  const loadTranslation = useCallback(async () => {
    if (!api || translationLoading.current) return;
    translationLoading.current = true;
    try {
      setTranslation(await api.cacheStatus());
      setTranslationError("");
    } catch (failure) {
      const text = errorText(failure);
      // A running mutation holds the bridge; the next poll catches up.
      if (!/请等待当前任务完成/.test(text)) setTranslationError(text);
    } finally {
      translationLoading.current = false;
    }
  }, []);

  const loadIdentity = useCallback(async () => {
    if (!api) return;
    try {
      setSavedIdentity(await api.identityStatus());
    } catch {
      setSavedIdentity(null);
    }
  }, []);

  useEffect(() => {
    if (page === "settings") loadIdentity();
  }, [boot, page, loadIdentity]);

  useEffect(() => {
    if (!boot) {
      setTranslation(null);
      setSelectedApp(null);
      return;
    }
    if (page !== "apps" && page !== "settings") return;
    loadTranslation();
    const timer = setInterval(loadTranslation, 10000);
    return () => clearInterval(timer);
  }, [boot, page, loadTranslation]);

  async function job(title, task, success) {
    if (busyRef.current) return;
    busyRef.current = true;
    operation.current++;
    setBusy(title);
    setProblem("");
    setProgress(null);
    setEvents((previous) => [...previous.slice(-199), title]);
    try {
      const result = await task();
      if (!result?.canceled)
        setNotice(result?.message || success || `${title}完成`);
      return result;
    } catch (error) {
      setProblem(errorText(error));
    } finally {
      busyRef.current = false;
      setBusy("");
      await refresh(true);
    }
  }
  // Android applications open as windows of the desktop session (in
  // full-desktop mode, inside the Android desktop window).
  const launch = (app) =>
    job(`打开 ${app.name}`, () => api.launch(app.package), `${app.name} 已在新窗口中打开`);
  const start = () =>
    job("启动 Android", () => api.start(), "Android 已启动，应用列表即将载入");
  const showDesktop = () =>
    job("打开 Android 桌面", () => api.desktop(), "Android 桌面已在新窗口中打开");
  const stop = () => job("停止 Android", () => api.stop());
  async function reloadApps() {
    await job("刷新应用列表", async () => {
      const values = await api.apps();
      setApps(values);
      setAppsLoaded(true);
    });
  }
  async function installApk() {
    await job("安装 APK", async () => {
      const result = await api.installApk();
      if (!result.canceled) {
        setApps(await api.apps());
        setAppsLoaded(true);
      }
      return result;
    });
  }
  async function remove(app) {
    await job(`卸载 ${app.name}`, async () => {
      const result = await api.remove(app.package);
      if (!result.canceled) setApps(await api.apps());
      return result;
    });
  }
  // One translation request (policy, caches, FP) as a job, then a re-read.
  const translate = (title, params, success) =>
    job(title, async () => {
      let result;
      try {
        result = await api.cache(params);
      } catch (failure) {
        // Clearing a JIT cache needs a stopped application; ask once more.
        if (params.action === "clear" && /is running/.test(errorText(failure)))
          result = await api.cache({ ...params, stop: true });
        else throw failure;
      }
      if (result?.canceled) return result;
      await loadTranslation();
      return { message: success };
    });
  // The ART compilation of the applications runs in the background; the
  // translation status (polled on this page) carries its progress.
  const compileApps = (action) =>
    job(action === "start" ? "开始预编译应用" : "停止预编译应用", async () => {
      const result = await api.dexopt(action);
      await loadTranslation();
      if (action === "cancel")
        return { message: result?.dexopt?.state === "running" ? "正在停止编译" : "编译已停止" };
      return { message: "正在后台编译应用，进度见“应用预编译”" };
    });
  // The device identity overrides (applied at the next Android start) and the
  // device-wide GPU identity (applied when an app next starts).
  const saveIdentity = (change, title) =>
    job(title, async () => {
      const done = [];
      if (change.identityChanged) {
        const result = await api.identity(change.values, change.props);
        if (result?.canceled) return result;
        done.push(result?.running ? "设备身份重启 Android 后生效" : "设备身份下次启动 Android 时生效");
      }
      if (change.gpuChanged) {
        await api.gpuIdentity(change.gpu);
        done.push("GPU 标识在应用下次启动时生效");
      }
      await Promise.all([loadTranslation(), loadIdentity()]);
      return { message: `已保存：${done.join("，")}` };
    });
  // A per-application Waydroid property (GPU identity, touch compatibility).
  const changeAppSetting = (app, kind, value, success) =>
    job(`修改 ${app.name} 的设置`, async () => {
      await api.appSetting({ package: app.package, kind, value });
      await loadTranslation();
      return { message: success };
    });
  async function saveSettings() {
    await job("保存显示设置", async () => {
      const result = await api.saveSettings(draft);
      setSaved(result.values);
      setDraft(result.values);
      return {
        message: result.restart_required
          ? "设置已保存，重启 Android 后完整生效"
          : result.changed
            ? "设置已保存"
            : "设置没有变化",
      };
    });
  }
  // Stops Android, waits until it has stopped and starts it again: saved
  // window, display and device identity settings apply.
  const restart = () =>
    job("重启 Android", () => api.restart(), "Android 已重新启动，应用列表即将载入");
  const openSettings = () =>
    launch({ package: "com.android.settings", name: "Android 系统设置" });
  const wizardHint = "请先在 Android 桌面中完成开机向导，完成前 Android 不会打开应用。";
  const pausedHint =
    "没有打开的 Android 窗口时，Android 会自动暂停。打开一个应用或 Android 桌面即可恢复。";
  const runtimeDescription = unprovisioned
    ? wizardHint
    : boot
    ? "应用和设置已经准备就绪。"
    : paused
      ? pausedHint
      : state.session === "RUNNING"
        ? "系统正在启动，应用列表将自动载入。"
        : state.initialized
          ? "环境已安装，随时开始你的 Android 体验。"
          : "完成一次安装，让 Android 应用成为桌面的一部分。";
  const filtered = apps.filter((app) =>
    `${app.name} ${app.package}`.toLowerCase().includes(search.toLowerCase()),
  );
  // Per-package translation rows; packages with caches or settings but no
  // launcher entry (services, uid:N) are listed apart.
  const translationRows = cacheRows(translation, apps);
  const rowFor = new Map(translationRows.map((row) => [row.package, row]));
  const tagsFor = (packageName) =>
    translation
      ? appTags({
          packageName,
          row: rowFor.get(packageName),
          props: translation.app_props,
          fp: appFp(translation.fz, translation.nan, packageName, translation.estimate),
          mode: translation.aot?.mode,
        })
      : [];
  const launcherPackages = new Set(apps.map((app) => app.package));
  const otherPackages = translationRows.filter(
    (row) =>
      !launcherPackages.has(row.package) &&
      (row.total || row.jobs || row.policy !== "default") &&
      row.package.toLowerCase().includes(search.toLowerCase()),
  );
  const selectedRow = selectedApp ? rowFor.get(selectedApp.package) : undefined;
  const statusFor = (check) =>
    check.state === "ok"
      ? "已就绪"
      : check.state === "fix"
        ? "自动配置"
        : check.state === "unknown"
          ? "待确认"
          : "需处理";

  return (
    <div className="desktop-shell">
      <aside className="sidebar">
        <a
          className="brand"
          href="#"
          onClick={(event) => {
            event.preventDefault();
            setPage("home");
          }}
        >
          <span className="brand-mark">
            <Smartphone size={25} />
          </span>
          <span>
            waydroid<small>DESKTOP</small>
          </span>
        </a>
        <div className="nav-caption">工作空间</div>
        <nav aria-label="主导航">
          {NAV.map(([key, Icon, title]) => (
            <button
              key={key}
              className={`nav-item ${page === key ? "active" : ""}`}
              aria-current={page === key ? "page" : undefined}
              onClick={() => setPage(key)}
            >
              <Icon size={19} />
              <span>{title}</span>
              {page === key && <span className="nav-dot" />}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="platform-card">
            <div className="platform-symbol">
              <Command size={19} />
            </div>
            <div>
              <strong>为 LoongArch 而来</strong>
              <span>Android × Linux</span>
            </div>
          </div>
          <div className="sidebar-version">
            <span>
              <i className={`status-dot ${snapshot ? "connected" : ""}`} />
              {snapshot ? "本地服务已连接" : "正在连接"}
            </span>
            <span>v{snapshot?.version || "0.3.0"}</span>
          </div>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <div className="breadcrumb">
            <span>我的工作空间</span>
            <ChevronRight size={14} />
            <strong>{currentNav[2]}</strong>
          </div>
          <div className="top-actions">
            <span className="preview-label">开发预览</span>
            <button
              className="icon-button"
              title="重新检测"
              aria-label="重新检测"
              disabled={Boolean(busy)}
              onClick={() => refresh(true)}
            >
              <RefreshCw size={17} />
            </button>
            <span className="avatar">W</span>
          </div>
        </header>
        <main>
          <div className="page-heading">
            <div>
              <h1>{currentNav[2]}</h1>
              <p>{currentNav[3]}</p>
            </div>
            <StateBadge state={state} />
          </div>
          {problem && (
            <div className="message error" role="alert">
              <TriangleAlert size={19} />
              <span>{problem}</span>
              <button
                className="icon-button"
                aria-label="关闭错误提示"
                onClick={() => setProblem("")}
              >
                <X size={16} />
              </button>
            </div>
          )}
          {busy && (
            <div className="message task" role="status">
              <LoaderCircle className="spin" size={18} />
              <span>
                {busy}
                <small>
                  {progress?.message || "请稍候，任务正在本机执行…"}
                </small>
              </span>
              {progress && <progress max="1" value={progress.value} />}
            </div>
          )}
          {(restartPending || identityPending) && !busy && (
            <div className="message task" role="status">
              <RefreshCw size={18} />
              <span>
                {restartPending && identityPending
                  ? "窗口、显示设置和设备身份已更改，重启 Android 后生效"
                  : identityPending
                    ? "设备身份已更改，重启 Android 后生效"
                    : "窗口和显示设置已更改，重启 Android 后生效"}
                <small>
                  重启会关闭打开的 Android 应用，请先保存应用内的工作。
                  {identityPending && "更换 Fingerprint 后第一次启动较慢。"}
                </small>
              </span>
              <Button disabled={Boolean(busy)} onClick={restart}>
                重启 Android
              </Button>
            </div>
          )}

          {page === "home" && (
            <>
              <section className="hero">
                <div className="hero-copy">
                  <div className="eyebrow">
                    <span /> ANDROID, AT HOME.
                  </div>
                  <h2>
                    你的应用，
                    <br />
                    更大的可能。
                  </h2>
                  <p>{runtimeDescription}</p>
                  <div className="hero-actions">
                    {state.initialized ? (
                      state.session === "RUNNING" ? (
                        <Button
                          icon={Monitor}
                          kind="mint"
                          disabled={!canStart}
                          onClick={showDesktop}
                        >
                          打开 Android 桌面
                        </Button>
                      ) : (
                        <Button
                          icon={Play}
                          kind="mint"
                          disabled={!canStart}
                          onClick={start}
                        >
                          启动 Android
                        </Button>
                      )
                    ) : (
                      <Button
                        icon={ArrowRight}
                        kind="mint"
                        onClick={() => setPage("install")}
                      >
                        开始安装
                      </Button>
                    )}
                    <button
                      className="hero-link"
                      onClick={() => setPage("apps")}
                    >
                      浏览应用 <ArrowRight size={16} />
                    </button>
                  </div>
                  <div className="hero-foot">
                    <ShieldCheck size={14} /> 本地运行 <span>·</span> 桌面融合{" "}
                    <span>·</span> 自由掌控
                  </div>
                </div>
                <div className="hero-art" aria-hidden="true">
                  <div className="orbit orbit-one" />
                  <div className="orbit orbit-two" />
                  <div className="floating-tile tile-a">
                    <Grid2X2 size={22} />
                  </div>
                  <div className="floating-tile tile-b">
                    <MousePointer2 size={22} />
                  </div>
                  <div className="android-shape">
                    <div className="antenna left" />
                    <div className="antenna right" />
                    <div className="android-head">
                      <i />
                      <i />
                    </div>
                    <div className="android-body" />
                    <div className="android-leg left" />
                    <div className="android-leg right" />
                  </div>
                  <div className="art-caption">
                    <span className="status-dot" /> MADE FOR YOUR DESKTOP
                  </div>
                </div>
              </section>
              <div className="stats-grid">
                <div className="stat-card">
                  <span className="stat-icon">
                    <Monitor size={21} />
                  </span>
                  <div>
                    <span>宿主系统</span>
                    <strong>{report?.distro?.PRETTY_NAME || "正在检测"}</strong>
                  </div>
                </div>
                <div className="stat-card">
                  <span className="stat-icon">
                    <ShieldCheck size={21} />
                  </span>
                  <div>
                    <span>内核</span>
                    <strong title={report?.kernel}>
                      {report?.kernel || "正在检测"}
                    </strong>
                  </div>
                </div>
                <div className="stat-card">
                  <span className="stat-icon">
                    <Wifi size={21} />
                  </span>
                  <div>
                    <span>Android 地址</span>
                    <strong>
                      {state.ip && !["UNKNOWN", "—"].includes(state.ip)
                        ? state.ip
                        : "尚未连接"}
                    </strong>
                  </div>
                </div>
              </div>
              <div className="section-heading">
                <h2>
                  你的应用{" "}
                  <span className="count">
                    {appsLoaded ? apps.length : "—"}
                  </span>
                </h2>
                <button className="text-button" onClick={() => setPage("apps")}>
                  查看全部 <ArrowRight size={15} />
                </button>
              </div>
              {appsLoaded && apps.length > 0 ? (
                <div className="app-grid home-apps">
                  {apps.slice(0, 5).map((app) => (
                    <AppTile
                      key={app.package}
                      app={app}
                      disabled={Boolean(busy) || !(boot || paused)}
                      onLaunch={launch}
                    />
                  ))}
                </div>
              ) : (
                <div className="panel">
                  <Empty
                    icon={Grid2X2}
                    title={boot ? "正在准备应用列表" : "应用，从启动开始"}
                    detail={
                      boot
                        ? "也可以前往应用中心手动刷新。"
                        : "Android 启动完成后，已安装的应用会出现在这里。"
                    }
                  />
                </div>
              )}
              <div className="section-heading">
                <h2>快捷操作</h2>
                <span className="section-caption">少一些步骤，多一些专注</span>
              </div>
              <div className="quick-grid">
                <button
                  className="quick-card"
                  disabled={!boot || Boolean(busy)}
                  onClick={installApk}
                >
                  <span className="quick-icon">
                    <Plus size={21} />
                  </span>
                  <div>
                    <strong>安装本地应用</strong>
                    <span>选择一个 APK 文件</span>
                  </div>
                  <ChevronRight size={17} />
                </button>
                <button
                  className="quick-card"
                  onClick={() => setPage("settings")}
                >
                  <span className="quick-icon">
                    <Settings2 size={21} />
                  </span>
                  <div>
                    <strong>调整使用体验</strong>
                    <span>窗口模式与显示设置</span>
                  </div>
                  <ChevronRight size={17} />
                </button>
                <button
                  className="quick-card"
                  disabled={state.session !== "RUNNING" || Boolean(busy)}
                  onClick={stop}
                >
                  <span className="quick-icon">
                    <Power size={21} />
                  </span>
                  <div>
                    <strong>停止 Android</strong>
                    <span>释放运行资源</span>
                  </div>
                  <ChevronRight size={17} />
                </button>
                <button
                  className="quick-card"
                  disabled={state.session !== "RUNNING" || Boolean(busy)}
                  onClick={restart}
                >
                  <span className="quick-icon">
                    <RefreshCw size={21} />
                  </span>
                  <div>
                    <strong>重启 Android</strong>
                    <span>应用已保存的设备身份和显示设置</span>
                  </div>
                  <ChevronRight size={17} />
                </button>
              </div>
            </>
          )}

          {page === "apps" && (
            <>
              <div className="apps-toolbar">
                <label className="search">
                  <Search size={18} />
                  <input
                    placeholder="搜索应用名称或包名"
                    aria-label="搜索应用"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                  {search && (
                    <button
                      className="icon-button"
                      aria-label="清空搜索"
                      onClick={() => setSearch("")}
                    >
                      <X size={14} />
                    </button>
                  )}
                </label>
                <Button
                  icon={RefreshCw}
                  disabled={!boot || Boolean(busy)}
                  onClick={reloadApps}
                >
                  刷新
                </Button>
                <Button
                  icon={Plus}
                  kind="primary"
                  disabled={!boot || Boolean(busy)}
                  onClick={installApk}
                >
                  安装 APK
                </Button>
              </div>
              <div className="section-heading">
                <h2>
                  全部应用{" "}
                  <span className="count">
                    {appsLoaded ? apps.length : "—"}
                  </span>
                </h2>
                <span className="section-caption">
                  点击图标在新窗口中打开，右上角
                  <Settings2 size={12} />
                  打开应用设置
                </span>
              </div>
              {translationError && boot && (
                <div className="inline-notice warning">
                  <TriangleAlert size={17} /> 读取应用的翻译和设置失败：{translationError}
                </div>
              )}
              {unprovisioned && (
                <div className="inline-notice warning">
                  <TriangleAlert size={17} /> {wizardHint}
                  <Button
                    icon={Monitor}
                    className="notice-action"
                    disabled={!canStart}
                    onClick={showDesktop}
                  >
                    打开 Android 桌面
                  </Button>
                </div>
              )}
              {paused && appsLoaded && (
                <div className="inline-notice">
                  <CirclePause size={17} /> {pausedHint}
                </div>
              )}
              {!(boot || (paused && appsLoaded)) ? (
                <div className="panel">
                  <Empty
                    icon={Power}
                    title={paused ? "Android 已暂停" : "先启动 Android"}
                    detail={runtimeDescription}
                  >
                    {state.session === "RUNNING" ? (
                      <Button
                        kind="primary"
                        icon={Monitor}
                        disabled={!canStart}
                        onClick={showDesktop}
                      >
                        打开 Android 桌面
                      </Button>
                    ) : (
                      <Button
                        kind="primary"
                        icon={Play}
                        disabled={!canStart}
                        onClick={start}
                      >
                        启动 Android
                      </Button>
                    )}
                  </Empty>
                </div>
              ) : !appsLoaded ? (
                <div className="panel">
                  <Empty
                    icon={LoaderCircle}
                    title="正在读取应用"
                    detail="首次启动可能需要一些时间。"
                  />
                </div>
              ) : filtered.length ? (
                <div className="app-grid">
                  {filtered.map((app) => (
                    <AppTile
                      key={app.package}
                      app={app}
                      disabled={Boolean(busy)}
                      onLaunch={launch}
                      onRemove={boot ? remove : undefined}
                      onSettings={boot ? setSelectedApp : undefined}
                      tags={tagsFor(app.package)}
                    />
                  ))}
                </div>
              ) : (
                <div className="panel">
                  <Empty
                    icon={Search}
                    title={search ? "没有找到这个应用" : "还没有可显示的应用"}
                    detail={
                      search
                        ? "试试其他名称或包名。"
                        : "安装一个 APK，或稍后刷新列表。"
                    }
                  />
                </div>
              )}
              {boot && otherPackages.length > 0 && (
                <>
                  <div className="section-heading">
                    <h2>
                      其他软件包 <span className="count">{otherPackages.length}</span>
                    </h2>
                    <button className="text-button" onClick={() => setShowPackages(!showPackages)}>
                      {showPackages ? "收起" : "显示"}
                    </button>
                  </div>
                  {showPackages && (
                    <div className="panel cache-table">
                      {otherPackages.map((row) => {
                        const app = { package: row.package, name: row.package };
                        return (
                          <button
                            className="cache-row package-row"
                            key={row.package}
                            onClick={() => setSelectedApp(app)}
                          >
                            <div className="cache-app">
                              <AppIcon app={app} />
                              <div>
                                <strong title={row.package}>{row.package}</strong>
                                <span>没有桌面图标的系统组件或服务</span>
                              </div>
                            </div>
                            <div className="cache-cell">
                              <span className="cache-label">AOT</span>
                              <strong>
                                {row.jobs ? `${row.published}/${row.jobs}` : "—"}{" "}
                                <small>{formatBytes(row.bytes + row.private_bytes)}</small>
                              </strong>
                            </div>
                            <div className="cache-cell">
                              <span className="cache-label">JIT</span>
                              <strong>{row.jit ? formatBytes(row.jit.bytes) : "—"}</strong>
                            </div>
                            <Settings2 size={15} />
                          </button>
                        );
                      })}
                    </div>
                  )}
                </>
              )}
              <div className="subtle-note">
                <CircleHelp size={15} /> APK 安装结果由 Android
                决定，提交后可刷新列表确认。应用设置在应用下次启动时生效。
              </div>
              {selectedApp && (
                <AppSettings
                  app={selectedApp}
                  launchable={launcherPackages.has(selectedApp.package)}
                  row={selectedRow}
                  status={translation}
                  error={translationError}
                  busy={busy}
                  act={translate}
                  onSetting={(kind, value, success) =>
                    changeAppSetting(selectedApp, kind, value, success)
                  }
                  onLaunch={(app) => {
                    setSelectedApp(null);
                    launch(app);
                  }}
                  onRemove={(app) => {
                    setSelectedApp(null);
                    remove(app);
                  }}
                  onClose={() => setSelectedApp(null)}
                  Button={Button}
                  AppIcon={AppIcon}
                />
              )}
            </>
          )}

          {page === "settings" && (
            <>
              <section className="panel settings-panel">
                <div className="panel-heading">
                  <div>
                    <h2>
                      <Monitor size={19} /> 显示与窗口
                    </h2>
                    <p>让 Android 以你喜欢的方式出现在桌面。</p>
                  </div>
                  <Button
                    icon={ExternalLink}
                    disabled={!boot || Boolean(busy)}
                    onClick={openSettings}
                  >
                    Android 系统设置
                  </Button>
                </div>
                {!boot && (
                  <div className="inline-notice">
                    <CircleHelp size={17} /> 启动 Android
                    后可以读取和修改这些设置。
                  </div>
                )}
                <fieldset disabled={!boot || !draft || Boolean(busy)}>
                  <div className="mode-grid">
                    <button
                      className={`mode-card ${draft?.seamless === true ? "selected" : ""}`}
                      aria-pressed={draft?.seamless === true}
                      onClick={() => setDraft({ ...draft, seamless: true })}
                    >
                      <div className="mode-illustration seamless-art">
                        <i />
                        <i />
                        <i />
                      </div>
                      <div className="mode-title">
                        <strong>独立窗口</strong>
                        <span className="radio-indicator">
                          {draft?.seamless === true && <Check size={12} />}
                        </span>
                      </div>
                      <p>每个应用是一个桌面窗口，和其他程序一样切换、缩放。</p>
                    </button>
                    <button
                      className={`mode-card ${draft?.seamless === false ? "selected" : ""}`}
                      aria-pressed={draft?.seamless === false}
                      onClick={() => setDraft({ ...draft, seamless: false })}
                    >
                      <div className="mode-illustration full-art">
                        <i />
                        <span>
                          <Grid2X2 size={25} />
                        </span>
                      </div>
                      <div className="mode-title">
                        <strong>完整桌面</strong>
                        <span className="radio-indicator">
                          {draft?.seamless === false && <Check size={12} />}
                        </span>
                      </div>
                      <p>所有应用在一个 Android 桌面窗口里打开和切换。</p>
                    </button>
                  </div>
                  <div className="setting-row">
                    <div>
                      <strong>完整桌面分辨率</strong>
                      <p>
                        宽、高同时设为 0 使用默认值；独立窗口模式下每个应用的窗口大小在应用设置里调。
                      </p>
                    </div>
                    <div className="resolution-inputs">
                      <input
                        type="number"
                        min="0"
                        max="3840"
                        aria-label="桌面宽度"
                        disabled={draft?.seamless}
                        value={draft?.width ?? 0}
                        onChange={(e) =>
                          setDraft({ ...draft, width: Number(e.target.value) })
                        }
                      />
                      <span>×</span>
                      <input
                        type="number"
                        min="0"
                        max="3840"
                        aria-label="桌面高度"
                        disabled={draft?.seamless}
                        value={draft?.height ?? 0}
                        onChange={(e) =>
                          setDraft({ ...draft, height: Number(e.target.value) })
                        }
                      />
                    </div>
                  </div>
                  <div className="setting-row">
                    <div>
                      <strong>独立光标图层</strong>
                      <p>改变鼠标光标的绘制方式，适用于部分光标显示异常。</p>
                    </div>
                    <button
                      role="switch"
                      aria-label="独立光标图层"
                      aria-checked={draft?.cursor || false}
                      className={`switch ${draft?.cursor ? "on" : ""}`}
                      onClick={() =>
                        setDraft({ ...draft, cursor: !draft.cursor })
                      }
                    >
                      <span />
                    </button>
                  </div>
                  <div className="setting-row">
                    <div>
                      <strong>跟随主机时区</strong>
                      <p>
                        Android 的时区与本机保持一致，一分钟内生效。关闭后可在
                        Android 系统设置中自选时区。
                      </p>
                    </div>
                    <button
                      role="switch"
                      aria-label="跟随主机时区"
                      aria-checked={draft?.timezone || false}
                      className={`switch ${draft?.timezone ? "on" : ""}`}
                      onClick={() =>
                        setDraft({ ...draft, timezone: !draft.timezone })
                      }
                    >
                      <span />
                    </button>
                  </div>
                  <div className="settings-actions">
                    <span>窗口和光标设置需要重启 Android 完整生效。</span>
                    <Button
                      kind="primary"
                      icon={Check}
                      disabled={JSON.stringify(saved) === JSON.stringify(draft)}
                      onClick={saveSettings}
                    >
                      保存设置
                    </Button>
                  </div>
                </fieldset>
              </section>
              {boot ? (
                <>
                  <TranslationSettings
                    status={translation}
                    error={translationError}
                    busy={busy}
                    act={translate}
                    Button={Button}
                  />
                  <AppCompile
                    status={translation}
                    busy={busy}
                    compile={compileApps}
                    Button={Button}
                  />
                </>
              ) : (
                <div className="inline-notice">
                  <CircleHelp size={17} /> 启动 Android 后可以管理翻译设置（预编译和浮点精度）和应用预编译。
                </div>
              )}
              <DeviceIdentity
                restart={state.session === "RUNNING" ? restart : undefined}
                status={(boot && translation?.identity) || savedIdentity}
                android={Boolean(boot && translation?.app_props)}
                gpuGlobal={translation?.app_props?.gpu_identity_global}
                busy={busy}
                save={saveIdentity}
                Button={Button}
              />
              <section className="panel settings-panel">
                <div className="panel-heading">
                  <div>
                    <h2>
                      <Sun size={19} /> 外观
                    </h2>
                    <p>选择这个控制中心的界面风格。</p>
                  </div>
                </div>
                <div className="theme-options">
                  {[
                    ["light", Sun, "浅色"],
                    ["dark", Moon, "深色"],
                    ["system", Monitor, "跟随系统"],
                  ].map(([key, Icon, title]) => (
                    <button
                      key={key}
                      className={`theme-option ${theme === key ? "selected" : ""}`}
                      aria-pressed={theme === key}
                      onClick={() => setTheme(key)}
                    >
                      <Icon size={18} />
                      {title}
                      {theme === key && <Check size={14} />}
                    </button>
                  ))}
                </div>
              </section>
              <div className="subtle-note">
                <CircleHelp size={15} />{" "}
                账户、通知、权限等设置可通过上方「Android 系统设置」打开。
              </div>
            </>
          )}

          {page === "install" && (
            <>
              <section className="release-card">
                <div className="release-icon">
                  <Smartphone size={30} />
                </div>
                <div>
                  <span className="eyebrow">配套 ANDROID 镜像</span>
                  <h2>
                    LineageOS 23.2 <span>/ Android 16</span>
                  </h2>
                  <p>
                    {release
                      ? `${release.release} · ${release.description}`
                      : "正在读取镜像信息"}
                  </p>
                </div>
                <span className="badge">LoongArch64</span>
              </section>
              <section className="panel">
                <div className="panel-heading">
                  <div>
                    <h2>
                      <ShieldCheck size={19} /> 环境检查
                    </h2>
                    <p>内核要求会在这里说明；可安装的依赖由安装程序处理。</p>
                  </div>
                  <Button
                    icon={RefreshCw}
                    disabled={Boolean(busy)}
                    onClick={() => refresh(true)}
                  >
                    重新检查
                  </Button>
                </div>
                <div className="check-list">
                  {checks.map((check) => (
                    <div key={check.id} className={`check-row ${check.state}`}>
                      <span className="check-icon">
                        {check.state === "ok" ? (
                          <CheckCircle2 size={19} />
                        ) : check.state === "fix" ? (
                          <Download size={19} />
                        ) : (
                          <TriangleAlert size={19} />
                        )}
                      </span>
                      <div>
                        <strong>{check.title}</strong>
                        <p>{check.detail}</p>
                      </div>
                      <span className={`check-label ${check.state}`}>
                        {statusFor(check)}
                      </span>
                    </div>
                  ))}
                </div>
              </section>
              <section className="panel settings-panel">
                <div className="setting-row">
                  <div>
                    <strong>使用软件渲染</strong>
                    <p>
                      适合没有 3D 加速的测试虚拟机，速度较慢。仅首次安装生效。
                    </p>
                  </div>
                  <button
                    role="switch"
                    aria-label="使用软件渲染"
                    aria-checked={software}
                    disabled={Boolean(busy) || state.initialized}
                    className={`switch ${software ? "on" : ""}`}
                    onClick={() => setSoftware(!software)}
                  >
                    <span />
                  </button>
                </div>
                <div className="install-bottom">
                  <p>
                    <ShieldCheck size={16} /> 安装依赖和镜像需要管理员授权。已有
                    Android 数据会保留。
                  </p>
                  <div className="install-actions">
                    <Button
                      icon={FolderOpen}
                      disabled={
                        !report ||
                        installBlocked ||
                        state.initialized ||
                        Boolean(busy)
                      }
                      title="镜像已经用浏览器或下载工具下载好时，从所在文件夹安装"
                      onClick={() =>
                        job("安装 Android 环境", () => api.installLocal(software))
                      }
                    >
                      使用已下载的镜像…
                    </Button>
                    <Button
                      icon={state.initialized ? Check : Download}
                      kind="primary"
                      disabled={
                        !report ||
                        installBlocked ||
                        state.initialized ||
                        Boolean(busy)
                      }
                      onClick={() =>
                        job("安装 Android 环境", () => api.install(software))
                      }
                    >
                      {state.initialized ? "环境已安装" : "安装 Android 环境"}
                    </Button>
                  </div>
                </div>
                {release?.downloads?.length > 0 && !state.initialized && (
                  <div className="download-list">
                    <p>
                      “安装 Android 环境”会从下面的地址下载镜像。下载很慢时，可以先用浏览器或下载工具把这两个文件下载到同一个文件夹，
                      再点“使用已下载的镜像”；两种方式都会校验 SHA-256。
                    </p>
                    {release.downloads.map((item) => (
                      <div key={item.file} className="download-row">
                        <strong>{item.file}</strong>
                        <span>{formatBytes(item.size)}</span>
                        <code>{item.url}</code>
                      </div>
                    ))}
                  </div>
                )}
                {progress && (
                  <progress
                    className="install-progress"
                    value={progress.value}
                    max="1"
                  />
                )}
              </section>
              <div className="subtle-note">
                <CircleHelp size={15} /> 当前安装适配支持 Debian 和 AOSC
                OS，需要 4 KiB 页面的内核。
              </div>
            </>
          )}

          {page === "logs" && (
            <>
              <div className="diagnostic-summary">
                <div className="diagnostic-symbol">
                  <Activity size={26} />
                </div>
                <div>
                  <h2>每一步，都有迹可循</h2>
                  <p>在这里查看当前任务与保存的安装、会话日志。</p>
                </div>
                <Button
                  icon={ArrowDownToLine}
                  disabled={Boolean(busy)}
                  onClick={() => job("导出日志", () => api.exportLogs())}
                >
                  导出日志
                </Button>
              </div>
              <section className="panel">
                <div className="panel-heading">
                  <h2>
                    <Terminal size={18} /> 任务记录
                  </h2>
                  <Button
                    icon={RefreshCw}
                    disabled={Boolean(busy)}
                    onClick={() =>
                      job("读取日志", async () => {
                        setLogs(await api.logs());
                      })
                    }
                  >
                    读取已保存日志
                  </Button>
                </div>
                <pre className="log-view" aria-label="任务日志">
                  {logs ||
                    events.join("\n") ||
                    "暂无任务记录。启动、安装和设置操作的进度会显示在这里。"}
                </pre>
              </section>
              <div className="subtle-note">
                <ShieldCheck size={15} />{" "}
                日志保留在本机，不会自动上传。分享前请检查是否包含个人信息。
              </div>
            </>
          )}
          <footer className="page-footer">
            <span>Waydroid Desktop</span>
            <span>为开放的桌面，打开更多可能。</span>
          </footer>
        </main>
      </div>
      {notice && (
        <div className="toast" role="status">
          <CheckCircle2 size={18} />
          <span>{notice}</span>
          <button
            className="icon-button"
            aria-label="关闭提示"
            onClick={() => setNotice("")}
          >
            <X size={15} />
          </button>
        </div>
      )}
    </div>
  );
}

createRoot(document.getElementById("root")).render(<Desktop />);
