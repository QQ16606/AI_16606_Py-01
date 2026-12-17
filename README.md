# Al_16606

> 固定 90FPS · H.264/AAC · 实时音画同轨 · 崩溃恢复的 Windows 屏幕录制程序。

基于 Python 3.13 + PyQt5，使用 FFmpeg（gyan.dev full build）做采集与编码，支持
DDA（ddagrab）/ WGC（Windows Graphics Capture）两条采集路径、WASAPI 系统内录、
实时音画同步、光标追踪运镜与崩溃恢复。

## 目录结构

```
.
├── src/                     程序源码（Python / 构建脚本 / 资源）
├── ffmpeg/                  内置 FFmpeg 的对应源码与许可（GPLv3 合规包）
│   ├── FFMPEG-SOURCE.md     ★ FFmpeg 对应源码与许可声明
│   ├── source/              FFmpeg 9.1 源码归档（commit 74e4393595）
│   ├── licenses/            GPLv3 / LGPL 全文与署名文件
│   ├── buildconf.txt        构建配置
│   ├── checksum.txt         二进制 SHA-256 校验
│   └── README.txt           gyan.dev 原始构建说明（外部库清单）
├── releases/                发布二进制（走 GitHub Releases 附件，不进 Git）
│   ├── Al_16606.exe
│   ├── ffmpeg.exe / ffprobe.exe / ffplay.exe
│   ├── SHA256SUMS.txt
│   └── RELEASE_NOTES.md
├── LICENSE                  本项目代码许可证
└── NOTICE.md                第三方组件与许可总览
```

## 构建

```bat
cd src
build.bat
```

产物为 `src\out\Al_16606.exe`。环境一键安装见 `src\install_deps.bat`，
依赖固定版本见 `src\requirements.txt`，校验见 `src\verify_env.py`。详细参数说明见
[`src/README.md`](src/README.md)。

## 许可（务必阅读）

本项目采用**双层许可**，边界如下：

- **本项目自有源码（src/ 及全部原创逻辑）**：自定义许可协议
  **"禁止商业使用 · 强制开源"**，见 [`LICENSE`](LICENSE)。核心约束：
  1. **禁止一切商业使用**——不得销售、收费提供、用于任何营利/经营活动，或作为付费产品/服务的一部分；
  2. **强制开源**——任何使用、修改、分发行为（含以重写/换语言实现的"全部逻辑"）都必须按本协议完整开源，禁止闭源；
  3. 必须保留署名与许可声明，违约则授权自动终止。
- **内置 FFmpeg 及其库**：GPL-3.0-or-later，属第三方组件，**不受上述自定义许可约束**。
  对应源码、commit、校验和、构建来源与许可全文见 [`ffmpeg/FFMPEG-SOURCE.md`](ffmpeg/FFMPEG-SOURCE.md)，
  仓库随附源码归档以满足 GPLv3 第 6 节。
- 其它第三方依赖见 [`NOTICE.md`](NOTICE.md)。

> 说明：本项目自有代码的自定义许可，不取代也不改变 FFmpeg 二进制及其内置库的 GPLv3 义务；
> 反之，FFmpeg 的 GPLv3 允许商业使用，也不影响本项目自有代码的"禁止商用"条款。两者各管各的部分。

## Releases

预编译二进制作为 **GitHub Releases** 的附件发布，不纳入 Git 仓库（见 `.gitignore`）。
每个附件都有对应的 SHA-256 清单，见 `releases/SHA256SUMS.txt`。
