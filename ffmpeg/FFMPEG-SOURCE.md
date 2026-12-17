# FFmpeg 对应源码与许可声明（GPLv3 Corresponding Source Notice）

本仓库的 Windows 发布包（`Al_16606.exe` 及随附的 `ffmpeg.exe` / `ffprobe.exe` / `ffplay.exe`）内置了
来自 **www.gyan.dev** 的 FFmpeg 静态构建。该构建使用 `--enable-gpl --enable-version3`，
按 **GNU General Public License v3.0 或更高版本（GPL-3.0-or-later）** 分发。

依据 GPLv3 第 6 节（ conveying non-source forms ）的要求，二进制分发时必须同时向接收者提供
"对应源码"（Corresponding Source）以及获取途径。本目录即为此而设。

---

## 1. 内置二进制

| 文件 | 大小 (bytes) | SHA-256 |
|---|---|---|
| `ffmpeg.exe` | 231078400 | `3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf` |
| `ffprobe.exe` | 230862848 | `ff181a5b52664aae7a9f673c3a718440706b33511e8a3e38064ff4f21f1a7bed` |
| `ffplay.exe` | 232610304 | `35fa7c57b0c9e7fe64991f70dff52c5a273fce47d0fc329e7820362108590700` |

- 版本标识：`ffmpeg version 9.1-full_build-www.gyan.dev`
- 编译器：`gcc 16.2.0 (Rev6, Built by MSYS2 project)`
- 构建配置：见本目录 [`buildconf.txt`](buildconf.txt)，原始输出见 [`version.txt`](version.txt)
- 校验依据：本目录 [`checksum.txt`](checksum.txt)（与实测逐字节一致）

## 2. FFmpeg 对应源码（随发布包提供）

| 项 | 值 |
|---|---|
| 源码归档（随仓库提供） | [`source/ffmpeg-9.1-src-74e4393595.tar.gz`](source/ffmpeg-9.1-src-74e4393595.tar.gz) |
| 该归档 SHA-256 | `5afdabf98fc1d7cbd7ce04ce4daa682aab837c51634b545eafc656af49039b7b` |
| 上游 commit（完整） | `74e4393595cf2b5857f0da925c4e0dd74ea306e5` |
| 短 commit | `74e4393595` |
| commit 页面 | https://github.com/FFmpeg/FFmpeg/commit/74e4393595cf2b5857f0da925c4e0dd74ea306e5 |
| 归档直链 | https://github.com/FFmpeg/FFmpeg/archive/74e4393595cf2b5857f0da925c4e0dd74ea306e5.tar.gz |
| 上游仓库 | https://github.com/FFmpeg/FFmpeg |

该归档为 gyan.dev 官方 README 标注的对应源码 commit（"Source Code" 字段），内含
`COPYING.GPLv3`、`COPYING.LGPLv2.1`、`COPYING.LGPLv3`、`CREDITS` 等完整许可与署名文件。

## 3. 构建来源（第三方库与构建脚本）

FFmpeg 完整构建链接了 100+ 个外部库（x264/x265/aom/dav1d/svt-av1/vpx/opus/lame/... 完整清单见
[`README.txt`](README.txt) 的 "External libraries" 一节）。这些库的源码获取方式、配套补丁与
可复现构建脚本由发行方 GyanD 在其支持仓库维护：

- 构建来源与脚本：**https://github.com/GyanD/codexffmpeg**
- 发行方主页：https://www.gyan.dev/ffmpeg/builds/
- 各外部组件按其各自许可证（GPL / LGPL / BSD / MIT 等）授权；完整归属见随源码归档的
  `CREDITS` 文件与 [`licenses/`](licenses/) 目录。

任何接收者可据此获得本二进制所使用的全部组件的源码，并可复现或替换构建，符合 GPLv3 对应源码要求。

## 4. 许可证文本

| 文件 | 说明 |
|---|---|
| [`licenses/GPL-3.0.txt`](licenses/GPL-3.0.txt) | GNU GPL v3 全文（取自 FFmpeg 源码归档 `COPYING.GPLv3`） |
| [`licenses/LGPL-2.1.txt`](licenses/LGPL-2.1.txt) | GNU LGPL v2.1 全文 |
| [`licenses/LGPL-3.0.txt`](licenses/LGPL-3.0.txt) | GNU LGPL v3 全文 |
| [`licenses/FFmpeg-CREDITS.txt`](licenses/FFmpeg-CREDITS.txt) | FFmpeg 官方署名文件 |
| [`LICENSE`](LICENSE) | gyan.dev 构建包自带许可证说明原文（GPLv3） |

**许可边界**：本项目自有代码（src/）采用仓库根目录的自定义"禁止商用 · 强制开源"许可，
该许可仅约束作者原创部分，**不取代、不削弱 GPLv3 对上述 FFmpeg 二进制及其内置库的约束**，
也不对第三方组件附加任何限制；反之，GPLv3 允许商业使用的特性也不影响自有代码的禁商用条款。

## 5. 使用与再分发注意

1. 本程序在打包时将本目录的 ffmpeg 二进制一并内置进 `Al_16606.exe`，运行时调起；发布包同时
   随附独立的 ffmpeg/ffprobe/ffplay，故这些二进制的分发须遵守本声明与 GPLv3。
2. 若替换二进制，必须同步更新本文件的版本号、commit、SHA-256 与构建配置，再行发布。
3. 本声明所有数据（版本、commit、校验和、外部库清单、许可文本）均取自本仓库随附的原生文件：
   `buildconf.txt`、`checksum.txt`、`version.txt`、`README.txt` 及 FFmpeg 源码归档。
4. 本声明基于 2026-12-17 随仓库打包时的实测值编写。
