# 开发预览验证记录 · 2026-10-18

测试环境为 `/data` 上的 `debian-loong64-test`：Debian forky/loong64、
KVM、4 vCPU、6 GiB 内存、KDE Plasma Wayland、未启用 Virtio GPU 3D。
这不是面向所有发行版的兼容性声明。

## 0.2 Electron / React 界面

- 打包 Electron **43.7.7** 社区 LoongArch 构建，固定归档 SHA-256；
  开发机的 `npm audit` 未报告已知漏洞。运行库的社区来源及最低 ABI 见 README。
- x86_64 WSL 图形会话和上述 Debian loong64 Plasma Wayland 均启动实际 Electron，
  使用真实 Python bridge，未替换为模拟运行状态；未禁用 Chromium 沙箱。
- 五个页面、十项环境检查、浅深色切换和重新加载后的主题保存通过。
  Debian VM 返回 `boot_completed=1`、真实 IP `192.168.240.2`，
  **14 个应用及真实 PNG 图标**正确加载，名称/包名过滤与清空搜索通过。
- 通过设置页面切换光标图层、点击保存、读回验证并恢复原值；未重启 Android。
  显示设置发生错误时的恢复行为、非法参数、停止/暂停状态限制有后端测试。
- 本机 Electron 主进程测试了原生对话框返回取消时不执行安装/卸载，以及选择
  导出路径后的真实日志写入；使用测试替身控制对话框返回值，未声称人工点击过
  KDE 文件选择器或输入过 polkit 密码。
- 原有 40 项测试加新后端边界测试共 **55 项**通过；Node IPC/资源边界测试 **3 项**通过。
  UI 脚本为 `scripts/ui-smoke.cjs`，截图在 `build/screenshots/`。
- 通过同一 bridge 实际安装私有 `org.waydroid.seamlessprobe` APK，并从应用列表确认。
  公开配套镜像的 Waydroid 卸载接口返回 Binder `Failed with code: -3`，CLI 仍退出 0；
  前端现在识别这种错误并明确报告未完成，不伪报成功。测试 APK 最后用管理员
  `waydroid shell -- pm uninstall org.waydroid.seamlessprobe` 清理并复查，原有应用保留。
  **当前镜像的前端卸载成功路径尚未通过**，需要后续修复 Android 侧接口。
- 当前 VM 在本轮检查时 Android 已运行；保留会话，未切换内核、重装镜像、清空数据，
  未重启或修改物理 AOSC 宿主的 Android。下文的停止状态为早期 GTK 测试记录。

Electron 控制中心显示通过不等于 Android 画面问题已修复。此轮未验收 Android
首次向导/应用的图形交互，也未嵌入 Android 画面或迁移 Helper 的全部功能。
在 VM 发现首页 CSS filter 阴影有绘制噪点，已去掉该效果；这不是对 Android
软件渲染故障的修复。最终安装包为 `waydroid-desktop_0.2.0_loong64.deb`；
正常运行不启用调试端口。测试时的临时 CDP 端口仅绑定 VM loopback，通过 SSH 转发，
结束后关闭调试实例与转发，重新启动普通实例。原生渲染进程验证 `NoNewPrivs=1`、
`Seccomp=2`，命令行没有 `--no-sandbox`。

## 0.1 安装与 GTK 验证

- 构建架构无关的桌面 `.deb` 和固定源码提交的适配版 Waydroid `.deb`。
- 在 Debian 从缺少 GTK、LXC、Waydroid 的环境开始安装；程序自动安装容器、
  网络、音频和图形依赖。Debian LXC 7.0.0 链接 libseccomp。
- 下载 v0.2.3 配套镜像，压缩文件与解压后的两张镜像 SHA-256 均通过；
  初始化、服务配置和重复安装时保留已有数据的路径通过。
- GTK 四个页面、十项检查实际加载。普通用户不能直接运行特权助手，
  助手拒绝未知操作，polkit 使用固定程序路径和管理员授权。
- 在 KDE XWayland 上测试嵌套 Weston 的 X11 后端和用户 Wayland socket 创建；
  不是独立 X11 桌面的完整 Android 回归。
- 核心测试覆盖损坏镜像、成对发布、已有安装/残留用户数据保护、
  页面大小、Binder 权限、架构、seccomp、系统调用与运行状态等边界。
  开发机和 Debian loong64 虚拟机均通过 **40/40**。
- 通过真实 GTK 按钮回调完成前台启动，检测到 `sys.boot_completed=1`，
  应用列表返回 **14** 个应用；多窗口属性切换并恢复原值，停止会话后确认 STOPPED。
  system/vendor incremental 均为 `1789785338`。该 VM 使用软件渲染，首次启动较慢。
  原来的先后台启动再显示窗口路径在首启时未完成显示初始化，现使用上游
  `waydroid show-full-ui` 的前台启动入口，并有回归测试固定这一行为。
- 二次前台启动后再次读取 14 个应用，通过设置应用行的“打开”按钮发出启动请求。
  Android 首次欢迎向导仍在前台，未替用户完成向导或账号设置；不声称已进入设置应用界面。
  此处“前台”来自 ActivityManager 记录：实际软件渲染窗口在最后观察时仍显示启动画面，
  即使 `sys.boot_completed=1`、`init.svc.bootanim=stopped`、`service.bootanim.exit=1`。
  **Android 交互画面尚未验收通过**，不能把后台启动成功等同于图形体验完整可用。
  最后已正常停止 Android，会话数据保留，桌面前端保持打开。
- Android 静态地址 `192.168.240.2`、网关 ping、DNS、外部 IP ping 通过，
  Android 内执行 curl 访问 `https://deb.debian.org/debian/` 得到 HTTP 200。
  上游 Waydroid 的 DHCP 租约查询不能显示此静态地址，前端使用网桥唯一 IPv4 邻居记录补充显示。

## 内核验证中发现的问题

`6.10.4-loong64-4k-pagesize-gxde-desktop+` 满足 4 KiB、静态 Binder、
namespaces 和 seccomp，但直接调用 `newfstatat` / `fstat` 返回 ENOSYS，
Android `/init` 无法启动。该环境已用于验证界面正确报告问题并禁用启动按钮。
不能只凭页面大小和 Binder 声称当前镜像兼容。

为继续运行测试，**仅在测试虚拟机**手工加入 AOSC 的
`7.1.13-aosc-main-4k` 内核与模块，使用 Debian update-initramfs 生成启动镜像。
来源是宿主已安装的 `linux-kernel-7.1.13` 软件包；vmlinuz SHA-256：

```text
ef980228ffc947863df59444be151db1d26c98bdaa3a1b0162f031da5cb92466
```

此内核冷启动、4 KiB、四级页表、BinderFS、SSH、QGA 与 Plasma Wayland 通过。
一次热重启在加载内核前遇到 UEFI CpuDxe 中断异常，冷启动恢复；不宣称已修复。
原 Debian 和 GXDE 内核以及磁盘快照均保留。

AOSC 默认加载 `la_ow_syscall`，Debian 没有这个默认配置；缺少模块时
`getrlimit` / `setrlimit` 返回 ENOSYS，Android keystore2 无法启动。
安装器现直接检测四个调用，内核提供该模块时自动加载并复核，
写入自身 modules-load 配置。模块不可用时明确拦截，不按版本号猜测。
测试内核的复制和切换是开发环境准备，**不属于安装器的自动操作**。

## 证据位置与测试边界

工作区 `logs/waydroid-desktop-*-20261018.*` 和
`logs/waydroid-desktop-kernel-20261018/` 保存安装、核心测试、GUI 和内核证据；
目标机 `/var/lib/waydroid-desktop/install.jsonl` 保存安装记录，
`~/.local/state/waydroid-desktop/session.log` 保存启动输出。
日志和截图是生成物，不提交到源码仓库。

安装通过不等于 Android 启动通过；界面以用户会话、容器状态以及
`sys.boot_completed` 分别展示。多发行版、真实 GPU、应用兼容、升级回滚
和正式签名分发仍需要后续验证。尚未验证 GUI 密码授权交互的自动化回归；
完整安装通过同一特权助手的管理员 CLI 入口执行。
