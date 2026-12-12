// The ART compilation of the applications (status.dexopt, written by the
// helper's runner): one status line for the settings page.
import { formatDuration } from "./duration.mjs";

export function formatBytes(value) {
  if (!value) return "0 B";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let index = 0;
  let amount = value;
  while (amount >= 1024 && index < units.length - 1) {
    amount /= 1024;
    index++;
  }
  return `${amount >= 100 || index === 0 ? amount.toFixed(0) : amount.toFixed(1)} ${units[index]}`;
}

// "12月11日 20:05" in local time.
export function formatTime(seconds) {
  const date = new Date(Number(seconds) * 1000);
  if (!Number.isFinite(date.getTime())) return "";
  const pad = (value) => String(value).padStart(2, "0");
  return `${date.getMonth() + 1}月${date.getDate()}日 ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

const STAGES = { downgrade: "降级不常用的应用", main: "编译", supplementary: "补充编译" };

// {running, tone: "" | "warning", text}. `now` in seconds.
export function compileStatus(state, now = Date.now() / 1000) {
  if (!state) return { running: false, tone: "", text: "还没有在这里编译过。" };
  const started = formatTime(state.started);
  const packages = state.packages || {};
  if (state.state === "running") {
    const stage = STAGES[state.stage] || "准备";
    const percent = state.stage ? ` ${state.percent || 0}%` : "";
    return {
      running: true,
      tone: "",
      text: `正在${stage}${percent} · 已运行 ${formatDuration(now - state.started)}`,
    };
  }
  if (state.state === "finished") {
    // Most runs find nothing new: every application skipped.
    const parts =
      packages.performed || packages.failed
        ? [`编译了 ${packages.performed || 0} 个应用`, ...(packages.skipped ? [`${packages.skipped} 个没有变化，已跳过`] : [])]
        : [`${packages.skipped || 0} 个应用都没有变化，不需要重新编译`];
    if (packages.failed) parts.push(`${packages.failed} 个失败（${(state.failed_packages || []).join("、")}）`);
    const freed = state.freed ? `；清理了 ${formatBytes(state.freed)} 过期文件` : "";
    return {
      running: false,
      tone: packages.failed ? "warning" : "",
      text: `上次编译：${started}，用时 ${formatDuration(state.finished - state.started)}。${parts.join("，")}${freed}。`,
    };
  }
  if (state.state === "cancelled")
    return {
      running: false,
      tone: "",
      text: `上次编译（${started}）已停止，停止前编译了 ${packages.performed || 0} 个应用。`,
    };
  if (state.state === "interrupted")
    return {
      running: false,
      tone: "warning",
      text: `上次编译（${started}）没有完成：编译过程中主机重启了，或编译进程被中止，可以重新开始。`,
    };
  return {
    running: false,
    tone: "warning",
    text: `上次编译（${started}）失败：${state.error || "原因未知"}`,
  };
}
