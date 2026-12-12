# Waydroid Desktop

LoongArch64 Android 桌面应用与安装器的开发预览。独立于 Android 源码集成仓库。
使用 **Electron + React** 提供统一工作台，复用 Python 安装和运行后端；
保留 GTK4/libadwaita 前端。项目暂用此名。

当前范围：Debian（首先验证 forky/loong64）首次安装、环境检查、安装日志、
用户会话启动/停止、真实 Android 启动状态、应用图标/搜索/启动、APK 提交安装、
确认卸载、窗口模式/完整桌面分辨率/光标设置、浅深色主题、诊断日志导出。

Android 应用直接是桌面的窗口：工作台的“启动 Android”在后台启动会话，应用中心里
打开的应用各自成为一个桌面窗口（独立窗口模式，`persist.waydroid.multi_windows=true`），
“打开 Android 桌面”在一个窗口里显示完整的 Android 界面。画面走 Waydroid 自己的
hwcomposer（DMA-BUF），不经过本应用；关闭本应用不会停止 Android 和已打开的应用。
0.9 删除了 0.3 起的内嵌页签工作区（私有 Sway + WayVNC 像素复制，1280×800、最高 30 fps）。

新安装的 Android 首次启动不显示开机向导（安装时写入 `ro.setupwizard.mode=DISABLED`），
直接使用桌面会话的语言（如 `zh-CN`，`persist.sys.locale`），之后在 Android 设置里改的语言会保留。
Android 的时区跟随宿主（`persist.waydroid.host_timezone`，配套镜像在一分钟内应用，
并纠正 Google 开机向导在首次启动几分钟后设置的 America/Los_Angeles）；
设置页的“跟随主机时区”关闭后，可在 Android 设置里自选时区。Google 账号在 Play 商店或 Android 的
“设置 → 密码和账号”中登录，备份和位置也在 Android 设置里。已有的安装保持原配置，
可在设置页打开“跟随主机时区”。
Helper 的按键映射和共享目录尚未迁移；按应用的窗口大小、GPU 标识和触屏兼容已在应用中心。初版没有多实例、CPU/内存配额或在线更新。
Debian VM 的软件渲染路径已验证真实 Canvas、RGB565
SurfaceView 画面及鼠标/键盘输入，需配套本轮 Android 修复；不是所有应用的兼容保证。
AOSC OS（loongarch64）安装适配见下文“AOSC OS”；Arch 尚未开放，不能据此宣称跨发行版验证完成。
应用中心的每个应用都有“应用设置”（翻译、窗口大小、GPU 标识、触屏兼容），全局的翻译设置和设备身份在“设置”页，见下文。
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

生成 `dist/waydroid-desktop_0.10.0_loong64.deb`，包含 Electron 运行库、前端资源和
固定提交的 Waydroid 宿主包。Electron 来自
[darkyzhou/electron-loong64](https://github.com/darkyzhou/electron-loong64/releases/tag/v43.7.7)
社区构建，非 Electron 官方 LoongArch 二进制；版本、URL 和 SHA-256 固定在
`data/electron.json`，打包前强制校验。该运行库要求 New-World LoongArch、
glibc >= 2.38 和 LSX；跨发行版还需要验证共享库与 Chromium 沙箱支持。
不添加 `--no-sandbox` 或安装 setuid Chromium 助手。

省略 `--electron-zip` 可构建 `waydroid-desktop_0.10.0_all.deb` 原生 GTK 版本。
`all` 仅表示 Python 前端不含本机二进制；Android 镜像仍严格限定 LoongArch64。
安装完整版本后可用 `waydroid-desktop --gtk` 打开原生前端；
`waydroid-desktop --software-ui` 仅关闭 Electron 的 GPU 加速，不改变 Android 渲染配置。
安装器在用户明确点击安装后，通过 polkit 授权安装容器、网络、Mesa/Weston、
音频依赖和适配版 Waydroid，下载配套镜像并初始化服务。

镜像约 1.2 GB，从 GitHub 下载可能很慢。安装页列出两个文件的下载地址和大小；
也可以先用浏览器或下载工具下载 `system.img.zst` 和 `vendor.img.zst`，放进同一个文件夹，
再点“使用已下载的镜像…”选择该文件夹。安装器以 root 身份把文件复制到下载缓存，
复制时计算 SHA-256，只有与随包清单的大小和哈希一致才使用，因此所选文件夹可以是
普通用户可写的目录；符号链接和非普通文件会被拒绝。下载没有总时长限制，
速度低于 1 KiB/s 持续两分钟才失败，已下载部分保留并可续传。

```sh
waydroid-desktop doctor  # JSON 环境检查，无需 GUI 或 root
waydroid-desktop plan    # 查看安装范围
waydroid-desktop status  # 查询用户会话、容器和 Android 启动状态
# 无图形环境的管理员也可安装；测试虚拟机选择软件渲染：
sudo /usr/libexec/waydroid-desktop-helper install --software
# 使用已下载的镜像（绝对路径，文件夹内有 system.img.zst 和 vendor.img.zst）：
sudo /usr/libexec/waydroid-desktop-helper install --images /home/user/Downloads/waydroid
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

Android 只在镜像能驱动的 GPU 上渲染。随包清单 `release.json` 的 `gpu_drivers` 列出这些 GPU
的内核驱动；v0.4.0 是 `amdgpu`、`radeon`、`virtio_gpu`、`vmwgfx`、`i915`、`xe`。v0.3.0 及更早的镜像
没有 Intel 的 iris 和 anv。Waydroid 自己取第一个不是 NVIDIA 的渲染节点，即使镜像没有它的驱动：
Android 的 composer 随后找不到驱动，Android 每隔几秒重启一次。安装器在可用的 GPU 中优先选
连接了显示器的那块，因为桌面合成器在它上面运行，跨 GPU 交画面可能被合成器拒绝，也可能让显示
GPU 的驱动卡死。Waydroid 自己会选另一块时，安装器在 `waydroid.cfg` 写入 `drm_device`。
镜像不能驱动任何 GPU 时（例如只有 NVIDIA）使用软件渲染。安装日志会写明选了哪块 GPU 及原因。
Binder 的静态设备节点和 binderfs 都允许，不限定内核版本和页表层数。
内核配置无法读取时不会猜测兼容，授权安装时重新检查。
两个前端都在 Wayland 上直接使用桌面的显示，应用窗口由桌面的合成器管理。
Waydroid 本身只支持 Wayland；X11 会话是兼容模式：Android 显示在一个用户权限的
嵌套 Weston 窗口（1280×800，软件合成）中，应用不能作为独立的桌面窗口打开，
诊断页会建议改用 Wayland 会话（AOSC 的桌面镜像默认是 Plasma X11，可安装
`plasma-workspace-wayland-session`）。嵌套 Weston 不进入空闲休眠（Weston 16
在休眠后的第一次点击时崩溃）；它意外退出后，再次启动 Android 或打开应用会
重建 Weston，并重启仍连在旧显示上的 Android 会话。
没有桌面的 SSH 环境只支持安装与诊断，不能直接启动图形会话。

### AOSC OS

AOSC 的 dpkg 架构名是 `loongarch64`，软件包名也与 Debian 不同，因此单独打包：

```sh
# 运行时用 ABBS 构建的同一固定提交的适配版 Waydroid（AOSC 依赖名、nftables）
python3 scripts/build-deb.py --distro aosc --waydroid-source ../waydroid \
    --runtime-deb ../release-waydroid-1.6.3-2/waydroid_1.6.3-2~pre20260811T115957Z_noarch.deb \
    --electron-zip build/electron/electron-v43.7.7-linux-loong64.zip
# 生成 dist/waydroid-desktop_0.10.0_aosc_loongarch64.deb；在 AOSC 上：
./install.sh
```

- 依赖用 `apt-get` 安装（AOSC 同时提供 oma）；仓库自带的 `waydroid` 没有 LoongArch 宿主补丁，
  安装器换成包内的适配版并执行 `apt-mark hold waydroid`，防止系统升级时被替换。
- 稳定源的 `lxc` 已带 seccomp，不再需要自建 LXC。
- 环境检查会识别仓库版 Waydroid 不支持 LoongArch64 的情况；16K 内核会提示改用 `-4k` 内核。
- 前端资源在 x86_64 上构建（vite 依赖的 rolldown/lightningcss 没有 loong64 预编译包）。

## 应用设置与翻译（Berberis）

应用中心里每个应用右上角的设置按钮打开它的“应用设置”，分四组：

- 翻译：预编译选择、浮点精度、AOT/JIT 缓存的大小与清理、重新编译。
- 窗口：打开时的窗口大小（`persist.waydroid.window_size.<包名>`）：默认由 Android 决定
  （上次的大小或应用声明的大小）；常见比例 16:9、16:10（电脑）、4:3、3:4（平板）、20:9、
  9:20、9:16（手机），按屏幕八成范围内能放下的最大尺寸计算；或自定义“宽x高”（逻辑像素）。
  只在独立窗口模式下、应用新打开时生效。需要镜像的 WayDroidService 设置
  `waydroid.window_size_per_app=1`（lineage-sdk 的启动边界支持）。
- 图形：GPU 标识（`persist.waydroid.gpu_identity.<包名>`）：跟随全局（“设置 → 设备身份”里的全局
  GPU 标识，没有全局值时是真实 GPU）、真实 GPU、Mali-G710、
  Mali-G77、Adreno 750 或自定义的厂商/渲染器名称。OpenGL ES 和 Vulkan 报告同一个身份：GL 的厂商和
  渲染器，Vulkan 的设备名（厂商是 ARM 或 Qualcomm 时连同厂商和驱动标识，由 v0.3.0 镜像的 RADV 读取）。
  需要镜像支持 `ro.waydroid.gpu_identity_per_app=1`。
- 输入：触屏兼容（`persist.waydroid.fake_touch.<包名>`）：默认跟随旧的 `persist.waydroid.fake_touch`
  列表，或单独开、关。只转换鼠标输入；需要镜像支持 `ro.waydroid.fake_touch_per_app=1`。

窗口大小、GPU 标识和触屏兼容以桌面用户的 `waydroid prop set` 保存并读回，不需要密码；所有设置在应用下次启动时生效。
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

## 应用预编译（ART）

“设置”页的“应用预编译（ART）”用 ART 把各应用的 Java/Kotlin 代码编译成本机代码，
与上面翻译 ARM 原生库的 Berberis 无关。Android 原本由每天一次的后台任务做这件事：按使用应用时
记录的配置文件，编译常用的方法。这个任务要等设备空闲，即 Android 的屏幕关闭半小时以上；
Waydroid 里 Android 的屏幕不会关闭（到时间时 Waydroid 冻结整个容器，或者屏幕一直亮着），
所以这个任务永远不会开始。安装或更新应用时的编译不受影响。

“开始编译”运行与后台任务相同的编译：`cmd package art dexopt-packages -r bg-dexopt`
（同样的应用范围和后台优先级），完成后 `cmd package art cleanup` 清理过期文件。
配置文件变化不大的应用会被跳过，所以随时可以点，不必每次用完应用都点：装了新应用、更新了应用，
或常用的应用用了一段时间后点一次即可。编译在后台进行，关闭窗口不会中断；
页面显示阶段和进度，完成后显示编译和跳过的应用数，可以中途停止（`pm art cancel`）。

实现：同一个固定助手的 `dexopt status|start|cancel`；`start` 启动一个脱离会话的 root 进程后立即返回，
该进程在编译期间持有 `/run/waydroid-desktop-dexopt.lock`，把进度和上次结果写入
`/var/lib/waydroid-desktop/dexopt.json`，翻译状态里带有这份结果。polkit 动作 `dexopt`
对当前活动的桌面用户免密码，因为它只做 Android 自己每天会做的编译。

```sh
waydroid-desktop dexopt start
waydroid-desktop dexopt status
waydroid-desktop dexopt cancel
```

## 设备身份

“设置”页的“设备身份”改写应用读到的品牌、厂商、型号、产品名、设备代号、主板、SoC，
以及 fingerprint、构建描述、版本号、构建风味、构建类型、构建标签、构建用户和主机，
还有没有单独设置的应用读到的 GPU。
留空的项使用镜像自带的值，“恢复镜像默认”清除全部覆盖和全局 GPU 标识。
Android 没有运行时也能设置身份（下次启动时生效，免得先启动再重启）；全局 GPU 标识是 Android 的
属性，要在 Android 运行时设置。Android 运行时保存身份后，页面顶部的提示和设备身份面板里有“重启 Android”；
工作台的快捷操作也有“重启 Android”：停止 Android，等容器停止、根文件系统卸载后再启动，
新的启动按已保存的身份和窗口设置生成 `waydroid.prop`。“从手机导入”读取一台真实手机的
`adb shell getprop` 输出，只取上面这些字段，不读取序列号、IMEI 等唯一标识。
输入框里的灰色文字是 Android 现在报告的值；字段之间互相矛盾时（例如 fingerprint 里的品牌、
类型、标签或 Android 版本和对应字段不同），页面列出矛盾之处，但不阻止保存。

一个字段同时写入应用可能对比的各分区副本，例如品牌写 `ro.product.brand` 和
`ro.product.{system,vendor,odm,product,...}.brand`，fingerprint 写 `ro.build.fingerprint` 和
`ro.{system,vendor,odm,product,bootimage,...}.build.fingerprint`。设置和翻译开关一样保存在
`waydroid.cfg` 的 `[properties]` 和 `waydroid_base.prop`；Waydroid 每次启动时由它们生成
`/vendor/waydroid.prop`，init 在所有 `build.prop` 之后加载它，所以覆盖镜像的值。
`ro.*` 属性每次启动只设一次，保存后重启 Android 生效。

不在这里改的：Android 版本、安全补丁、构建号和增量版本号（保持真实）；`ro.hardware` 和
`ro.board.platform`（`hw_get_module` 靠 `ro.board.platform=waydroid` 找到 Waydroid 的音频、
gatekeeper、hwcomposer、memtrack 模块）。主板在这个查找里排在 `ro.board.platform` 之前，
所以不能填镜像里硬件模块用的名字（`default`、`waydroid`、`radeon` 等）。系统签名证书仍是
AOSP 的 test key，只改标签不能改变它；硬件密钥证明（Play Integrity 的设备完整性）无法通过。

更换 fingerprint 会改变 PackageManagerService 开机时比较的分区 fingerprint，第一次启动按系统更新处理：
所有应用的代码缓存（包括 Berberis 的 JIT 缓存）清空重建，启动更慢。换了身份，应用账号可能要求
重新验证设备，选定后不宜频繁更换。

### 常见机型

“常见机型”是几款真实手机的 Android 16 正式版身份，取自公开的固件转储（`build.prop`），
连同与之相配的 GPU 名称：

| 机型 | 地区 | SoC | GPU 标识 |
| --- | --- | --- | --- |
| Xiaomi 17 Pro（25098PN5AC） | 国行 | 骁龙 8 至尊版 Gen 5 | Qualcomm / Adreno (TM) 840 |
| REDMI Turbo 4 Pro（25053RT47C） | 国行 | 骁龙 8s Gen 4 | Qualcomm / Adreno (TM) 825 |
| POCO F6（24069PC21G） | 国际版 | 骁龙 8s Gen 3 | Qualcomm / Adreno (TM) 735 |
| Pixel 9 Pro | Google | Tensor G4 | ARM / Mali-G715 |
| Pixel Tablet | Google | Tensor G2 | ARM / Mali-G710（同原神的设置） |

真机各分区的属性并不都一样：Pixel 的 system 分区是通用的（型号 `Generic System`），小米的
vendor、odm 分区停在更早的 Android 版本、用 `mivendor` 的名字。预设连这些分区值一起写入，
不把所有副本改成同一个值；改动某个字段后，它的分区副本改为跟随字段。

预设由 `scripts/identity-presets.py` 从转储生成 `ui/src/identity-presets.mjs`：按 init 的顺序读
各分区的 `build.prop`，按 `ro.product.property_source_order` 推出 `ro.product.*`，记下仓库和
分支。高通手机的 `ro.soc.model` 在开机时由芯片设置，不在转储里，预设填芯片型号（SM8850 等）。
不收录的：没有正式型号的转储（小米 15 等通用 `mivendor` 系统在开机时才设置型号）、Android 17
测试版，以及不知道 GPU 名称的机型（Pixel 10）。

### GPU

全局 GPU 标识（`persist.waydroid.gpu_identity`）用于没有单独设置 GPU 标识的应用：OpenGL ES 和
Vulkan 报告同一个身份，取值和按应用的设置相同。应用中心里单独设置过的应用（例如原神为修正贴图、
启用 Vulkan 设成的 Mali-G710）不受影响；`com.android.*`、`org.lineageos.*`（Android 自带的界面）
和没有包名的进程（SurfaceFlinger 等）始终是真实 GPU。它和按应用的设置一样由桌面用户以
`waydroid prop set` 保存并读回，应用下次启动时生效，需要 2026-12-12 及以后的 Mesa（GL 驱动和
RADV 在应用没有自己的值时读全局值）。

实现：同一个固定助手的 `identity set [FIELD VALUE]... [PROPERTY VALUE]...`：列出的字段被设置，
列出的分区属性替换该字段的对应副本，其他都恢复镜像的值；字段、分区属性、顺序和格式由
`identity.py` 校验。已保存的身份由桥接进程直接读取（`identity-status`，`waydroid.cfg` 和
`waydroid.prop` 对所有用户可读），不需要 Android 运行或授权。polkit 动作 `identity` 需要管理员授权。翻译状态里带有
已保存的覆盖、Android 当前报告的值，以及已保存的覆盖是否还没有生效（与本次启动加载的
`/var/lib/waydroid/waydroid.prop` 比较）。

## 组件与数据边界

- `doctor.py`：只读能力检测，将缺少运行依赖标为可自动处理。
- `distributions.py`：发行版依赖和包管理器策略；按明确的 ID 适配，不把 ID_LIKE 当作兼容保证。
- `installer.py`：固定的特权操作，系统包、镜像 SHA-256、初始化、安装日志与锁。
- `runtime.py`：普通用户会话（后台启动、完整桌面窗口、打开应用时按需启动）、Weston、应用和属性操作。
- `settings.py`：限定显示属性，校验数值，保存后读回，失败时尝试恢复并报告结果。
- `berberis.py`：翻译缓存请求的固定词表、特权助手入口与 JSON 结果校验；状态里附带各应用的 Waydroid 属性
  和应用预编译的结果。
- `dexopt.py`：应用预编译（ART）：后台运行编译、解析进度和结果、停止。
- `identity.py`：设备身份的字段、各字段写入的属性、格式校验和状态。
- `app_props.py`：按应用的窗口大小、GPU 标识和触屏兼容，以及全局 GPU 标识，校验后以 `waydroid prop set` 保存并读回。
- `bridge.py`：普通用户 JSON-lines 服务，通过父子进程管道通信，不监听 HTTP 端口。
- `electron/`：主进程、沙箱 preload 和固定操作 IPC；本机文件选择和卸载确认在主进程。
- `ui/`：React 工作台、应用中心、设置、安装与诊断页面，无远程页面、字体或 CDN。
- `app.py`：保留的 GTK 前端；耗时任务在工作线程执行，特权操作独立进程。
- `data/release.json`：随系统软件包安装的 root 所有清单；初版没有远程动态清单。

Electron 渲染进程开启 sandbox、contextIsolation，禁用 Node integration，
只加载限定的本地自定义协议资源，拒绝新窗口、外部导航、网页权限和下载。
前端不接受任意 shell 命令；系统安装仍由既有 polkit 固定助手执行。
Android 画面不经过本应用，也不开放任何端口。关闭主应用不停止 Android；
已在运行的会话（包括从桌面菜单启动的）直接复用。
设置读取失败不会伪装成默认值。APK 安装接口为异步提交，界面不会仅凭退出码 0
声称安装完成；卸载会复查应用列表，失败时保留错误信息。

两张镜像的压缩文件和原始内容都通过校验后，才以目录重命名发布。
失败不删除 Android 用户数据，不覆盖已有镜像；包管理器安装的依赖不自动回滚。
依赖只补装缺少的包（`apt-get install --no-upgrade`），已安装的系统包保持原版本；
新装的包需要更新的依赖时，仍由包管理器按依赖升级。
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

镜像固定为 [v0.4.0-lineage-23.2](https://github.com/factfinding/waydroid-loongarch64-builds/releases/tag/v0.4.0-lineage-23.2)，
Android 16 / LineageOS 23.2，2026-12-12 构建，包含 Google 服务。它已包含本软件依赖的 Android 组件：
独立应用窗口所需的 Seamless 修复（2026-10-10）、软件渲染所需的 SHM 像素格式、viewport 裁剪边界
与默认 gralloc 缓冲区元数据修复（2026-10-18）、按应用窗口大小所需的 lineage-sdk WayDroidService
（2026-12-01）、Berberis 翻译器的生产默认设置，以及安装测试中发现的七项修复：没有电池的宿主报告为
交流供电、满电；默认不用滑动锁屏（否则暂停后打开的应用没有窗口）；宿主恢复 Android 后重新开始
息屏计时；跳过 Google 开机向导后，LineageOS 开机向导不再接管桌面、不再禁用状态栏；Android
暂停（冻结）的时间不再计入 Watchdog 和应用无响应（ANR）超时，首次启动后暂停再恢复不会重启
系统服务或弹出无响应对话框；Android 时区跟随宿主（`persist.waydroid.host_timezone`）；应用中心可以卸载应用（此前
`waydroid app remove` 在 Android 16 上对所有应用失败），预装应用会立即报告不能卸载。另有真机测试后加入的四项：
按应用的 GPU 标识同时用于 OpenGL ES 和 Vulkan（RADV 报告同一个设备名，ARM、Qualcomm 连同厂商和驱动标识），
原神两个渠道在 Vulkan 下自带缓冲区拷贝屏障（此前需要手动启用的 Vulkan 层）；新数据默认不自动息屏（Android
息屏后 Waydroid 会冻结它，默认一分钟无操作就会冻结游戏和视频）；软件解码的 YUV 视频（YV12、NV12）由
Android 的 GPU 转成 RGBA 再交给宿主（此前播放这类视频会让 Android 重启，KWin 还会把三平面 YV12 画成红色）；
Chrome 可以打开网页（此前它的 app zygote 每次创建渲染进程都会因 Berberis 的后台线程和 AOT 文件描述符中止）。
v0.4.0 新增 ART 的
LoongArch64 支持（解释器 nterp、JNI 桩、JIT 和 AOT，设置页的“应用预编译（ART）”需要它），以及 Intel GPU 的
OpenGL ES 和 Vulkan 驱动（iris、anv）。更早的镜像不再作为配套镜像。
清单固定压缩/原始镜像哈希；信任来源是管理员安装的本软件包，SHA-256 本身不是发布者签名。
镜像原先验证环境为 AOSC；本项目的 Debian 测试记录另行记录，不扩大解释为所有环境兼容。

Waydroid 宿主源码来自 [factfinding/waydroid](https://github.com/factfinding/waydroid)，
固定提交 `1dd74506aa85ac0a8dab72c985b3e35b83b5efb5`。
构建使用 git archive，忽略工作区未提交修改；对应源码归档随包生成在 dist，发布时必须一起提供。
宿主代码遵循 GPL-3.0-or-later。本项目新代码使用 GPL-3.0-or-later；镜像各组件沿用自身许可证，
Google 应用适用其各自条款。该应用不是 Waydroid 官方发行版。

后续适配应按发行版新增依赖/包管理器策略，复用能力检测和界面；
尚需完成 Arch 包、签名更新渠道、镜像升级回滚及更多 GPU 测试。
