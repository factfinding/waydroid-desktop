import argparse
import json
import os
from pathlib import Path

from . import __version__, berberis, distributions, doctor, runtime

CACHE_USAGE = """翻译缓存（Berberis）：
  waydroid-desktop berberis status
  waydroid-desktop berberis mode all|selected
  waydroid-desktop berberis pause|resume
  waydroid-desktop berberis workers 1-4
  waydroid-desktop berberis app PACKAGE on|off|default
  waydroid-desktop berberis clear PACKAGE [aot|jit|all] [--stop]
  waydroid-desktop berberis rebuild PACKAGE
应用预编译（ART，编译应用的 Java/Kotlin 代码）：
  waydroid-desktop dexopt [status|start|cancel]"""


def cache_command(words):
    """Terminal access to the same validated helper the GUI uses."""
    if not words or words == ["status"]:
        return berberis.status()
    action, rest = words[0], words[1:]
    params = {}
    if action == "mode" and len(rest) == 1:
        params["mode"] = rest[0]
    elif action in ("pause", "resume") and not rest:
        pass
    elif action == "workers" and len(rest) == 1 and rest[0].isdecimal():
        params["workers"] = int(rest[0])
    elif action == "rebuild" and len(rest) == 1:
        params["package"] = rest[0]
    elif action == "app" and len(rest) == 2:
        params.update(package=rest[0], policy=rest[1])
    elif action == "clear" and 1 <= len(rest) <= 3:
        stop = "--stop" in rest
        rest = [word for word in rest if word != "--stop"]
        params.update(package=rest[0], scope=rest[1] if len(rest) > 1 else "all", stop=stop)
    else:
        raise SystemExit(CACHE_USAGE)
    return berberis.manage(action, params)


def main():
    parser = argparse.ArgumentParser(description="Waydroid Desktop — LoongArch64 安装与启动",
                                     epilog=CACHE_USAGE, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--gtk", action="store_true", help="使用原生 GTK 前端")
    parser.add_argument("--software-ui", action="store_true", help="Electron 控制中心使用软件渲染")
    parser.add_argument("action", choices=("gui", "doctor", "status", "plan", "berberis", "dexopt"), default="gui", nargs="?")
    parser.add_argument("words", nargs=argparse.REMAINDER, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.action == "berberis":
        try:
            result = cache_command(args.words)
        except (RuntimeError, ValueError) as exc:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.action == "dexopt":
        words = args.words or ["status"]
        if len(words) != 1 or words[0] not in ("status", "start", "cancel"):
            raise SystemExit(CACHE_USAGE)
        try:
            result = berberis.compile_apps(words[0])
        except (RuntimeError, ValueError) as exc:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.words:
        parser.error("多余的参数：" + " ".join(args.words))
    if args.action == "gui":
        electron = Path("/usr/lib/waydroid-desktop/electron/electron")
        if electron.is_file() and not args.gtk:
            if os.geteuid() == 0:
                raise SystemExit("请以桌面用户启动 Waydroid Desktop")
            command = [str(electron), "/usr/lib/waydroid-desktop/shell"]
            if args.software_ui:
                command.append("--software-ui")
            os.environ.pop("ELECTRON_RUN_AS_NODE", None)
            os.execv(str(electron), command)
        from .app import main as gui_main
        return gui_main()
    if args.action == "doctor":
        result = doctor.collect()
    elif args.action == "status":
        result = runtime.status()
    else:
        adapter = distributions.for_system(doctor.os_release())
        from .bridge import release_summary
        result = dict(release=(release_summary() or {}).get("release"),
                      distribution=adapter.id if adapter else None,
                      packages=(adapter or distributions.ADAPTERS["debian"]).packages,
                      steps=["检查内核", "安装依赖和适配版 Waydroid", "下载并校验配套镜像",
                             "初始化容器", "启用容器服务", "以桌面用户启动 Android"],
                      preserves_existing=True)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
