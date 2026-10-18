# Waydroid Desktop

LoongArch64 Android 桌面应用与安装器的开发预览。独立于 Android 源码集成仓库，
使用 Python 3、GTK4/libadwaita 和发行版原生软件包。项目暂用此名，尚未发布远程仓库。

当前范围：Debian（首先验证 forky/loong64）首次安装、环境检查、安装日志、
用户会话启动/停止、Android 启动状态、应用列表和多窗口切换。
Arch、AOSC 的自动安装适配尚未开放；不能据此宣称跨发行版验证完成。
实际验证与内核兼容性发现见 [验证记录](docs/VALIDATION.md)。

## 构建与安装

在开发机准备 Python >= 3.12、git、make、dpkg-deb，以及本项目和适配版 Waydroid 源码：

```sh
python3 scripts/build-deb.py --waydroid-source ../waydroid
# 在 Debian 目标机器执行（安装桌面程序及 GTK 依赖）：
./install.sh
# 普通桌面用户运行，不使用 sudo：
waydroid-desktop
```

生成 `dist/waydroid-desktop_0.1.0_all.deb`，内含固定提交的 Waydroid 宿主包。
`all` 表示宿主程序为 Python；Android 镜像严格限定 LoongArch64。
也可以直接用 `sudo apt install ./dist/waydroid-desktop_0.1.0_all.deb` 安装。
安装器在用户明确点击安装后，通过 polkit 授权安装容器、网络、Mesa/Weston、
音频依赖和适配版 Waydroid，下载配套镜像并初始化服务。

```sh
waydroid-desktop doctor  # JSON 环境检查，无需 GUI 或 root
waydroid-desktop plan    # 查看安装范围
waydroid-desktop status  # 查询用户会话、容器和 Android 启动状态
# 无图形环境的管理员也可安装；测试虚拟机选择软件渲染：
sudo /usr/libexec/waydroid-desktop-helper install --software
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

支持正在运行的 systemd、4 KiB 页面、Binder IPC、namespaces、cgroups、seccomp filter。
还会直接探测当前镜像 Bionic 使用的 `newfstatat` / `fstat` / `getrlimit` / `setrlimit`
系统调用；部分 LoongArch 内核缺少兼容调用，宿主 glibc 的回退可能掩盖问题，
不能只检查页面大小和 Binder。内核提供 `la_ow_syscall` 模块时由特权助手加载并复核，
写入 `/etc/modules-load.d/waydroid-desktop.conf`，否则报告为内核不兼容。
应用只加载内核已提供的模块，不下载或替换内核。
Binder 的静态设备节点和 binderfs 都允许，不限定内核版本和页表层数。
内核配置无法读取时不会猜测兼容，授权安装时重新检查。
Wayland 桌面复用现有显示；X11 启动路径使用用户权限运行嵌套 Weston，需另行验证。
没有桌面的 SSH 环境只支持安装与诊断，不能直接启动图形会话。

## 组件与数据边界

- `doctor.py`：只读能力检测，将缺少运行依赖标为可自动处理。
- `distributions.py`：发行版依赖和包管理器策略；按明确的 ID 适配，不把 ID_LIKE 当作兼容保证。
- `installer.py`：固定的特权操作，系统包、镜像 SHA-256、初始化、安装日志与锁。
- `runtime.py`：普通用户会话、Weston、应用和属性操作。
- `app.py`：GTK 主线程只更新界面；任务在工作线程执行，特权操作独立进程。
- `data/release.json`：随系统软件包安装的 root 所有清单；初版没有远程动态清单。

两张镜像的压缩文件和原始内容都通过校验后，才以目录重命名发布。
失败不删除 Android 用户数据，不覆盖已有镜像；包管理器安装的依赖不自动回滚。
已有配置进入管理模式，初版不提供自动升级、卸载数据或内核安装。
初始化失败会保留日志和镜像，部分初始化要求管理员根据日志修复，不自动重置。
下载缓存支持续传；安装过程不要关闭终端或强制杀进程。GUI 会在任务期间阻止关闭窗口。

默认目录：

| 内容 | 路径 |
| --- | --- |
| Android 镜像 | `/etc/waydroid-extra/images` |
| Android 数据 | `/var/lib/waydroid/data`（由 Waydroid 管理） |
| 下载缓存 | `/var/cache/waydroid-desktop` |
| 安装记录与日志 | `/var/lib/waydroid-desktop` |
| 用户会话日志 | `~/.local/state/waydroid-desktop/session.log` |

## 版本与来源

镜像固定为 [v0.2.3-lineage-23.2](https://github.com/factfinding/waydroid-loongarch64-builds/releases/tag/v0.2.3-lineage-23.2)，
Android 16 / LineageOS 23.2，2026-09-19 版本，包含 Google 服务；不包含之后的本地开发改动。
清单固定压缩/原始镜像哈希；信任来源是管理员安装的本软件包，SHA-256 本身不是发布者签名。
镜像原先验证环境为 AOSC；本项目的 Debian 测试记录另行记录，不扩大解释为所有环境兼容。

Waydroid 宿主源码来自 [factfinding/waydroid](https://github.com/factfinding/waydroid)，
固定提交 `1dd74506aa85ac0a8dab72c985b3e35b83b5efb5`。
构建使用 git archive，忽略工作区未提交修改；对应源码归档随包生成在 dist，发布时必须一起提供。
宿主代码遵循 GPL-3.0-or-later。本项目新代码使用 GPL-3.0-or-later；镜像各组件沿用自身许可证，
Google 应用适用其各自条款。该应用不是 Waydroid 官方发行版。

后续适配应按发行版新增依赖/包管理器策略，复用能力检测和界面；
尚需完成 Arch/AOSC 包、签名更新渠道、镜像升级回滚、APK 文件选择安装、自动化 GUI 回归及更多 GPU 测试。
