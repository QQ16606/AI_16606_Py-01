# Al_16606 — Release 说明

## 资产（作为 Release 附件上传）

| 附件 | 大小 | 说明 |
|---|---|---|
| `Al_16606.exe` | 181.7 MiB | 主程序，PyInstaller onefile，内置 ffmpeg |
| `ffmpeg.exe` | 220.3 MiB | gyan.dev 9.1 full build |
| `ffprobe.exe` | 220.2 MiB | gyan.dev 9.1 full build |
| `ffplay.exe` | 221.9 MiB | gyan.dev 9.1 full build |
| `SHA256SUMS.txt` | — | 全部资产的 SHA-256 校验清单 |

> 上传时可只放 `Al_16606.exe`（已内置 ffmpeg）；另三个 ffmpeg 可执行文件供需要单独调用
> ffmpeg 的用户取用。是否一并上传由发布者决定。

## 校验

下载后务必核对 SHA-256，清单见 `SHA256SUMS.txt`。

## 许可与合规

- 主程序源码与许可见仓库根目录 `LICENSE` / `NOTICE.md`。
- **内置 FFmpeg 为 GPLv3**：对应源码归档、commit、校验和、构建来源与 GPL 许可全文随仓库
  提供于 `ffmpeg/` 目录，详见 `ffmpeg/FFMPEG-SOURCE.md`。请确认发布页对二进制的许可标注
  为 GPL-3.0-or-later，并保留源码获取途径。
