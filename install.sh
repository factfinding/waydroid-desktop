#!/bin/sh
set -eu
installer_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
installer_package=${1:-"$installer_dir/dist/waydroid-desktop_0.2.0_loong64.deb"}
installer_package=$(realpath -- "$installer_package")
if [ ! -f "$installer_package" ]; then
    echo "未找到安装包，请先运行 scripts/build-deb.py。" >&2
    exit 1
fi
if ! grep -qx 'ID=debian' /etc/os-release; then
    echo "开发预览仅开放 Debian 安装适配。" >&2
    exit 1
fi
if [ "$(id -u)" -eq 0 ]; then
    apt-get install -- "$installer_package"
else
    sudo apt-get install -- "$installer_package"
fi
echo "请从应用菜单打开 Waydroid 桌面，完成环境安装。"
