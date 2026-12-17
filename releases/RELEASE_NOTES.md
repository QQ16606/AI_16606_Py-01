# Al_16606 — Release 说明

## 资产（作为 Release 附件上传）

| 附件 | 大小 | 说明 |
|---|---|---|
| `Al_16606.exe` | 181.7 MiB | 主程序，PyInstaller onefile，内置 ffmpeg |
| `ffmpeg.exe` | 220.3 MiB | gyan.dev 9.1 full build |
| `ffprobe.exe` | 220.2 MiB | gyan.dev 9.1 full build |
| `ffplay.exe` | 221.9 MiB | gyan.dev 9.1 full build |
| `ffmpeg-9.1-source.tar.xz` | 11.8 MiB | **FFmpeg 9.1 对应源码 + 构建信息（GPLv3 必需）** |
| `SHA256SUMS.txt` | — | 全部资产的 SHA-256 校验清单 |

> 上传时可只放 `Al_16606.exe`（已内置 ffmpeg）；另三个 ffmpeg 可执行文件供需要单独调用
> ffmpeg 的用户取用。**但 `ffmpeg-9.1-source.tar.xz` 必须一并上传**——它满足 GPLv3 第 6 条
> 对内置 FFmpeg 二进制提供对应源码的要求。仓库内 `ffmpeg/source/` 另有一份等价归档作备份。

## 校验

下载后务必核对 SHA-256，清单见 `SHA256SUMS.txt`。

## 许可与合规

- 主程序采用 GPLv3 + 商业授权双许可，见仓库根目录 `LICENSE` / `COMMERCIAL.md`；第三方见 `NOTICE.md`。
- **内置 FFmpeg 为 GPLv3**：对应源码包为本附件 `ffmpeg-9.1-source.tar.xz`（含 FFmpeg 9.1 源码
  + `GYAN_BUILD_INFO/` 构建信息），仓库 `ffmpeg/` 目录另备等价归档，详见 `ffmpeg/FFMPEG-SOURCE.md`。
  请确认发布页对二进制的许可标注为 GPL-3.0-or-later，并保留源码获取途径。
