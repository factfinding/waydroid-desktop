#!/bin/sh
set -eu
installer_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
# The package scripts/build-deb.py builds for this checkout's version.
version=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$installer_dir/src/waydroid_desktop/__init__.py")
if grep -qx 'ID=debian' /etc/os-release; then
    default_package="$installer_dir/dist/waydroid-desktop_${version}_loong64.deb"
elif grep -qx 'ID=aosc' /etc/os-release; then
    default_package="$installer_dir/dist/waydroid-desktop_${version}_aosc_loongarch64.deb"
else
    echo "开发预览目前开放 Debian 和 AOSC OS 安装适配。" >&2
    exit 1
fi
installer_package=${1:-"$default_package"}
if [ ! -f "$installer_package" ]; then
    echo "未找到安装包 $installer_package，请先运行 scripts/build-deb.py。" >&2
    exit 1
fi
installer_package=$(realpath -- "$installer_package")
if [ "$(id -u)" -eq 0 ]; then
    apt-get install -- "$installer_package"
else
    sudo apt-get install -- "$installer_package"
fi
echo "请从应用菜单打开 Waydroid 桌面，完成环境安装。"
