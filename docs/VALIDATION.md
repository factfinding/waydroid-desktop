# 开发预览验证记录 · 2026-10-18

测试环境为 `/data` 上的 `debian-loong64-test`：Debian forky/loong64、
KVM、4 vCPU、6 GiB 内存、KDE Plasma Wayland、未启用 Virtio GPU 3D。
这不是面向所有发行版的兼容性声明。

## 0.10.0 与 v0.4.0 镜像（2026-12-12，实机 AOSC，AMD Polaris 10）

- v0.4.0 镜像对（system `9a9318aa`、vendor `7348576d`）在实机上替换旧镜像，覆盖层为空，
  保留原有数据，启动正常；哔哩哔哩、抖音、微博和百度地图在上面运行过。
- 用本版本软件包里的安装器代码检查：清单有效，选中 `/dev/dri/renderD128`（amdgpu），
  清单记录的两个镜像哈希与实机上安装的镜像一致。AOSC 软件包的 `apt-get install -s` 能解决依赖。
- 应用预编译：实机上 144 个包，用时 4 分 28 秒，编译 22 个，其余没有变化。实机运行的控制中心
  是 0.9.2 的开发构建 `6f99508`，已包含预编译、设备身份和重启按钮。
- 没有做：安装 0.10.0 软件包，用它全新安装 v0.4.0 镜像，以及 Intel 显卡上的任何测试。

## 应用预编译（ART）（2026-12-11，实机 AOSC，`5f129d5`、`894b380`）

ART 每天一次的后台 dexopt 任务在 Waydroid 上不会运行：JobScheduler 要 Android 屏幕关闭
31 分钟才算空闲，而 Waydroid 的 `PowerManagerService` 在息屏超时后冻结容器或保持亮屏。
设置页的“应用预编译（ART）”按需运行同样的编译。实机（137 个包，两小时前全部编译过）：

- 后端（安装前以 root 直接运行）：第一次 45 秒，重新编译 4 个应用、跳过 133 个；之后每次全部跳过，
  2–6 秒；补充编译阶段停止，记录为“已停止”；未知参数被拒绝。
- 安装后：桌面用户经 `systemd-run --user` 调用时 pkexec 免密码通过，从 SSH 会话调用被拒绝。
- 界面（CDP 驱动已安装的 Electron）：点击后 1.5 秒显示“正在准备”并提示在后台编译，
  7.4 秒后显示“137 个应用都没有变化，不需要重新编译”。

## 0.9.2 X11 兼容窗口、暂停、开机向导、时区与实机安装（2026-12-04—06）

在干净的 `aosc-desktop-test`（AOSC OS、KVM、Plasma X11 会话、软件渲染）里安装
v0.3.0 镜像和本版本：

- Waydroid 只支持 Wayland。X11 下本应用启动一个嵌套 Weston（`--backend=x11
  --renderer=pixman`，1280×800），Android 显示在这个兼容窗口里，应用不能作为独立
  桌面窗口打开；诊断页说明这一点，并建议改用 Wayland 会话。
- Weston 16 的桌面外壳在自身空闲休眠（默认 300 秒）后，第一次点击会崩溃
  （`weston_surface_is_desktop_surface`），Android 会话随之失去显示。现在以
  `--idle-time=0` 启动：空闲 408 秒后点击，Weston 仍在运行。
- Weston 退出后，旧会话仍绑定在已失效的 socket 上（Waydroid 在会话启动时把 socket
  文件绑定挂载进容器）。现在“打开 Android 桌面”或打开应用时会启动新的 Weston，并先
  停止旧会话：模拟 SIGSEGV 后，从新会话启动到显示开机向导用时 159 秒，输入正常。
- 冻结只发生在 Android 窗口全部关闭、并且无操作超过 Android 息屏时间（新安装为 60
  秒）之后（`PowerManagerService` 中的 `persist.waydroid.suspend` 与
  `waydroid.open_windows == 0`）；全屏窗口打开时空闲 100 秒仍在运行。暂停期间，应用
  中心保留暂停前的应用列表，点击应用即可恢复（`waydroid app launch` 会先解冻）。之前
  应用中心的“打开 Android 桌面”调用的是后台启动，对已暂停的会话没有效果。
- 暂停后打开的应用一直没有窗口，原因在镜像：开机向导完成后再次开机，Android 显示滑动
  锁屏。锁屏显示期间所有 activity 都处于休眠，宿主打开的应用刚启动就被暂停（原因
  `sleep`），没有窗口，Android 随即再次暂停。v0.3.0 镜像改为默认关闭滑动锁屏
  （device/waydroid 的 `config_disableLockscreenByDefault`，已有数据同样生效；PIN、
  图案和密码照常锁屏）。换上新镜像（system `6b36aed4`）后，锁屏设置保持默认，开机
  218 秒后没有锁屏；没有窗口的 Android 在开机后两分钟内暂停，此时在应用中心点“文件”，
  10 秒内出现窗口，之后 90 秒一直运行。镜像同时把没有电池的宿主报告为交流供电、满电（AC powered、
  level 100），开机向导不再提示电量低。
- 开机向导完成前，Android 不打开任何应用（“Device is not provisioned”）。现在读取
  `persist.sys.device_provisioned`：未完成时，工作台和应用中心提示先在 Android 桌面
  中完成向导，打开应用会直接给出这个原因。
- 主按钮悬停时文字是白色、背景是浅色，看起来像空白按钮。
- 测试边界：控制中心若作为 systemd 用户服务运行，退出时 systemd 会结束整个服务
  cgroup，其中的 Weston 和 Android 会话一起停止；从菜单启动（用户 scope）不受影响。
  测试中从 root 的 SSH 会话用 `su -` 启动控制中心时，polkit 不把它算作活动会话，
  读取翻译状态被拒（“授权已取消或被拒绝”）；用 `systemd-run --user --scope` 启动
  则正常，应用卡片显示 AOT 状态。

12 月 5 日在 `debian-loong64-test`（Debian forky/loong64、KVM、Plasma Wayland 会话、软件渲染）里
全新安装 v0.3.0 最终镜像（system `80406dd6`、vendor `5ba291c7`）和本版本：

- 新安装默认跳过开机向导：安装程序写入 `ro.setupwizard.mode=DISABLED`，按会话语言写入
  `persist.sys.locale`（`--locale`），按 `/etc/localtime` 写入时区；已有安装不变。开机后
  直接显示启动器，界面为中文。首次开机后 `persist.sys.device_provisioned` 可能几分钟仍为空
  （AMS 主线程忙），所以 `ro.setupwizard.mode=DISABLED` 也算作已完成向导。跳过 Google 向导
  后，LineageOS 向导曾作为主屏启动并禁用状态栏，镜像已修正（packages/apps/SetupWizard）。
- 暂停时间不再计入超时。容器冻结期间 uptime 照常增长：此前首次暂停后恢复时，Watchdog 把
  冻结时间算作阻塞，重启了 system_server（刚打开的应用窗口随即消失，应用列表只剩“设置”）；
  服务和广播超时也把冻结时间算进去，弹出“设置向导没有响应”。镜像修正后，开机、暂停 300 秒
  再打开应用，system_server 不变，没有 ANR；手动冻结 92 秒后 Watchdog 记录
  `Not running for 77487 ms, not counted`。
- Google 开机向导在首次开机几分钟后会把时区改成 America/Los_Angeles（走完或跳过都会）。
  安装程序现在同时写入 `persist.waydroid.host_timezone`，镜像在开机时、每分钟和时区变化时
  让 Android 跟随它：向导改成洛杉矶后不到一分钟改回 Asia/Shanghai；把属性改为
  Europe/Berlin，43 秒后跟随。设置页新增“跟随主机时区”，保存后一分钟内生效，无需重启；
  控制中心每次开机检查一次主机时区，主机时区变了就更新属性。
- 新安装没有设置窗口和光标两个属性，首次保存任何设置都会把它们写成 `false` 并提示重启
  Android。现在按含义比较：未设置的开关就是关闭，不再改写；只改时区时不提示重启。
- 测试边界：暂停时应用中心多一行暂停说明，卡片随之下移；暂停时设置页不能修改（冻结的
  容器无法读写属性），提示文字仍是“启动 Android 后可以读取和修改这些设置”。设置保存失败
  的提示显示在页面顶部，页面滚到底部时看不到。

同日在 `aosc-desktop-test`（X11）里保留已有数据换上同一对镜像，并升级本版本：开机 255 秒，
没有锁屏；开机 88 秒后暂停，保持 300 秒后在应用中心点“文件”，文件显示在 Weston 窗口中，
system_server 不变，Watchdog 记录 `Not running for 371555 ms, not counted`，没有新的 ANR。
已有安装不写 `persist.waydroid.host_timezone`，“跟随主机时区”保持关闭；这台虚拟机没有
`/etc/localtime`，打开开关保存时提示“无法确定主机时区”，属性不变。

12 月 5 日至 6 日在测试主机上（AOSC OS、Plasma Wayland、AMD Polaris 10 GPU、4 KiB 页面
内核）先把原有安装移到一旁（不删除），再从安装软件包开始全新安装，共三次：

- 第一次：宿主有渲染节点时，Waydroid 把 `ro.hardware.gralloc` 设为 `gbm`，镜像里没有这个
  gralloc，surfaceflinger 每次开机都中止。虚拟机用软件渲染，没有走到这条路径。安装程序
  现在在存在 Waydroid 会使用的渲染节点时（NVIDIA 除外）写入 `minigbm_gbm_mesa`：开机 80
  秒，radeonsi 渲染。
- 第二次：打开“独立窗口”后没有重启 Android，从应用中心打开的应用已在 Android 里启动，
  宿主却没有窗口，随后 Android 自行暂停（hwcomposer 只在启动时读取这个设置）。现在待
  重启的状态一直显示，打开应用时询问“取消 / 直接打开 / 重启并打开”。同一次测试里应用
  中心卸载任何应用都失败（`Failed with code: -3`），原因在镜像（lineage-sdk）；修正后
  卸载测试应用 1 秒完成，没有更新过的预装应用立即提示不能卸载，较大的应用最多等待 60 秒。
- 第三次：从文件管理器双击安装软件包，导入已下载的镜像，在 Android 里用浏览器和应用商店
  安装应用。新数据的媒体音量是 5/15，听不到声音；新安装现在把默认媒体音量设为 15。原神
  加载时 Android 因一分钟无操作息屏而被冻结；镜像改为默认不息屏，原神的 GPU 身份和复制
  屏障也进了镜像（设置页的 GPU 身份同时用于 OpenGL ES 和 Vulkan，新增 Mali-G710 预设）。
  短视频应用播放软件解码的视频时 Android 重启（YUV 缓冲区），Chrome 打不开网页
  （app zygote），两处都在镜像里修正。

每次重建的镜像都保留第三次安装的数据直接替换，最终为 system `e96dfa65`、vendor
`73f95b6e`，配合 `161ed99`：开机 92 秒，崩溃缓冲区为空，Chrome 能打开网页。当晚先玩了原神
秘境，然后播放短视频应用，同时运行金铲铲之战。测试边界：12 月 6 日 10:46 Android 重启过一次，
当时 system_server 正因短视频应用的 ANR 转储停顿，hwcomposer 的 Wayland 线程中止，两者的
关系没有证实，未继续追查。

## 0.9 删除内嵌页签，按应用的窗口大小（2026-12-01）

- 删除 0.3 起的内嵌 Android 页签工作区：私有 Sway、WayVNC 采集、Electron 视频
  传输与输入注入（`display.py`、`AndroidView.jsx`、`electron/video.cjs`、两个页签冒烟
  脚本），以及对 `sway`、`wayvnc` 和 noVNC 的依赖。应用以独立窗口打开（Waydroid
  多窗口模式），画面走 hwcomposer 的 DMA-BUF，不经过本应用；关闭本应用不停止 Android。
- 工作台的“启动 Android”在后台启动会话（`waydroid session start`），“打开 Android
  桌面”在一个窗口里显示完整界面（`waydroid show-full-ui`）。打开应用时 Android 如未
  运行，由 `waydroid app launch` 启动会话并打开应用。GTK 前端的“启动 Android”保留
  原行为（同时显示完整桌面）。
- 应用设置新增“窗口”：`persist.waydroid.window_size.<包名>`，取值为空、比例 `W:H`
  或 `宽x高`（逻辑像素）。Android 侧由 lineage-sdk 的 `WayDroidService` 在宿主启动
  应用时设置启动边界：比例取屏幕八成范围内能放下的最大窗口，宽x高乘以
  `waydroid.display_scale`，居中；它在启动时设置 `waydroid.window_size_per_app=1`。
- 下文 0.3 的页签记录是历史结果。

## 0.3 内嵌 Android 页签

显示链路为 Android → 私有 headless Sway → WayVNC Unix socket → Electron IPC
→ noVNC canvas。它传送真实画面和输入，固定 1280×800、最高 30 fps，当前有像素
复制成本；尚未验证 DMA-BUF 零拷贝、高帧率游戏或真实 GPU 宿主。
每个应用一个页签，同一应用多任务用“应用窗口”选择；软键盘作为当前应用的辅助
窗口处理。切到完整 Android 桌面会重建原生窗口，应用页签在本次会话内保留，
再次选择时聚焦现有窗口或重新调用包的启动入口。不是多个独立 Android 实例。

- Python **63 项**在开发机与 Debian loong64 均通过，覆盖私有会话归属、窗口参数、
  辅助窗口归属、桌面切换后等待/重试/聚焦应用和停止失败后的重试；管道断开也执行会话回收。
- Node **4 项**通过，包含真实 Unix socket 的画面背压、输入往返、超长输入拒绝，
  以及不可信 frame 不能连接和不能指定任意 socket/命令的边界。
- 本机与 Debian loong64 实际 Electron/Python bridge 界面冒烟测试通过，包括
  导航、搜索、主题持久化和诊断；测试 APK 清理后刷新确认原有 14 个应用。
- 原生 VM 的 `tabs-smoke.cjs` 连续通过：Canvas 与 RGB565 SurfaceView 的实际
  像素、鼠标定位、键盘文本、两个任务的画面/输入状态切换、完整 Android 画面与
  应用页签恢复、关闭页签且保留 APK。首次配置未完成，启动器 HOME 断言明确跳过。
  “返回”键能收起已展开的软键盘；关闭时重新查询窗口，并丢弃旧轮询结果，避免
  Android 重建窗口后留下过期页签。最终 framework PID `255/455` 不变，crash
  buffer 为空。测试结束已卸载私有 probe，原有应用与用户数据保留。
- `tabs-workflow-smoke.cjs` 在最终 HWC 上连续通过：计算器/文件启动、切换、
  完整 Android 画面、应用恢复、关闭文件页签且 APK 保留；framework PID
  `255/455` 全程不变、renderer 无异常，页面导航始终只有一个视频/输入连接。
  测试机 `device_provisioned=0`、`user_setup_complete=0`，因此启动器 HOME 和
  设置首页验收明确跳过：`SettingsHomepageActivity` 日志确认未配置时主动退出。
  未完成向导或修改配置标记。选中页签请求内部全屏，避免其他应用窗口露在后面；
  弹窗/输入法出现时允许退出内部全屏。Android 尺寸更新有过渡延迟，部分应用仍
  保留自身标题栏，尚未达到所有场景尺寸无缝切换的产品效果。
- 关闭主窗口后验证 Android LXC 为 STOPPED，私有 Sway/WayVNC 与运行目录均回收。
  不清空 Android 数据；不接管外部已在运行的 Waydroid 会话。

**本次 VM 不再是只含公开 v0.2.3 镜像的环境。** 先备份后部署了 2026-10-10
Seamless 的十个配套组件（framework/SystemUI/task service/HWC/接口库/VINTF），
随后修复软件渲染下 RGB565 的 SHM 格式问题。旧实现会发送无效 Wayland 格式，
导致 HWC SIGABRT 和 framework 重启；四项像素转换测试覆盖所有 65,536 种 RGB565
值、行填充、色彩通道与非法尺寸。`hwcomposer.waydroid` 模块构建通过。
任务恢复又暴露 viewport 裁剪超出缓冲区的独立协议错误，新增修复按实际缓冲区
范围量化裁剪边缘，避免小数区域被强行扩大到一像素；空/非法区域暂时隐藏。
三项边界测试与模块构建通过。
随后原生 GDB 抓到计算器启动时的另一处越界：实际 921×54、200,704 字节的
标题栏缓冲区，被图层序号关联的旁路元数据描述为 921×576。默认 gralloc 现从
实际缓冲区句柄读取尺寸/格式/步幅，并在复制前检查分配范围；其他 gralloc 路径
保持原有处理。新增回归覆盖此尺寸错配和拒绝复制时不改写目标内存。
最终五项像素测试、三项裁剪测试与 HWC 模块构建通过；候选 SHA-256 为
`e419d1f2e0fac39aebf20c5a11fad1652b7a6fec42795adc3dd6137cf3777eb6`。
`hwc-gdb.txt`、`hwc-gdb-handle.txt` 保留了实际 SIGSEGV 与缓冲区证据。

**仍需跟踪的稳定性问题：** 12:37 的连续重跑中，Android `system_server` 先出现
pre-watchdog，随后在信号 3 的栈转储期间报告 `recursed signal handler call` 并
SIGABRT。该问题尚未证明修复；保留 `server-restart-all.txt` 等日志。
前端导航现保持同一个视频连接，避免反复热插拔虚拟输入设备；这不是消除
system_server 故障的证明。因此本版本仍为实验原型，不能按稳定产品发布。

配套 Android 源码补丁保存在集成仓库 `features/seamless-a16/follow-ups/`；
VM 原组件与覆盖状态保存在 `/var/lib/waydroid/deploy-backups/20261018-tabs-seamless`，
HWC 三次更新另有 `20261018-tabs-shm`、`20261018-tabs-viewport` 与
`20261018-tabs-metadata` 备份。
停止 Android/LXC 后才能回滚。
未修改物理 AOSC 宿主的 Android、数据或运行配置。
独立应用页签开启 `persist.waydroid.multi_windows=true`，其余显示属性保留。
未替用户完成首次向导、登录或接受 Google 条款。

桌面包版本为 `0.3.0`，增加 Sway/WayVNC 依赖和随包 noVNC MPL 源码/许可证。
它尚未捆绑这些新的 Android 组件，安装器仍固定旧公开镜像，因此属于开发预览，
发布完整一键安装还需要先生成和验证新的配套镜像。
原生交互测试脚本为 `scripts/tabs-smoke.cjs`（私有 Seamless probe APK）和
`scripts/tabs-workflow-smoke.cjs`（普通应用）；需要测试 VM 和临时 loopback CDP 转发；证据在 `logs/waydroid-desktop-tabs-20261018/`，截图在
`build/screenshots/tabs/`。下文 0.1/0.2 的图形限制属于当时使用旧镜像的历史结果。
本轮输入验证为鼠标和英文键盘文本；中文输入法、宿主剪贴板、触控、复杂弹窗、
旋转与高帧率游戏尚未验收，部分应用仍会显示 Android 自身的标题栏。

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
