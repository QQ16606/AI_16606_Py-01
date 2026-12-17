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

## 许可

- **本项目源码**：见 [`LICENSE`](LICENSE)。
- **内置 FFmpeg**：GPL-3.0-or-later。对应源码、commit、校验和、构建来源与许可全文见
  [`ffmpeg/FFMPEG-SOURCE.md`](ffmpeg/FFMPEG-SOURCE.md)。仓库随附源码归档以满足 GPLv3 第 6 节。
- 其它第三方依赖见 [`NOTICE.md`](NOTICE.md)。

> 注意：本项目代码许可证不取代 FFmpeg 二进制及其内置库的 GPLv3 义务。

## Releases

预编译二进制作为 **GitHub Releases** 的附件发布，不纳入 Git 仓库（见 `.gitignore`）。
每个附件都有对应的 SHA-256 清单，见 `releases/SHA256SUMS.txt`。
