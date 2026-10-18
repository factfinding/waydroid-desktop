import argparse
import json
import os
from pathlib import Path

from . import __version__, doctor, runtime


def main():
    parser = argparse.ArgumentParser(description="Waydroid Desktop — LoongArch64 安装与启动")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--gtk", action="store_true", help="使用原生 GTK 前端")
    parser.add_argument("--software-ui", action="store_true", help="Electron 控制中心使用软件渲染")
    parser.add_argument("action", choices=("gui", "doctor", "status", "plan"), default="gui", nargs="?")
    args = parser.parse_args()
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
        result = dict(release="v0.2.3-lineage-23.2", packages=doctor.RUNTIME_PACKAGES,
                      steps=["检查内核", "安装依赖和适配版 Waydroid", "下载并校验配套镜像",
                             "初始化容器", "启用容器服务", "以桌面用户启动 Android"],
                      preserves_existing=True)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
