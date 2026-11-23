# Waydroid Desktop

LoongArch64 Android 桌面应用与安装器的开发预览。独立于 Android 源码集成仓库。
0.3 使用 **Electron + React** 提供统一工作台，复用 Python 安装和运行后端；
保留 GTK4/libadwaita 前端。项目暂用此名，尚未发布远程仓库。

**0.3 页签目前是实验原型。** 已显示真实 Android 画面并验证输入，计算器/文件的
连续页签流程通过；早先的系统服务 watchdog 仍需跟踪，部分窗口尺寸与标题栏
仍待整合，不是稳定发行版。

当前范围：Debian（首先验证 forky/loong64）首次安装、环境检查、安装日志、
用户会话启动/停止、真实 Android 启动状态、应用图标/搜索/启动、APK 提交安装、
确认卸载、窗口模式/完整桌面分辨率/光标设置、浅深色主题、诊断日志导出。
新增 Android 页签工作区：由用户权限的私有 headless Sway 接管真实 Wayland 窗口，
WayVNC 经私有 Unix socket 和 Electron IPC 将画面、鼠标与键盘接入前端。
Seamless 应用各自成为页签，同一应用的多个任务可用“应用窗口”切换。
切回 Android 桌面后保留应用页签；软键盘归属当前应用，不另开页签。
在设置中选择“应用页签”后使用独立应用页签；完整桌面模式只有一个 Android 画面。
当前传输为像素复制，固定 1280×800、最高 30 fps，并非 DMA-BUF 零拷贝方案。
Helper 的按键映射和共享目录尚未迁移；按应用的 GPU 标识和触屏兼容已在应用中心。初版没有多实例、CPU/内存配额或在线更新。
当前配套镜像的卸载接口在 VM 返回 Binder 错误；前端会报告失败，成功卸载路径待
Android 侧修复后验证。Debian VM 的软件渲染路径已验证真实 Canvas、RGB565
SurfaceView 画面及鼠标/键盘输入，需配套本轮 Android 修复；不是所有应用的兼容保证。
AOSC OS（loongarch64）安装适配见下文“AOSC OS”；Arch 尚未开放，不能据此宣称跨发行版验证完成。
应用中心的每个应用都有“应用设置”（翻译、GPU 标识、触屏兼容），全局的翻译设置在“设置”页，见下文。
实际验证与内核兼容性发现见 [验证记录](docs/VALIDATION.md)。

## 构建与安装

在开发机准备 Python >= 3.12、Node.js >= 22.12、git、make、curl、dpkg-deb，
以及本项目和适配版 Waydroid 源码。前端静态资源可以在 x86_64 上构建，
目标机器不需要 Node/npm 开发工具：

```sh
npm ci
mkdir -p build/electron
curl -fL --retry 2 -o build/electron/electron-v43.7.7-linux-loong64.zip \
    https://github.com/darkyzhou/electron-loong64/releases/download/v43.7.7/electron-v43.7.7-linux-loong64.zip
python3 scripts/build-deb.py --waydroid-source ../waydroid \
    --electron-zip build/electron/electron-v43.7.7-linux-loong64.zip
# 在 Debian loong64 目标机器执行：
./install.sh
# 普通桌面用户运行，不使用 sudo：
waydroid-desktop
```

生成 `dist/waydroid-desktop_0.7.0_loong64.deb`，包含 Electron 运行库、前端资源和
固定提交的 Waydroid 宿主包。Electron 来自
[darkyzhou/electron-loong64](https://github.com/darkyzhou/electron-loong64/releases/tag/v43.7.7)
社区构建，非 Electron 官方 LoongArch 二进制；版本、URL 和 SHA-256 固定在
`data/electron.json`，打包前强制校验。该运行库要求 New-World LoongArch、
glibc >= 2.38 和 LSX；跨发行版还需要验证共享库与 Chromium 沙箱支持。
不添加 `--no-sandbox` 或安装 setuid Chromium 助手。

省略 `--electron-zip` 可构建 `waydroid-desktop_0.7.0_all.deb` 原生 GTK 版本。
`all` 仅表示 Python 前端不含本机二进制；Android 镜像仍严格限定 LoongArch64。
安装完整版本后可用 `waydroid-desktop --gtk` 打开原生前端；
`waydroid-desktop --software-ui` 仅关闭 Electron 的 GPU 加速，不改变 Android 渲染配置。
安装器在用户明确点击安装后，通过 polkit 授权安装容器、网络、Mesa/Weston、
音频依赖和适配版 Waydroid，下载配套镜像并初始化服务。Electron 软件包另依赖 Sway/WayVNC。

```sh
waydroid-desktop doctor  # JSON 环境检查，无需 GUI 或 root
waydroid-desktop plan    # 查看安装范围
waydroid-desktop status  # 查询用户会话、容器和 Android 启动状态
# 无图形环境的管理员也可安装；测试虚拟机选择软件渲染：
sudo /usr/libexec/waydroid-desktop-helper install --software
PYTHONPATH=src python3 -m unittest discover -s tests -v
npm test
npm run build
# 本机有图形会话及 Electron 系统库时，运行真实前端测试：
# 若 npm 没有执行 Electron 下载脚本，先运行 node node_modules/electron/install.js
npm run test:ui
# 开发启动（不要设置 ELECTRON_RUN_AS_NODE）：
npm start
```

支持正在运行的 systemd、4 KiB 页面、Binder IPC、namespaces、cgroups、seccomp filter。
还会直接探测当前镜像 Bionic 使用的 `newfstatat` / `fstat` / `getrlimit` / `setrlimit`
系统调用；部分 LoongArch 内核缺少兼容调用，宿主 glibc 的回退可能掩盖问题，
不能只检查页面大小和 Binder。内核提供 `la_ow_syscall` 模块时由特权助手加载并复核，
写入 `/etc/modules-load.d/waydroid-desktop.conf`，否则报告为内核不兼容。
应用只加载内核已提供的模块，不下载或替换内核。
Binder 的静态设备节点和 binderfs 都允许，不限定内核版本和页表层数。
内核配置无法读取时不会猜测兼容，授权安装时重新检查。
Electron 的 Android 页签使用自己的 Wayland 显示；原 GTK 路径在 Wayland 上复用桌面，
在 X11 上使用用户权限的嵌套 Weston。X11 完整交互路径仍需另行验证。
没有桌面的 SSH 环境只支持安装与诊断，不能直接启动图形会话。

### AOSC OS

AOSC 的 dpkg 架构名是 `loongarch64`，软件包名也与 Debian 不同，因此单独打包：

```sh
# 运行时用 ABBS 构建的同一固定提交的适配版 Waydroid（AOSC 依赖名、nftables）
python3 scripts/build-deb.py --distro aosc --waydroid-source ../waydroid \
    --runtime-deb ../release-waydroid-1.6.3-2/waydroid_1.6.3-2~pre20260811T115957Z_noarch.deb \
    --electron-zip build/electron/electron-v43.7.7-linux-loong64.zip
# 生成 dist/waydroid-desktop_0.8.0_aosc_loongarch64.deb；在 AOSC 上：
./install.sh
```

- 依赖用 `apt-get` 安装（AOSC 同时提供 oma）；仓库自带的 `waydroid` 没有 LoongArch 宿主补丁，
  安装器换成包内的适配版并执行 `apt-mark hold waydroid`，防止系统升级时被替换。
- 稳定源的 `lxc` 已带 seccomp，不再需要自建 LXC。
- 环境检查会识别仓库版 Waydroid 不支持 LoongArch64 的情况；16K 内核会提示改用 `-4k` 内核。
- 前端资源在 x86_64 上构建（vite 依赖的 rolldown/lightningcss 没有 loong64 预编译包）。

## 应用设置与翻译（Berberis）

应用中心里每个应用右上角的设置按钮打开它的“应用设置”，分三组：

- 翻译：预编译选择、浮点精度、AOT/JIT 缓存的大小与清理、重新编译。
- 图形：GPU 标识（`persist.waydroid.gpu_identity.<包名>`）：默认规则、真实 GPU、Mali-G77、
  Adreno 750 或自定义的 GL 厂商/渲染器名称。需要镜像支持 `ro.waydroid.gpu_identity_per_app=1`。
- 输入：触屏兼容（`persist.waydroid.fake_touch.<包名>`）：默认跟随旧的 `persist.waydroid.fake_touch`
  列表，或单独开、关。只转换鼠标输入；需要镜像支持 `ro.waydroid.fake_touch_per_app=1`。

GPU 标识和触屏兼容以桌面用户的 `waydroid prop set` 保存并读回，不需要密码；所有设置在应用下次启动时生效。
有缓存但没有桌面图标的软件包（系统服务等）列在应用中心下方的“其他软件包”里。
不属于某个应用的翻译设置在“设置”页的“翻译：预编译”和“翻译：浮点精度”。

`waydroid-desktop berberis ...` 命令和这些页面管理 Android 镜像中的 Berberis 缓存：

- AOT 预编译：全局模式“全部应用 / 只编译选中的应用”，暂停与继续，按应用清理或重新编译；
  显示已编译数、失败与“无入口”原因、占用空间和正在编译的任务。
- 单个应用的选择随模式显示：“全部应用”下是“编译 / 优先 / 关闭”，“只编译选中的应用”下是
  “不编译 / 选中 / 关闭”。在应用设置里点“选中”即选中该应用。
- 同时编译 1–4 个任务（默认 1）：一个应用的多个库可以并行编译。编译只用空闲 CPU，
  但仍与正在使用的应用共享处理器核心、缓存和内存带宽；单个大库的耗时不会缩短。
- JIT 持久缓存：按应用显示大小，可清理（需先停止应用，界面会确认后强制停止）。
- 策略保存在 Android 的 AOT 仓库中，更换翻译库后仍然有效：选“只编译选中的应用”时，
  部署新库后只重编这些应用。

实现：固定助手 `/usr/libexec/waydroid-desktop-berberis` 以 `lxc-attach` 运行容器内的
`/system/bin/berberis_aot ctl`，参数逐项校验，只转发服务返回的 JSON。polkit 按第一个参数
区分两个动作：`status` 对当前活动的桌面用户免密码，`manage ...` 需要管理员授权（缓存数分钟）。
需要支持 `ctl` 的 Berberis（2026-11-15 之后的翻译库）；旧镜像会提示不支持。

```sh
waydroid-desktop berberis status
waydroid-desktop berberis mode selected
waydroid-desktop berberis app com.example.game on
waydroid-desktop berberis clear com.example.game jit --stop
```

## 组件与数据边界

- `doctor.py`：只读能力检测，将缺少运行依赖标为可自动处理。
- `distributions.py`：发行版依赖和包管理器策略；按明确的 ID 适配，不把 ID_LIKE 当作兼容保证。
- `installer.py`：固定的特权操作，系统包、镜像 SHA-256、初始化、安装日志与锁。
- `runtime.py`：普通用户会话、Weston、应用和属性操作。
- `display.py`：私有 Sway/WayVNC 的启动回收，真实窗口枚举、焦点切换与关闭。
- `settings.py`：限定显示属性，校验数值，保存后读回，失败时尝试恢复并报告结果。
- `berberis.py`：翻译缓存请求的固定词表、特权助手入口与 JSON 结果校验；状态里附带各应用的 Waydroid 属性。
- `app_props.py`：按应用的 GPU 标识和触屏兼容，校验后以 `waydroid prop set` 保存并读回。
- `bridge.py`：普通用户 JSON-lines 服务，通过父子进程管道通信，不监听 HTTP 端口。
- `electron/`：主进程、沙箱 preload 和固定操作 IPC；本机文件选择和卸载确认在主进程。
- `ui/`：React 工作台、应用中心、设置、安装与诊断页面，无远程页面、字体或 CDN。
- `app.py`：保留的 GTK 前端；耗时任务在工作线程执行，特权操作独立进程。
- `data/release.json`：随系统软件包安装的 root 所有清单；初版没有远程动态清单。

Electron 渲染进程开启 sandbox、contextIsolation，禁用 Node integration，
只加载限定的本地自定义协议资源，拒绝新窗口、外部导航、网页权限和下载。
前端不接受任意 shell 命令；系统安装仍由既有 polkit 固定助手执行。
画面只经过权限为 0700 的用户运行目录中的 Unix socket，不开放 VNC/WebSocket TCP
端口。渲染进程不能指定 socket 路径或任意合成器命令；视频数据有背压，窗口编号
先与实际窗口列表比对。关闭主应用会先停止它启动的 Android 页签会话，保留数据；
不会接管已在独立窗口运行的会话，需用户先停止再从应用启动。
设置读取失败不会伪装成默认值。APK 安装接口为异步提交，界面不会仅凭退出码 0
声称安装完成；卸载会复查应用列表，失败时保留错误信息。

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
**独立应用页签要求 2026-10-10 的配套 Android 16 Seamless 修复**；软件渲染还需
2026-10-18 的 SHM 像素格式、viewport 裁剪边界及默认 gralloc 缓冲区元数据修复，
避免 RGB565、任务过渡图层和尺寸错配导致 HWC 退出。本轮在测试 VM
单独部署并保留回滚备份，桌面 deb 和公开旧镜像尚未捆绑这些 Android 组件。
因此 0.3 是开发预览，不能把安装旧公开镜像视为完整页签功能已就绪。
清单固定压缩/原始镜像哈希；信任来源是管理员安装的本软件包，SHA-256 本身不是发布者签名。
镜像原先验证环境为 AOSC；本项目的 Debian 测试记录另行记录，不扩大解释为所有环境兼容。

Waydroid 宿主源码来自 [factfinding/waydroid](https://github.com/factfinding/waydroid)，
固定提交 `1dd74506aa85ac0a8dab72c985b3e35b83b5efb5`。
构建使用 git archive，忽略工作区未提交修改；对应源码归档随包生成在 dist，发布时必须一起提供。
宿主代码遵循 GPL-3.0-or-later。本项目新代码使用 GPL-3.0-or-later；镜像各组件沿用自身许可证，
Google 应用适用其各自条款。该应用不是 Waydroid 官方发行版。

后续适配应按发行版新增依赖/包管理器策略，复用能力检测和界面；
尚需完成 Arch/AOSC 包、签名更新渠道、镜像升级回滚、配套 Seamless 镜像发布、共享纹理显示通道及更多 GPU 测试。
