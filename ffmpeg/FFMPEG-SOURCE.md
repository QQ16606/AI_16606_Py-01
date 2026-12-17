# FFmpeg 对应源码与许可声明

本仓库随发布二进制提供的 ffmpeg 为 gyan.dev 的 `9.1-full_build` 静态构建，
构建配置含 `--enable-gpl --enable-version3`，按 **GPL-3.0-or-later** 分发。
按 GPLv3 第 6 条，分发二进制须同时提供"对应源码"及构建信息，本目录即为此而设。

## 1. 内嵌二进制

| 项 | 内容 |
|---|---|
| 组件 | FFmpeg |
| 版本 | `9.1-full_build-www.gyan.dev` |
| 构建者 | gyan.dev（https://www.gyan.dev/ffmpeg/builds/） |
| 构建工具链 | gcc 16.2.0 (Rev6, Built by MSYS2 project)，静态链接 |
| 版权 | Copyright (c) 2000-2026 the FFmpeg developers |
| 许可 | **GNU General Public License v3.0 or later（GPL-3.0-or-later）** |
| 上游源码 | https://github.com/FFmpeg/FFmpeg/commit/74e4393595cf2b5857f0da925c4e0dd74ea306e5 |
| 对应源码包 | **GitHub Releases 附件** `ffmpeg-9.1-source.tar.xz`（FFmpeg 9.1 完整源码 + 内含 `GYAN_BUILD_INFO/`），SHA-256 `2f62e05f0c85bb53684e59aa44cc5c26488bd5b4ffad7d03e2a2b4b42e671431` |
| 仓库内备份 | `ffmpeg/source/ffmpeg-9.1-src-74e4393595.tar.gz`（同一 commit `74e4393595` 的完整源码树，源码部分与 Release 附件一致；**不含** `GYAN_BUILD_INFO/`）。构建信息另由仓库内 [`GYAN_BUILD_INFO/`](GYAN_BUILD_INFO/README.txt) 单独提供 |

> 两份源码归档的 **FFmpeg 源码部分等价**：同为 FFmpeg 9.1 源码树（commit `74e4393595`），
> 逐文件核对一致，仅顶层目录名不同（`ffmpeg-9.1/` 与 `FFmpeg-74e4393595/`）。
> 区别仅在于 **构建信息 `GYAN_BUILD_INFO/` 只打包进 Release 的 `ffmpeg-9.1-source.tar.xz` 附件**，
> 仓库内的 `.tar.gz` 备份并不含该目录；这部分改由仓库内单独 track 的
> [`GYAN_BUILD_INFO/`](GYAN_BUILD_INFO/README.txt) 提供（实测 configure 参数、可复现构建脚本、
> 外部库版本清单、构建者官方 README）。三者合起来完整覆盖 GPLv3 第 6 条要求的
> 「对应源码 + 构建与安装信息」。
> 之所以不以 ffmpeg.org 的 vanilla 发行包充当对应源码：本二进制是 gyan.dev 的 full 构建，
> 其配置（启用哪些外部库、静态链接、`--disable-autodetect`）与 vanilla 默认不同，
> 用 vanilla 源码按默认参数编译不出等价二进制；构建差异全部体现在 configure 参数上，
> 故这些参数与复现脚本一并提供，以完整满足 GPLv3 第 6 条对「构建与安装信息」的要求。

随附二进制（SHA-256 见 [`checksum.txt`](checksum.txt)，与实测逐字节一致）：

| 文件 | 大小 (bytes) | SHA-256 |
|---|---|---|
| `ffmpeg.exe` | 231078400 | `3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf` |
| `ffprobe.exe` | 230862848 | `ff181a5b52664aae7a9f673c3a718440706b33511e8a3e38064ff4f21f1a7bed` |
| `ffplay.exe` | 232610304 | `35fa7c57b0c9e7fe64991f70dff52c5a273fce47d0fc329e7820362108590700` |

编译配置（从本二进制 `ffmpeg -version` 实测，逐字；完整 107 项见
[`GYAN_BUILD_INFO/configure.txt`](GYAN_BUILD_INFO/configure.txt)）：

```
configuration: --enable-gpl --enable-version3 --enable-static --disable-w32threads
--disable-autodetect --enable-cairo --enable-fontconfig --enable-iconv --enable-gnutls
--enable-lcms2 --enable-libxml2 --enable-gmp --enable-bzlib --enable-lzma
--enable-libsnappy --enable-zlib --enable-libcurl --enable-librabbitmq --enable-librist
--enable-libsrt --enable-libssh --enable-libzmq --enable-avisynth --enable-libbluray
--enable-libcaca --enable-libdvdnav --enable-libdvdread --enable-sdl2
--enable-vapoursynth --enable-libaribb24 --enable-libaribcaption --enable-libdav1d
--enable-libdavs2 --enable-liblcevc-dec --enable-libopenjpeg --enable-libquirc
--enable-libuavs3d --enable-libxevd --enable-libzvbi --enable-libastcenc
--enable-liboapv --enable-libqrencode --enable-librav1e --enable-libsvtav1
--enable-libvvenc --enable-libwebp --enable-libx264 --enable-libx265
--enable-libxavs2 --enable-libxeve --enable-libxvid --enable-libaom --enable-libjxl
--enable-libsvtjpegxs --enable-libvpx --enable-mediafoundation --enable-libass
--enable-frei0r --enable-libfreetype --enable-libfribidi --enable-libharfbuzz
--enable-liblensfun --enable-libopencolorio --enable-libvidstab --enable-libvmaf
--enable-libzimg --enable-amf --enable-cuda-llvm --enable-cuvid --enable-dxva2
--enable-d3d11va --enable-d3d12va --enable-ffnvcodec --enable-libvpl --enable-nvdec
--enable-nvenc --enable-vaapi --enable-vulkan --enable-libplacebo --enable-opencl
--enable-libcdio --enable-openal --enable-libgme --enable-libmodplug
--enable-libopenmpt --enable-libopencore-amrwb --enable-libmp3lame --enable-libshine
--enable-libtheora --enable-libtwolame --enable-libvo-amrwbenc --enable-libcodec2
--enable-libilbc --enable-libgsm --enable-liblc3 --enable-libopencore-amrnb
--enable-libopus --enable-libspeex --enable-libvorbis --enable-ladspa
--enable-libbs2b --enable-libflite --enable-libmysofa --enable-librubberband
--enable-libsoxr --enable-chromaprint --enable-whisper
```

由于该构建启用了 `--enable-gpl`，此 ffmpeg 二进制整体受 GPL-3.0-or-later 约束。
按 GPL-3.0 第 6 条，分发本程序二进制时已同时提供其对应源码，由以下三部分构成：
① Release 附件 `ffmpeg-9.1-source.tar.xz`（完整源码树，内含 `GYAN_BUILD_INFO/`）；
② 仓库内 `source/ffmpeg-9.1-src-74e4393595.tar.gz`（同一 commit 的源码备份，不含构建信息）；
③ 仓库内单独 track 的 [`GYAN_BUILD_INFO/`](GYAN_BUILD_INFO/README.txt)（实测 configure 参数、
可复现构建脚本、外部库版本清单、构建方官方 README）。
②与③的源码部分逐文件等价，构建信息以①与③为准。

ffmpeg.org 的 vanilla `ffmpeg-9.1` 源码**不能单独充当**对应源码：本程序用的是 gyan.dev 的
full 构建，其 configure 与 vanilla 默认配置不同，按默认参数编译不出等价二进制；构建方差异
全部体现在 configure 参数上，故连同复现脚本一并提供。构建来源/脚本另见
https://github.com/GyanD/codexffmpeg 。

## 2. 该 ffmpeg 构建内含的第三方编码库（静态链接）

以下库被静态编译进上述 ffmpeg 二进制，其源码不在 FFmpeg 源码包内，需从各自项目获取。
版本取自 gyan.dev 官方 9.1 full_build 包的版本清单，并与本二进制的 configure 开关交叉核对；
许可取自各库官方 LICENSE 文件（经核实）。完整表见
[`GYAN_BUILD_INFO/GPL-LIBRARIES.txt`](GYAN_BUILD_INFO/GPL-LIBRARIES.txt)。

**GPL 系库**（其源码需随 GPLv3 分发一并提供）：

| 组件 | 构建版本 | 许可 | 源码 |
|---|---|---|---|
| libx264 | `0.165.3223` | GPL-2.0-or-later | https://code.videolan.org/videolan/x264 |
| libx265 | `4.3-107-g0aa41217` | GPL-2.0 | https://bitbucket.org/multicoreware/x265_git |
| libxvid | `xvidcore 1.3.7-5` | GPL-2.0-or-later | https://github.com/arthenica/xvidcore |
| libxavs2 | `1.4` | GPL-2.0 | https://github.com/pkuvcl/xavs2 |
| libvidstab | `vid.stab v1.1.0-291-ge2445c4` | GPL-2.0-or-later | https://github.com/georgmartius/vid.stab |
| librubberband | `v4.0.0-2-ge4296ac` | GPL-2.0-or-later | https://github.com/breakfastquay/rubberband |

**其它静态链接的主要编码库**（BSD / Apache 系，非 GPL，按各自许可；列出便于溯源）：

| 组件 | 构建版本 | 许可 | 源码 |
|---|---|---|---|
| librav1e | `p20250624-8-g31435de` | BSD-2-Clause | https://github.com/xiph/rav1e |
| libsvtav1 | `v4.3.0-139-gd0d5c7e01` | BSD-3-Clause-Clear | https://github.com/AOMediaCodec/SVT-AV1 |
| libsvtjpegxs | `v0.10.0-31-g2dc3564` | BSD-2-Clause-Patent | https://github.com/OpenVisualCloud/SVT-JPEG-XS |
| libxeve | `v0.7.1` | BSD-2-Clause（Samsung EVC） | https://github.com/mpeg5/xeve |
| libxevd | `v0.8.0` | BSD-2-Clause（Samsung EVC） | https://github.com/mpeg5/xevd |

各库具体提交见版本后缀 `-g<commit>`。完整 86 项外部库清单与版本见
[`GYAN_BUILD_INFO/external-libraries.txt`](GYAN_BUILD_INFO/external-libraries.txt)。
注：上述二进制整体因 `--enable-gpl --enable-version3` 而按 GPL-3.0-or-later 分发；
表中逐库许可仅用于标注各库源码的获取来源与其原始授权，不改变整体的 GPLv3 义务。

## 3. 许可证文本

| 文件 | 说明 |
|---|---|
| [`licenses/GPL-3.0.txt`](licenses/GPL-3.0.txt) | GNU GPL v3 全文（取自 FFmpeg 源码归档 `COPYING.GPLv3`） |
| [`licenses/LGPL-2.1.txt`](licenses/LGPL-2.1.txt) | GNU LGPL v2.1 全文 |
| [`licenses/LGPL-3.0.txt`](licenses/LGPL-3.0.txt) | GNU LGPL v3 全文 |
| [`licenses/FFmpeg-CREDITS.txt`](licenses/FFmpeg-CREDITS.txt) | FFmpeg 官方署名文件 |
| [`LICENSE`](LICENSE) | gyan.dev 构建包自带许可证说明原文（GPLv3） |

**许可边界**：本项目自有代码（src/）采用仓库根目录的 GPLv3 + 商业授权双许可（见 `COMMERCIAL.md`），
该许可仅约束作者原创部分，不取代、不削弱 GPLv3 对 FFmpeg 二进制及其内置库的约束，
也不对第三方组件附加限制；本项目的商业授权亦不覆盖 FFmpeg 及其内置库的 GPLv3 义务。

## 4. 使用与再分发注意

1. 本程序在打包时将上述 ffmpeg 二进制一并内置进 `Al_16606.exe`，运行时调起；发布包同时
   随附独立的 ffmpeg/ffprobe/ffplay，故这些二进制的分发须遵守本声明与 GPLv3。
2. 若替换二进制，必须同步更新本声明及 `GYAN_BUILD_INFO/` 内的版本号、commit、SHA-256、
   configure 参数与库版本，再行发布。
3. 本声明所有数据均取自本仓库随附的原生文件：`buildconf.txt`、`checksum.txt`、
   `version.txt`、`README.txt` 及 FFmpeg 源码归档，基于 2026-12-17 实测编写。
