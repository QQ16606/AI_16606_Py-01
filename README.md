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
├── releases/                发布资产（走 GitHub Releases 附件，exe 不进 Git）
│   ├── Al_16606.exe
│   ├── ffmpeg.exe / ffprobe.exe / ffplay.exe
│   ├── ffmpeg-9.1-source.tar.xz   FFmpeg 对应源码包（GPLv3 必需，含 GYAN_BUILD_INFO）
│   ├── SHA256SUMS.txt
│   └── RELEASE_NOTES.md
├── LICENSE                  GPLv3 许可证全文（默认许可）
├── COMMERCIAL.md            双许可说明（闭源商用需书面授权）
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

本项目自有源码采用 **GPLv3 + 商业授权的双许可模式**，详见 [`COMMERCIAL.md`](COMMERCIAL.md)：

- **默认 GPL-3.0-or-later**（见 [`LICENSE`](LICENSE)）：**允许商业使用与收费**；
  但任何对外分发衍生作品（含重写/换语言实现的"全部逻辑"）都必须以 GPLv3 公开完整源码、禁止闭源。
- **闭源商用**：如需不公开源码地用于商业产品/服务，须单独取得书面商业授权（联系方式见 `COMMERCIAL.md`）。
- **内置 FFmpeg 及其库**：GPL-3.0-or-later，属第三方组件，**不适用上述双许可**。
  对应源码、commit、校验和、构建来源与许可全文见 [`ffmpeg/FFMPEG-SOURCE.md`](ffmpeg/FFMPEG-SOURCE.md)，
  仓库随附源码归档以满足 GPLv3 第 6 节。
- 其它第三方依赖见 [`NOTICE.md`](NOTICE.md)。

> 说明：FFmpeg 及第三方库按各自原始许可证授权，本项目的商业授权不覆盖它们；两者各管各的部分。

## Releases

预编译二进制与 FFmpeg 对应源码包 `ffmpeg-9.1-source.tar.xz` 作为 **GitHub Releases** 附件发布，
exe 不纳入 Git 仓库（见 `.gitignore`）；源码包在 `ffmpeg/source/` 另有一份等价归档作备份。
每个附件的 SHA-256 清单见 `releases/SHA256SUMS.txt`。
