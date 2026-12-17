# Al_16606 新界面版（固定 90FPS · H.264/AAC · 实时音画同轨 · 崩溃恢复）

## 这一版是什么

- **界面**：Al_16606 的无边框界面 / 配色 / 交互样式
- **录制逻辑**：采集方式支持 **DDA（ddagrab 桌面复制）** 与 **WGC（Windows Graphics Capture）** 两条主路径，可在设置中选「自动 / DDA / WGC」；只有检测不到硬件 GPU 时才自动使用 **gdigrab 兜底**。视频编码固定为 **H.264**（优先 NVIDIA NVENC，无 NVENC 时 libx264 软编），其它视频编码已全部移除；输出帧率固定 **90 FPS**、目标码率固定 **60 Mbps**，不再提供帧率选项。
  - 两个互补模式自动配对，均固定 **90 FPS**：
    - **4K + yuv420p**：兼容优先，4K 为桌面放大（当前 2K 屏 → 4K），可播放性好。
    - **原始分辨率 + yuv444p**：色彩优先，原生分辨率 4:4:4（当前 2K 屏为 2560×1440）。
  - 选分辨率会自动配色彩，选色彩会自动配分辨率；不再提供 4K+444p / 原始+420p。
  - 说明：4K 固定配 yuv420p，原始分辨率配 yuv444p；建议用 VLC 播放高码率/4:4:4 文件。
  - 采集细节：DDA 采集为 90FPS；WGC 内部按 60Hz 采样、经 FFmpeg 以 90FPS 时间轴输出（不足帧复制补齐），因此 WGC 更适合作为兼容/备用采集路径；无 GPU 时自动切换到 gdigrab 兜底。
  - 视频码率以 **60 Mbps** 为目标（H.264，实际码率随画面变化）；界面状态显示「固定 90FPS · 60Mbps」。
  - 视频编码固定为 **H.264**：界面「视频编码」只读显示 H.264，不能切换；容器固定 MP4；其它视频编码已全部删除，旧设置中的其它编码会自动归一到 H.264。
    - NVIDIA NVENC 可用时使用 H.264 硬编；无 NVENC 时回退 libx264 软编。无 NVENC 的 4K 90fps 软编会吃 CPU，可能无法实时满帧。
  - 音频：`soundcard` 抓 **WASAPI loopback 系统内录**（48kHz 立体声，直接数字信号）→ DSP（BBE 三段 + 音量 + 限幅）→ **实时 TCP PCM 灌进同一个 FFmpeg**，与视频边录边封装成 MP4；MP4 音频固定 **AAC 192k**，不再依赖停止后的 WAV 合并。同时仍写 WAV 作为强杀兜底。
  - 音画同步：按 V01/光速的时间轴逻辑，视频输入带 wallclock 首帧时间，从 FFmpeg 日志解析真实视频 0 点；音频以该 0 点补前置静音、按经过时间补设备断流静音，视频停止与音频停止同时触发；成片尾部差异超过 30ms 时再以视频真实时长补/裁音频（画面不重编码）。主片、强杀恢复片与光标版都走同一套 0 点/收尾校验。
  - 录制计时从视频真实 0 点开始；停止、强杀恢复、音画时长校验在后台进行。
  - 光标版运镜：**只在按下 `~` 热键（Esc 下方，且开启「~ 键放大」）时触发**；按原版 focus-rig Mark 镜头计划渲染（移植自桌面「运镜」源码 `render.rs`）——推入 650ms、拉出 750ms、smoothstep 曲线、最大 2.2 倍；取景中心与缩放联动（`ratio=(zoom-1)/(depth-1)`，缩放为 1 时回到屏幕中心）；镜头按 score 裁剪冲突（最多 64 个），并与视频首帧时间轴自动对齐。
  - 其它自动运镜已停用：鼠标单击/双击/长按、右键、中键、拖动、静止画面自动取景（quiet）都不再产生镜头；不按 `~` 就不会触发放大/缩小。
  - 光标版始终封装：开启「光标追踪」后，即使整段没有按 `~` 也会在后台生成一份无放大的光标版；按 `~` 的镜头才应用放大/缩小。停止录制后提示「已保存原片；光标版后台渲染中」，并常驻显示「光标版渲染中」进度条（百分比按 码率×时长/8 估算预计大小，结合实际 `.building` 文件大小显示已写 MB、用时，300ms 刷新）；出片后提示完成，失败或 60 秒无文件时提示失败并收起进度条。关闭主程序不会中断后台渲染。
  - 光标版编码速度：不再固定软件 x264，优先使用同一块 NVIDIA NVENC（4K/90 帧下实测约 1.3 倍实时；无 NVENC 或 NVENC 失败时自动回退软件 x264）。编码线程不设上限，软件回退使用 `-threads 0` 自动全核，滤镜使用全部逻辑核心；原先人为设置的低优先级也已取消。
  - 崩溃恢复（对应光速 9 套防数据损坏机制）：fsync 看护、停止/抢修重封、成品校验、`.building` 原子落盘、原片/旧成品备份、pending 状态、残留抢救 `_中断可播_`、恢复重试（最多 5 次）、单实例/输出申领/渲染互斥锁全部启用；录制开始就持久化光标任务（含每秒镜头计划），进程全被杀后再次启动会先提示异常、恢复原片，再扫描 `.camtrace.jsonl`/任务并继续后台渲染光标版。强杀时优先用 WAV 按真实视频 0 点与时长重建音轨，避免恢复后音轨短一截。
  - 临时文件夹：录制开始就在保存目录创建 `<原片名>_tmp` 文件夹，把 `.building`、`.wav`、`.cursorjob.json`、`.camtrace.jsonl` 和光标版 staging 全部放进去；主片成功后若开启光标版则等光标版完成，随后整个文件夹自动删除，目录最终只保留原片和 `_光标版` 两个成品。强杀时文件夹保留用于恢复，重启续跑完成后同样自动删除。
  - 录制界面：点击「启动录制」后控制条保持显示，不再自动收起/最小化。只有用户主动点最小化按钮时才收起成小条（`● mm:ss` + `^`），并安装全局低级键鼠钩子——拦截 Win、Alt+Tab、Alt+Esc、Ctrl+Esc、Ctrl+Shift+Esc、Alt+F4、Alt+Space 等组合键，以及本程序窗口以外的鼠标按下/滚轮；点 `^` 直接展开控制条并解除键鼠锁定，可继续操作或停止录制（不再有解锁密码）。停止录制或程序退出会自动解除锁定。
  - `Ctrl+Alt+Del` 是 Windows 安全注意序列，普通程序无法拦截；它切到安全桌面时 Windows 也禁止 ddagrab 采集，ffmpeg 会退出。若此时处于锁定录制状态，程序不会解除键鼠锁定：先收尾并保存当前片段，等回到默认桌面后自动续录新片段（每个片段单独一个文件，光标版也各自生成）；自动续录期间会继续禁止打开其它程序，点 `^` 可直接展开/停止。安全桌面本身无法采集，所以中断期间有缺口；多次快速连续失败会停止自动续录并保持锁定。安全桌面里用任务管理器结束主程序、锁定、注销、重启或关机，普通程序无法阻止。
  - **设置项**：分辨率 `原始/4K`、采集方式 `自动/DDA/WGC`、视频编码固定 `H.264`、色彩 `yuv420p/yuv444p`、音频编码固定 `AAC`、输入 `外置麦/内置麦/立体声`（界面选项保留）、音量 50~300%、降噪/高通/动态压缩
  - 说明：音频实际统一为 **WASAPI loopback 系统内录**（不打开麦克风，无底噪）；输入下拉与降噪/高通/动态压缩选项保留，但不改变系统内录数字信号链路。

## 文件

| 文件 | 说明 |
|---|---|
| `main.py` | 入口（支持 `AL_16606_AUTORECORD=<秒>` 自动录制、`AL_16606_QUIT_DELAY=<毫秒>` 延迟退出、`AL_16606_DEBUG=1` 写 `%TEMP%\al16606_ui.log`） |
| `ui.py` | 界面 + 录制流程（start_recording / stop_recording / _mux_audio） |
| `recorder.py` | 视频命令构造（断电版参数）、ffmpeg 查找、硬件探测 |
| `duandian_audio.py` | WASAPI loopback → WAV 采集器（实时音频兜底） |
| `audio_engine.py` | Al_16606 音频引擎（DSP / AudioFeeder 实时 TCP / probe_loopback） |
| `guard.py` | 9 套防数据损坏机制、音画时长修整、强杀 WAV 重对齐 |
| `cursor_recovery.py` | 光标任务持久化、轨迹 sidecar 扫描、重试与崩溃续跑 |
| `cursor_render.py` / `cursor_tracker.py` | 光标追踪与光标版渲染（运镜逻辑移植自「运镜」源码 `render.rs`） |
| `build_exe.py` | PyInstaller onefile 打包脚本（写版本信息、内置 ffmpeg） |
| `ffmpeg/` | ffmpeg 9.1（断电版包内原样）、版本/校验信息 |
| `requirements.txt` | 全部运行时/打包依赖的固定版本（从现成 exe 反查并验证） |
| `verify_env.py` | 校验 Python、pip 包、FFmpeg 是否与固定版本一致 |
| `install_deps.ps1` / `install_deps.bat` | 一键下载并安装固定版本环境（默认行为） |
| `build.bat` | 一键准备环境并打包到 `out\Al_16606.exe` |

## 依赖版本（与现成 `Al_16606_新界面.exe` 对齐）

现成 exe 内置文件的版本已核对，全部固定到 `requirements.txt`：

| 组件 | 固定版本 | 核对依据 |
|---|---|---|
| Python | 3.13.17 (64-bit) | 内置 `python313.dll` 文件版本 3.13.17 |
| PyQt5 | 5.15.11 | `QtCore.pyd` 内的 PyQt 版本字符串 |
| PyQt5-Qt5 | 5.15.2 | 内置 `Qt5Core.dll` 文件版本 |
| PyQt5-sip | 12.20.1 | 内置 `sip.cp313-win_amd64.pyd` 与 PyPI wheel 逐字节一致 |
| numpy | 2.5.5 | 内置 `numpy-2.5.5.dist-info` |
| soundcard | 0.4.6 | 内置 `.py.h` 文件与 0.4.6 wheel 一致 |
| cffi | 2.1.1 | 内置 `_cffi_backend` 与 PyPI wheel 逐字节一致 |
| pycparser | 3.12 | cffi 运行依赖 |
| windows-capture | 2.0.1 | WGC 屏幕采集（Python 3.13 abi3 wheel） |
| opencv-python | 5.1.0.95 | windows-capture 运行时依赖 |
| PyInstaller | 6.22.3 | 打包工具 |
| pefile | 2024.8.26 | 构建时写 exe 版本信息 |
| FFmpeg | 9.1-full_build (gyan.dev) | `ffmpeg -version`；本程序使用 `-fps_mode cfr`，不依赖 9.1 已删除的 `-vsync` |

其余打包传递依赖（`pyinstaller-hooks-contrib` / `altgraph` / `pywin32-ctypes` / `packaging` / `setuptools`）也一并锁定在 `requirements.txt`。

## 一键安装依赖（默认下载并安装）

双击 `install_deps.bat`，或在 PowerShell 中执行：

```
powershell -NoProfile -ExecutionPolicy Bypass -File .\install_deps.ps1
```

默认会：

1. 检查约定的 `%LOCALAPPDATA%\Programs\Python\Python313\python.exe`；缺失或不是 3.13.17 时，从 python.org 下载安装包（华为云镜像兜底，SHA256 校验）并静默安装；
2. 执行 `pip install --only-binary=:all: -r requirements.txt` 安装固定版本依赖（缺失自动下载）；
3. 检查 `ffmpeg\ffmpeg.exe`；缺失或不是 9.1 full build 时，从 GyanD/codexffmpeg 的 9.1 发布资产下载并解压到 `ffmpeg\`；
4. 运行 `verify_env.py` 做最终校验。

查看帮助/只检查：`install_deps.ps1 -CheckOnly`；跳过 FFmpeg：`-SkipFfmpeg`；安装后直接打包：`-Build`（或双击 `build.bat`）。

## 构建

需要：见上面「依赖版本」，`install_deps.bat` 会全部装好。

```
python build_exe.py --ffmpeg ffmpeg\ffmpeg.exe --out out --work build
```

`build_exe.py` 缺省会：

- 检查 Python 必须是 3.13（建议 3.13.17）；
- 按 `requirements.txt` 检查依赖，缺失/版本不符时自动 `pip install`（`--no-install-deps` 可关闭）；
- 校验 ffmpeg 必须是 gyan.dev 9.1 full build，并把实际版本写入 ffmpeg 副本的版本信息资源；
- 产出 `out\Al_16606.exe`（FileDescription / ProductName = `Flawless Screen Capture-Al_16606`）。

生成后放到桌面（本版测试程序：`Al_16606_新界面_互补版.exe`）。
