# NOTICE — 第三方组件与许可

本软件包含/依赖以下第三方组件。各组件仍按其各自许可证授权。

## 内置 FFmpeg（随发布二进制分发）

- 来源：www.gyan.dev，FFmpeg `9.1-full_build-www.gyan.dev`
- 对应源码 commit：`74e4393595cf2b5857f0da925c4e0dd74ea306e5`
- 许可证：**GPL-3.0-or-later**（构建配置含 `--enable-gpl --enable-version3`）
- 对应源码归档、许可全文、校验和与构建来源详见 [`ffmpeg/FFMPEG-SOURCE.md`](ffmpeg/FFMPEG-SOURCE.md)
- 许可文本：`ffmpeg/licenses/GPL-3.0.txt`、`LGPL-2.1.txt`、`LGPL-3.0.txt`

FFmpeg 完整构建链接的外部库（x264/x265/aom/dav1d/svt-av1/libvpx/libopus/libmp3lame/...
完整名单见 `ffmpeg/README.txt`）各自遵循其许可证，署名见源码归档中的 `CREDITS` 文件与
`ffmpeg/licenses/FFmpeg-CREDITS.txt`。构建来源/脚本：https://github.com/GyanD/codexffmpeg

## Python 运行时依赖（构建/运行期由 pip 安装，不随二进制捆绑源码）

版本锁定见 `src/requirements.txt`。各组件许可证：

| 组件 | 许可证 |
|---|---|
| PyQt5 / PyQt5-Qt5 / PyQt5-sip | GPL-3.0 / LGPL-3.0（Qt5 为 LGPL-3.0 或 GPL） |
| numpy | BSD-3-Clause |
| soundcard | MIT |
| cffi / pycparser | MIT / BSD |
| windows-capture | MIT |
| opencv-python | Apache-2.0 |
| pyinstaller / pefile / altgraph / packaging / setuptools | GPL-2.0-or-later（仅构建/打包工具） |
| pywin32-ctypes | MIT |

各组件保留其原始许可证与署名；以实际安装包的 LICENSE 文件为准。

---

本 NOTICE 用于许可归属说明；如与随附的第三方许可原文冲突，以随附许可文本为准。
