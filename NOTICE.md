# NOTICE — 许可与第三方组件

## 本项目自有源码（src/ 及全部原创逻辑）

- 许可：**GPL-3.0-or-later + 商业授权的双许可模式**，见根目录 [`LICENSE`](LICENSE) 与 [`COMMERCIAL.md`](COMMERCIAL.md)。
- 默认 GPLv3：**允许商业使用与收费**；但对外分发衍生作品（含重写、换语言实现的全部逻辑）必须以 GPLv3 公开完整源码、禁止闭源。
- 闭源商用需单独取得书面商业授权；未经授权闭源分发即违反 GPLv3。
- 该许可仅约束本项目原创部分，不施加于下列第三方组件，也不改变其许可证。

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

| 组件 | 许可证（PyPI 官方元数据核实） |
|---|---|
| PyQt5 | GPL-3.0 |
| PyQt5-Qt5 | LGPL-3.0 |
| PyQt5-sip | BSD-2-Clause |
| numpy | BSD-3-Clause |
| soundcard | BSD-3-Clause |
| cffi | MIT |
| pycparser | BSD-3-Clause |
| windows-capture | MIT |
| opencv-python | Apache-2.0 |
| pyinstaller | GPL-2.0-or-later（含 bootloader 例外） |
| pyinstaller-hooks-contrib | Apache-2.0 / GPL-2.0-or-later |
| pefile | MIT |
| altgraph | MIT |
| packaging | Apache-2.0 OR BSD-2-Clause |
| setuptools | MIT |
| pywin32-ctypes | BSD-3-Clause |

> 上述许可取自各包 PyPI 官方元数据（2026-12-17 核实），仅构建/运行期由 pip 安装，
> 不随发布二进制捆绑源码；以实际安装包的 LICENSE 文件为准。

---

本 NOTICE 用于许可归属说明；如与随附的第三方许可原文冲突，以随附许可文本为准。
