FFmpeg 9.1 对应源码包（gyan.dev full 构建）
==================================================

本包是 AI_16606（Python 版）随发布二进制提供的 ffmpeg "对应源码"（Corresponding Source），
用于满足 GNU GPL v3 第 6 条对二进制分发的源码提供义务。


一、本包对应的二进制
--------------------
程序随附/内嵌的 ffmpeg 为：

  ffmpeg version 9.1-full_build-www.gyan.dev
  Copyright (c) 2000-2026 the FFmpeg developers
  built with gcc 16.2.0 (Rev6, Built by MSYS2 project)
  libavutil      61. 19.100 / 61. 19.100
  libavcodec     63. 24.100 / 63. 24.100
  libavformat    63. 16.100 / 63. 16.100
  libavdevice    63.  5.100 / 63.  5.100
  libavfilter    12.  8.100 / 12.  8.100
  libswscale     10.  5.100 / 10.  5.100
  libswresample   7.  6.100 /  7.  6.100

对应的三个可执行文件（SHA-256 见上层 checksum.txt，与实测逐字节一致）：
  ffmpeg.exe   231078400 bytes  3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf
  ffprobe.exe  230862848 bytes  ff181a5b52664aae7a9f673c3a718440706b33511e8a3e38064ff4f21f1a7bed
  ffplay.exe   232610304 bytes  35fa7c57b0c9e7fe64991f70dff52c5a273fce47d0fc329e7820362108590700


二、对应的上游源码
------------------
构建者（gyan.dev）在其官方包 README 中声明的源码位置为：

  https://github.com/FFmpeg/FFmpeg/commit/74e4393595cf2b5857f0da925c4e0dd74ea306e5

即 FFmpeg 9.1 release 分支在该提交（doc/APIchanges: add 9.1 cut line）处的快照。
本仓库 ffmpeg/source/ 内的归档 ffmpeg-9.1-src-74e4393595.tar.gz 即该提交的源码树，
含 COPYING.GPLv3、COPYING.GPLv2、COPYING.LGPLv2.1、COPYING.LGPLv3、CREDITS 等
许可证与署名全文。归档 SHA-256：
  5afdabf98fc1d7cbd7ce04ce4daa682aab837c51634b545eafc656af49039b7b

如需自行检出：

  git clone https://github.com/FFmpeg/FFmpeg.git
  git checkout 74e4393595cf2b5857f0da925c4e0dd74ea306e5


三、构建与安装信息（GPL-3.0 §6 (d)）
------------------------------------
本目录 GYAN_BUILD_INFO/ 提供复现该二进制所需的全部信息：

  configure.txt            —— 从该 ffmpeg.exe 内实测得到的完整 configure 参数（逐字，107 项）
  build-full.sh            —— 按上述参数与各外部库固定版本复现构建的脚本
  GPL-LIBRARIES.txt        —— 静态链接进该二进制的 GPL 系库：版本 + 许可 + 源码地址
  external-libraries.txt   —— gyan.dev 官方 README 中列出的全部外部库版本（86 项，佐证）
  gyan-official-README.txt —— gyan.dev 官方 9.1 full_build 包原始 README（含源码链接）

说明：构建者 gyan.dev 未公开发布其内部构建脚本，故 build-full.sh 是依据实测 configure
参数与官方版本清单编写的等价复现脚本。该二进制本身未打任何改变 FFmpeg 行为的源码补丁；
构建差异仅体现在 configure 参数（启用哪些外部库、静态链接、--disable-autodetect 等）
与工具链（MSYS2 / UCRT64 / gcc 16.2.0）上，均已逐字记录在 configure.txt 中。

重要：ffmpeg.org 的 vanilla ffmpeg-9.1 源码包不能单独充当对应源码 —— 本程序内嵌/随附的是
gyan.dev 的 full 构建，其 configure（启用 x264/x265/xavs2/xevd/xeve/rav1e/SVT 等大量外部库、
静态链接、禁用 autodetect）与 vanilla 默认配置不同，用 vanilla 源码按默认参数编译不出
等价二进制。构建者的差异全部体现在 configure 参数上，故这些参数与复现脚本一并提供，
以完整满足 GPL-3.0 第 6 条对「构建与安装信息」的要求。


四、许可
--------
本 FFmpeg 构建启用了 --enable-gpl --enable-version3，故整体以
GNU General Public License v3.0 or later 授权。

  FFmpeg: Copyright (c) 2000-2026 the FFmpeg developers
  License: https://www.gnu.org/licenses/gpl-3.0.html

源码树内 COPYING.GPLv3 为 GPL-3.0 全文；上层 licenses/ 目录另附 GPLv3/LGPL 文本。


五、包内结构
------------
  ffmpeg-9.1/                       FFmpeg 9.1 完整源码（commit 74e4393595 快照）
  ffmpeg-9.1/GYAN_BUILD_INFO/       本说明与构建信息
