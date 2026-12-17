# -*- coding: utf-8 -*-
# =============================================================================
# Al_16606 源码 — GPLv3 + 商业授权双许可（见 LICENSE 与 COMMERCIAL.md）
# Copyright (c) 2026 Al_16606 author. All rights reserved.
# 默认 GPL-3.0-or-later：允许商业使用与收费；对外分发衍生作品必须以 GPLv3
# 公开完整源码、禁止闭源。闭源商用须单独取得书面商业授权（见 COMMERCIAL.md）。
# SPDX-License-Identifier: GPL-3.0-or-later
# =============================================================================
"""防数据损坏机制（9 套，移植自 ProStream-Rust guard.rs）。

1. 录制中每 ~256MiB 对输出文件 fsync 一次（后台线程轮询，不阻塞录制）
2. 停止时 fsync + 重新封口/补索引（fMP4 本身可播；损坏时用 ffmpeg -c copy 重封）
3. 成品校验（时长/分辨率/音频 + 解码头部），失败隔离为 `_校验失败_<ms>`
4. 原子落盘：先写 `<主名>.building.<ext>`，校验通过后 os.replace 原子改名
5. 原片备份 `_原始` 永不覆盖，冲突时用 `_原始_<unixms>`
6. pending 状态文件（输出/阶段/尝试次数），启动时扫描并恢复
7. 崩溃残留/截断 mp4 抢救（可播则改名 `_中断可播_<秒>s`）
8. 恢复失败重试调度（递增 attempt，上限 5 次，下次启动继续）
9. 单实例锁 + 同进程输出去重
"""
from __future__ import annotations

import json
import hashlib
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000
FSYNC_STEP_BYTES = 256 * 1024 * 1024
MAX_ATTEMPTS = 5
MIN_SALVAGE_BYTES = 100_000
MIN_SALVAGE_DURATION_MS = 1000

BACKUP_MARK = "_原始"
OLD_PRODUCT_MARK = "_旧成品_"
VERIFY_FAIL_MARK = "_校验失败_"
SALVAGE_MARK = "_中断可播_"
WORK_DIR_SUFFIX = "_tmp"

_claims: set[str] = set()
_active_stagings: set[str] = set()
_claims_lock = threading.Lock()


def now_ms() -> int:
    return int(time.time() * 1000)


def work_dir_path(output_dir: str | Path, base: str) -> Path:
    """每次录制一个可见临时文件夹，收纳所有中间文件。"""
    return Path(output_dir) / f"{base}{WORK_DIR_SUFFIX}"


def cleanup_work_dir(path: str | Path) -> bool:
    """只删除本程序创建的临时文件夹，防止误删用户目录。"""
    try:
        p = Path(path)
        if not p.is_dir():
            return False
        if not (p.name.endswith(WORK_DIR_SUFFIX)
                and p.name.startswith("Al_16606_")):
            return False
        shutil.rmtree(p, ignore_errors=True)
        return not p.exists()
    except OSError:
        return False


def state_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "FlawlessScreenCapture"


def ensure_state_dir() -> Path:
    d = state_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def log(msg: str):
    try:
        d = ensure_state_dir()
        with open(d / "guard.log", "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except OSError:
        pass


# ---------------- 命名规则 ----------------
def main_name(p: str | Path) -> str:
    return os.path.splitext(os.path.basename(str(p)))[0]


def ext_of(p: str | Path) -> str:
    return os.path.splitext(os.path.basename(str(p)))[1]


def sap(p: str | Path, suffix: str) -> Path:
    p = Path(p)
    return p.with_name(f"{p.stem}{suffix}{p.suffix}")


def staging_path(output: str | Path) -> Path:
    p = Path(output)
    return p.with_name(f"{p.stem}.building{p.suffix}")


def backup_path(p: str | Path) -> Path:
    p = Path(p)
    return p.with_name(f"{p.stem}{BACKUP_MARK}{p.suffix}")


def backup_alt_path(p: str | Path, ms: int) -> Path:
    p = Path(p)
    return p.with_name(f"{p.stem}{BACKUP_MARK}_{ms}{p.suffix}")


def old_product_path(p: str | Path, ms: int) -> Path:
    p = Path(p)
    return p.with_name(f"{p.stem}{OLD_PRODUCT_MARK}{ms}{p.suffix}")


def verify_fail_path(p: str | Path, ms: int) -> Path:
    p = Path(p)
    return p.with_name(f"{p.stem}{VERIFY_FAIL_MARK}{ms}{p.suffix}")


def salvage_video_path(p: str | Path, secs: int) -> Path:
    p = Path(p)
    return p.with_name(f"{p.stem}{SALVAGE_MARK}{max(1, int(secs))}s{p.suffix}")


def unique_path(factory, limit: int = 1000) -> Path:
    for i in range(limit):
        p = factory(now_ms() + i)
        if not os.path.exists(p):
            return p
    return factory(now_ms() + limit)


def move_file(src: str | Path, dst: str | Path):
    dst = Path(dst)
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    os.replace(str(src), str(dst))


def delete_safe(p: str | Path):
    try:
        os.remove(p)
    except OSError:
        pass


def fsync_file(p: str | Path) -> bool:
    try:
        fd = os.open(str(p), os.O_RDWR)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return True
    except OSError:
        return False


def atomic_write_text(path: str | Path, text: str):
    path = Path(path)
    tmp = path.with_name(path.name + f".tmp{now_ms()}")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp), str(path))
    except OSError:
        delete_safe(tmp)


def atomic_write_json(path: str | Path, value):
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2))


def read_json(path: str | Path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, type(default)) else default
    except (OSError, ValueError):
        return default


# ---------------- 探测 / 校验 ----------------
def probe(ffmpeg: str, path: str | Path):
    """Return (duration_ms, width, height, has_audio) or None."""
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                           timeout=25, creationflags=CREATE_NO_WINDOW)
        text = (r.stderr or b"").decode("utf-8", "ignore")
    except Exception:
        return None
    dur_ms = 0
    for line in text.splitlines():
        if "Duration:" in line:
            try:
                hms = line.split("Duration:")[1].split(",")[0].strip()
                h, m, s = hms.split(":")
                dur_ms = int((int(h) * 3600 + int(m) * 60 + float(s)) * 1000)
            except Exception:
                pass
            break
    width = height = 0
    has_audio = "Audio:" in text
    import re
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", text, re.S)
    if m:
        width, height = int(m.group(1)), int(m.group(2))
    if dur_ms <= 0 and width == 0:
        return None
    return dur_ms, width, height, has_audio


def decode_head(ffmpeg: str, path: str | Path, seconds: float = 1.0) -> bool:
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-v", "error", "-i", str(path),
                            "-t", str(seconds), "-f", "null", "-"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                           timeout=30, creationflags=CREATE_NO_WINDOW)
        return r.returncode == 0
    except Exception:
        return False


def verify_product(ffmpeg: str, path: str | Path, require_audio: bool = False):
    if not os.path.isfile(path) or os.path.getsize(path) < 10_000:
        return False, "文件不存在或过小"
    info = probe(ffmpeg, path)
    if info is None:
        return False, "无法探测"
    dur_ms, w, h, has_audio = info
    if dur_ms < 1000 or w <= 0 or h <= 0:
        return False, f"时长/分辨率异常 {dur_ms}ms {w}x{h}"
    if require_audio and not has_audio:
        return False, "缺少音轨"
    if not decode_head(ffmpeg, path):
        return False, "头部解码失败"
    return True, ""


def stream_duration_s(ffmpeg: str, path: str | Path,
                      selector: str = "0:v:0") -> float:
    """用 ffmpeg -c copy 的空输出探单条流的真实时长（不需要 ffprobe）。"""
    try:
        r = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostats",
             "-i", str(path), "-map", selector, "-c", "copy",
             "-f", "null", "-", "-progress", "pipe:1"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=120, creationflags=CREATE_NO_WINDOW)
        text = (r.stdout or b"").decode("utf-8", "ignore")
    except Exception:
        return 0.0
    last = 0.0
    for line in text.splitlines():
        if line.startswith("out_time_us="):
            try:
                last = max(last, int(line.split("=", 1)[1]) / 1_000_000.0)
            except ValueError:
                pass
    return last


def sync_audio_to_video(ffmpeg: str, path: str | Path,
                        require_audio: bool = False,
                        threshold_s: float = 0.030) -> tuple[bool, str]:
    """成片尾部安全网：音轨比画面短/长超过阈值时补静音或裁尾，保持等长。

    画面流不重编码。正常录制的实时音频已经在时间轴上对齐，这一步只处理
    FFmpeg 停止时最后几十毫秒的收尾差。
    """
    dv = stream_duration_s(ffmpeg, path, "0:v:0")
    da = stream_duration_s(ffmpeg, path, "0:a:0")
    if dv <= 0.0:
        return False, "无视频流"
    if da <= 0.0:
        return (False, "缺少音轨") if require_audio else (True, "")
    if abs(dv - da) <= threshold_s:
        return True, ""
    tmp = audio_mux_path(path)
    delete_safe(tmp)
    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(path), "-map", "0:v:0", "-map", "0:a:0",
            "-c:v", "copy", "-af", "apad", "-t", f"{dv:.3f}",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", "-f", "mp4", tmp]
    try:
        r = subprocess.run(args, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, timeout=600,
                           creationflags=CREATE_NO_WINDOW)
        if r.returncode != 0 or not os.path.isfile(tmp):
            tail = (r.stderr or b"").decode("utf-8", "ignore")[-300:]
            delete_safe(tmp)
            return False, tail or f"音画时长修整退出码 {r.returncode}"
        os.replace(tmp, str(path))
        fsync_file(path)
        log(f"audio/video duration synced video={dv:.3f}s audio={da:.3f}s path={path}")
        return True, ""
    except Exception as exc:
        delete_safe(tmp)
        return False, repr(exc)


def _video_container(path: str | Path) -> str:
    return "webm" if os.path.splitext(str(path))[1].lower() == ".webm" else "mp4"


def audio_mux_path(video_path: str | Path) -> str:
    ext = ".webm" if _video_container(video_path) == "webm" else ".mp4"
    return str(video_path) + ".mux" + ext


def _audio_encoder_args(audio_codec: str, container: str = "mp4") -> list[str]:
    codec = str(audio_codec or "AAC").upper()
    if container == "webm":
        # WebM 只支持 Opus/Vorbis 音频，统一用 Opus。
        codec = "OPUS"
    if codec == "MP3":
        return ["-c:a", "libmp3lame", "-b:a", "192k"]
    if codec == "OPUS":
        return ["-c:a", "libopus", "-b:a", "192k", "-strict", "-2"]
    return ["-c:a", "aac", "-b:a", "192k"]


def mux_audio(ffmpeg: str, video_path: str | Path, wav_path: str | Path,
              audio_codec: str = "AAC", on_start=None):
    """把 WAV 音轨合并进视频（视频流 copy），成功后替换 video_path。"""
    video_path = str(video_path)
    wav_path = str(wav_path or "")
    if not (video_path and os.path.isfile(video_path)
            and os.path.getsize(video_path) > 100_000):
        return False, "视频文件不存在或过小"
    if not (wav_path and os.path.isfile(wav_path)
            and os.path.getsize(wav_path) > 2000):
        return False, "音频文件不存在或过小"
    tmp = audio_mux_path(video_path)
    delete_safe(tmp)
    container = _video_container(video_path)
    if container == "webm":
        out_args = ["-f", "webm", tmp]
    else:
        out_args = ["-movflags", "+faststart", tmp]
    args = [ffmpeg, "-y", "-loglevel", "error",
            "-i", video_path, "-i", wav_path,
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
            *_audio_encoder_args(audio_codec, container),
            *out_args]
    proc = None
    try:
        proc = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, creationflags=CREATE_NO_WINDOW,
        )
        if on_start is not None:
            try:
                on_start(int(proc.pid))
            except Exception:
                pass
        _, err = proc.communicate()
        if proc.returncode != 0:
            tail = (err or b"").decode("utf-8", "ignore")[-300:]
            delete_safe(tmp)
            return False, tail or f"ffmpeg 退出码 {proc.returncode}"
        if not os.path.isfile(tmp) or os.path.getsize(tmp) < 100_000:
            delete_safe(tmp)
            return False, "未生成有效合并文件"
        os.replace(tmp, video_path)
        return True, ""
    except Exception as exc:
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        delete_safe(tmp)
        return False, repr(exc)


def remux_video_clean(ffmpeg: str, path: str | Path) -> tuple[str, int, str]:
    """强杀后的 fMP4 常常尾部残缺；只重封视频流，得到真实可播时长。"""
    src = str(path)
    tmp = src + f".video{now_ms()}.mp4"
    try:
        r = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
             "-i", src, "-map", "0:v:0", "-c:v", "copy", "-an",
             "-movflags", "+faststart", "-f", "mp4", tmp],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=300, creationflags=CREATE_NO_WINDOW)
        if r.returncode != 0 or not os.path.isfile(tmp):
            delete_safe(tmp)
            return "", 0, f"重封退出码 {r.returncode}"
        info = probe(ffmpeg, tmp)
        if not info or info[0] < MIN_SALVAGE_DURATION_MS or info[1] <= 0:
            delete_safe(tmp)
            return "", 0, "重封后视频不可播"
        return tmp, int(info[0]), ""
    except Exception as exc:
        delete_safe(tmp)
        return "", 0, repr(exc)


def mux_aligned_wav(ffmpeg: str, video_path: str | Path, wav_path: str | Path,
                    lead_s: float, duration_s: float,
                    audio_codec: str = "AAC") -> tuple[bool, str]:
    """按视频真实 0 点裁 WAV，并补静音到视频真实时长；视频流不重编码。"""
    video_path = str(video_path)
    wav_path = str(wav_path)
    if not (os.path.isfile(video_path) and os.path.isfile(wav_path)):
        return False, "视频或 WAV 不存在"
    lead = max(0.0, float(lead_s))
    dur = max(0.1, float(duration_s))
    tmp = audio_mux_path(video_path)
    delete_safe(tmp)
    end = lead + dur
    af = (f"atrim=start={lead:.3f}:end={end:.3f},"
          f"asetpts=PTS-STARTPTS,apad=whole_dur={dur:.3f}")
    args = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", video_path, "-i", wav_path,
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-af", af, "-t", f"{dur:.3f}",
            *_audio_encoder_args(audio_codec, "mp4"),
            "-movflags", "+faststart", "-f", "mp4", tmp]
    try:
        r = subprocess.run(args, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, timeout=600,
                           creationflags=CREATE_NO_WINDOW)
        if r.returncode != 0 or not os.path.isfile(tmp):
            tail = (r.stderr or b"").decode("utf-8", "ignore")[-300:]
            delete_safe(tmp)
            return False, tail or f"音轨修复退出码 {r.returncode}"
        try:
            os.replace(tmp, video_path)
            fsync_file(video_path)
        except OSError as exc:
            delete_safe(tmp)
            return False, repr(exc)
        return True, ""
    except Exception as exc:
        delete_safe(tmp)
        return False, repr(exc)


def repair_recovered_audio(ffmpeg: str, staging: str | Path,
                           wav_path: str | Path, lead_s: float,
                           audio_codec: str = "AAC") -> tuple[bool, str]:
    """强杀恢复：清理视频尾部 + 用带偏移的 WAV 重建音轨，保证音画同长。"""
    video_tmp, dur_ms, why = remux_video_clean(ffmpeg, staging)
    if not video_tmp:
        return False, why
    try:
        ok, reason = mux_aligned_wav(
            ffmpeg, video_tmp, wav_path, lead_s, dur_ms / 1000.0, audio_codec)
        if not ok:
            return False, reason
        try:
            os.replace(video_tmp, str(staging))
        except OSError as exc:
            return False, repr(exc)
        ok2, reason2 = verify_product(ffmpeg, staging, require_audio=True)
        return (True, "") if ok2 else (False, reason2)
    finally:
        delete_safe(video_tmp)


def ensure_audio(ffmpeg: str, staging: str | Path, wav_path: str | Path,
                 audio_codec: str = "AAC", on_start=None):
    """确保 staging 带音轨；优先复用完整的 .mux 临时文件，否则用 WAV 重新合并。"""
    staging = str(staging or "")
    if not staging or not os.path.isfile(staging):
        return False, "临时视频不存在"
    info = probe(ffmpeg, staging)
    if info is not None and info[3]:
        return True, ""
    tmp = audio_mux_path(staging)
    if os.path.isfile(tmp):
        ok, _ = verify_product(ffmpeg, tmp, require_audio=True)
        if ok:
            try:
                os.replace(tmp, staging)
                return True, ""
            except OSError as exc:
                return False, repr(exc)
        delete_safe(tmp)
    ok, reason = mux_audio(ffmpeg, staging, wav_path, audio_codec, on_start=on_start)
    if not ok:
        return False, reason
    ok, reason = verify_product(ffmpeg, staging, require_audio=True)
    if not ok:
        return False, reason
    return True, ""


# ---------------- pending / staging 状态 ----------------
def pending_path() -> Path:
    return ensure_state_dir() / "pending-recordings.json"


def staging_state_path() -> Path:
    return ensure_state_dir() / "staging-recordings.json"


def read_pending() -> dict:
    return read_json(pending_path(), {})


def write_pending(m: dict):
    atomic_write_json(pending_path(), m)


def upsert_pending(entry: dict):
    out = entry.get("output")
    if not out:
        return
    m = read_pending()
    m[out] = entry
    write_pending(m)


def update_pending(output: str, **kw):
    m = read_pending()
    if output in m:
        m[output].update(kw)
        write_pending(m)


def remove_pending(output: str):
    m = read_pending()
    if output in m:
        del m[output]
        write_pending(m)


def register_staging(staging: str, output: str, video: str = ""):
    m = read_json(staging_state_path(), {})
    m[str(staging)] = {"output": output, "video": video, "ms": now_ms()}
    atomic_write_json(staging_state_path(), m)


def unregister_staging(staging: str):
    m = read_json(staging_state_path(), {})
    if str(staging) in m:
        del m[str(staging)]
        atomic_write_json(staging_state_path(), m)


def remember_output_dir(d: str | Path):
    m = read_json(ensure_state_dir() / "dirs.json", {"dirs": []})
    dirs = [x for x in m.get("dirs", []) if isinstance(x, str)]
    d = str(d)
    if d and d not in dirs:
        dirs.append(d)
        dirs = dirs[-20:]
        atomic_write_json(ensure_state_dir() / "dirs.json", {"dirs": dirs})


def known_dirs() -> list[str]:
    m = read_json(ensure_state_dir() / "dirs.json", {"dirs": []})
    return [x for x in m.get("dirs", []) if isinstance(x, str)]


# ---------------- 单实例 / 输出去重 ----------------
class SingleInstance:
    def __init__(self, path: Path):
        self.path = path
        self._fh = None

    def acquire(self) -> bool:
        try:
            ensure_state_dir()
            self._fh = open(self.path, "a+b")
            self._fh.seek(0)
            import msvcrt
            msvcrt.locking(self._fh.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            try:
                if self._fh:
                    self._fh.close()
            except Exception:
                pass
            self._fh = None
            return False

    def release(self):
        if self._fh is None:
            return
        try:
            import msvcrt
            self._fh.seek(0)
            msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
        except Exception:
            pass
        try:
            self._fh.close()
        except Exception:
            pass
        self._fh = None


def acquire_single_instance():
    inst = SingleInstance(ensure_state_dir() / "app.lock")
    return inst if inst.acquire() else None


def acquire_render_lock(output: str | Path):
    """光标版渲染互斥锁；进程被杀后由系统自动释放，文件可复用。"""
    key = hashlib.sha1(
        os.path.normcase(os.path.abspath(str(output))).encode("utf-8")
    ).hexdigest()[:16]
    inst = SingleInstance(ensure_state_dir() / f"render-lock-{key}.lock")
    return inst if inst.acquire() else None


def retreat_old_product(path: str | Path):
    """旧光标版退让为 `_旧成品_<ms>`，永不直接覆盖。"""
    p = Path(path)
    if not p.exists():
        return None
    dst = unique_path(lambda ms: old_product_path(p, ms))
    try:
        move_file(p, dst)
        return dst
    except OSError:
        return None


def claim_output(path: str | Path) -> Path:
    """同进程输出去重：重复/已存在的目标自动加时间戳后缀。"""
    p = Path(path)
    with _claims_lock:
        if str(p) in _claims or p.exists():
            p = unique_path(lambda ms: p.with_name(f"{p.stem}_{ms}{p.suffix}"))
        _claims.add(str(p))
        return p


def release_output(path: str | Path):
    with _claims_lock:
        _claims.discard(str(path))


def _pid_alive(pid: int) -> bool:
    if not pid:
        return False
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, int(pid))
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    except Exception:
        return False


def _pid_created_ms(pid: int) -> int:
    try:
        import ctypes
        import ctypes.wintypes as wt
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, int(pid))
        if not h:
            return 0
        ct, et, kt, ut = (wt.FILETIME() for _ in range(4))
        ok = k32.GetProcessTimes(h, ctypes.byref(ct), ctypes.byref(et),
                                 ctypes.byref(kt), ctypes.byref(ut))
        k32.CloseHandle(h)
        if not ok:
            return 0
        v = (ct.dwHighDateTime << 32) | ct.dwLowDateTime
        return int(v / 10000 - 11644473600000)  # 100ns since 1601 -> unix ms
    except Exception:
        return 0


def kill_orphan_ffmpeg(pid: int, started_ms: int = 0) -> bool:
    """上次崩溃后遗留的 ffmpeg 仍在往 .building 里写，恢复前先结束它。"""
    if not _pid_alive(pid):
        return False
    # 防 PID 复用误杀：只杀创建时间与录制开始时间接近的进程
    if started_ms:
        created = _pid_created_ms(pid)
        if created and abs(created - int(started_ms)) > 120_000:
            return False
    try:
        os.kill(int(pid), 9)
    except OSError:
        return False
    for _ in range(20):
        if not _pid_alive(pid):
            return True
        time.sleep(0.1)
    return not _pid_alive(pid)


# ---------------- fsync 守护线程 ----------------
class FsyncWatcher:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self.stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="fsync-watch", daemon=True)

    def start(self):
        self._thread.start()

    def halt(self):
        self.stop.set()

    def _run(self):
        last = 0
        while not self.stop.is_set():
            try:
                size = os.path.getsize(self.path)
                if size - last >= FSYNC_STEP_BYTES:
                    fsync_file(self.path)
                    last = size
                    log(f"fsync {self.path} at {size}")
            except OSError:
                pass
            self.stop.wait(1.0)


# ---------------- 收尾 / 抢救 / 提交 ----------------
def finalize_recording(ffmpeg: str, path: str | Path):
    """停止后 fsync；若能探测但解码头部失败，用 -c copy 重封一次。"""
    fsync_file(path)
    info = probe(ffmpeg, path)
    if info is None:
        return False
    if decode_head(ffmpeg, path, 0.5):
        return True
    src = str(path)
    container = _video_container(src)
    tmp = src + f".remux{now_ms()}" + (".webm" if container == "webm" else ".mp4")
    if container == "webm":
        out_args = ["-c", "copy", "-f", "webm", tmp]
    else:
        out_args = ["-c", "copy", "-movflags", "+faststart", "-f", "mp4", tmp]
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                            "-i", src, *out_args],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=300, creationflags=CREATE_NO_WINDOW)
        if r.returncode == 0 and os.path.isfile(tmp) and decode_head(ffmpeg, tmp, 0.5):
            os.replace(tmp, src)
            fsync_file(src)
            log("remux fixed " + src)
            return True
    except Exception:
        pass
    delete_safe(tmp)
    return False


def backup_existing_original(path: str | Path):
    p = Path(path)
    if not p.exists():
        return None
    dst = backup_path(p)
    if dst.exists():
        dst = unique_path(lambda ms: backup_alt_path(p, ms))
    try:
        move_file(p, dst)
        return dst
    except OSError:
        return None


def commit_staging(staging: str | Path, final_path: str | Path):
    """原子落盘：校验通过后 rename，目标已存在则先做 `_原始` 备份。"""
    staging, final_path = Path(staging), Path(final_path)
    if final_path.exists():
        backup_existing_original(final_path)
    move_file(staging, final_path)
    return final_path


def salvage_staging(ffmpeg: str, staging: str | Path, final_hint: str | Path):
    if not os.path.isfile(staging) or os.path.getsize(staging) < MIN_SALVAGE_BYTES:
        return None
    info = probe(ffmpeg, staging)
    if not info or info[0] < MIN_SALVAGE_DURATION_MS:
        return None
    if not decode_head(ffmpeg, staging, 0.5):
        return None
    dst = unique_path(lambda ms: salvage_video_path(final_hint, int(info[0] / 1000) + 1))
    try:
        move_file(staging, dst)
        return dst
    except OSError:
        return None


def isolate_verify_fail(staging: str | Path, final_path: str | Path):
    if not os.path.isfile(staging):
        return None
    dst = unique_path(lambda ms: verify_fail_path(final_path, ms))
    try:
        move_file(staging, dst)
        return dst
    except OSError:
        return None


# ---------------- 启动恢复 ----------------
def recover_on_launch(ffmpeg: str, session: str | None = None) -> dict:
    """扫描 pending + 已知输出目录，恢复/抢救上次异常中断的录制。"""
    report = {"recovered": [], "salvaged": [], "failed": [], "cleaned": 0}
    pending = read_pending()
    changed = False
    for output, entry in list(pending.items()):
        try:
            if str(Path(output)) in _claims:
                continue
            if session and entry.get("session") == session:
                continue
            staging = entry.get("staging") or str(staging_path(output))
            attempts = int(entry.get("attempts", 0))
            # 先结束上次遗留的录制/合并 ffmpeg，否则它会继续写 staging / .mux.*
            pid = int(entry.get("ffmpeg_pid", 0) or 0)
            if pid:
                kill_orphan_ffmpeg(pid, int(entry.get("started", 0) or 0))
                entry["ffmpeg_pid"] = 0
                pending[output] = entry
                changed = True
            mux_pid = int(entry.get("mux_pid", 0) or 0)
            if mux_pid:
                killed = kill_orphan_ffmpeg(mux_pid, int(entry.get("mux_started", 0) or 0))
                entry["mux_pid"] = 0
                pending[output] = entry
                changed = True
                if killed:
                    delete_safe(audio_mux_path(staging))
            wav = str(entry.get("wav_path") or (str(Path(output)) + ".wav"))
            audio_expected = bool(entry.get("audio_expected", False))
            audio_codec = str(entry.get("audio_codec", "AAC") or "AAC")

            if os.path.isfile(output) and os.path.getsize(output) >= MIN_SALVAGE_BYTES:
                info = probe(ffmpeg, output)
                if info and info[3]:
                    delete_safe(wav)
                pending.pop(output, None)
                changed = True
                unregister_staging(str(staging))
                report["cleaned"] += 1
                continue
            if os.path.isfile(staging):
                # 只有音频存在时，才允许把 staging 当完整成品提交；恢复优先用
                # 完整的 .mux.*，否则用 WAV 重新合并，避免出现"能播但没声音"。
                wav_repaired = False
                lead_raw = entry.get("audio_lead_s")
                if os.path.isfile(wav) and lead_raw is not None:
                    try:
                        repaired, why = repair_recovered_audio(
                            ffmpeg, staging, wav, float(lead_raw), audio_codec)
                        if repaired:
                            wav_repaired = True
                            log(f"recover audio aligned lead={float(lead_raw):.3f}s {output}")
                        else:
                            log(f"recover audio align failed {output}: {why}")
                    except Exception as exc:
                        log(f"recover audio align error {output}: {exc!r}")
                if (audio_expected or os.path.isfile(wav)) and not wav_repaired:
                    def _on_mux_start(new_pid, _out=output):
                        try:
                            update_pending(_out, mux_pid=int(new_pid), mux_started=now_ms())
                        except Exception:
                            pass

                    audio_ok, audio_reason = ensure_audio(
                        ffmpeg, staging, wav, audio_codec, on_start=_on_mux_start)
                    try:
                        update_pending(output, mux_pid=0)
                    except Exception:
                        pass
                    if not audio_ok:
                        log(f"recover audio fail {output}: {audio_reason}")
                        delete_safe(audio_mux_path(staging))
                        if attempts < MAX_ATTEMPTS:
                            entry["attempts"] = attempts + 1
                            pending[output] = entry
                            changed = True
                        continue
                finalize_recording(ffmpeg, staging)
                try:
                    sync_audio_to_video(ffmpeg, staging, audio_expected)
                except Exception:
                    pass
                ok, _ = verify_product(ffmpeg, staging, require_audio=audio_expected)
                if ok:
                    commit_staging(staging, output)
                    pending.pop(output, None)
                    changed = True
                    report["recovered"].append(output)
                    log(f"recovered {output}")
                    unregister_staging(str(staging))
                    release_output(output)
                    delete_safe(wav)
                    continue
                if attempts < MAX_ATTEMPTS:
                    entry["attempts"] = attempts + 1
                    pending[output] = entry
                    changed = True
                    continue
                dst = isolate_verify_fail(staging, output)
                if dst:
                    report["failed"].append(str(dst))
                pending.pop(output, None)
                changed = True
                unregister_staging(str(staging))
                release_output(output)
                continue
            # 没有 staging：如果成品像被截断，抢救
            if os.path.isfile(output) and os.path.getsize(output) >= MIN_SALVAGE_BYTES:
                info = probe(ffmpeg, output)
                if info and info[0] >= MIN_SALVAGE_DURATION_MS and not decode_head(ffmpeg, output, 0.5):
                    dst = unique_path(lambda ms: salvage_video_path(output, int(info[0] / 1000) + 1))
                    try:
                        move_file(output, dst)
                        report["salvaged"].append(str(dst))
                    except OSError:
                        pass
            pending.pop(output, None)
            unregister_staging(str(staging))
            changed = True
        except Exception as e:
            log(f"recover error {output}: {e!r}")
    if changed:
        write_pending(pending)

    # 扫描已知目录里的 .building 残留（没有 pending 记录的）
    tracked = {str(Path(e.get("staging", ""))) for e in pending.values() if e.get("staging")}
    for d in known_dirs():
        try:
            for name in os.listdir(d):
                p = os.path.join(d, name)
                if ".building." not in name or not os.path.isfile(p) or p in tracked:
                    continue
                # 正在录制/刚启动的 staging 不能抢救；太新的也先跳过
                if p in _active_stagings:
                    continue
                try:
                    if time.time() - os.path.getmtime(p) < 30:
                        continue
                except OSError:
                    continue
                hint = os.path.join(d, name.replace(".building.", "."))
                dst = salvage_staging(ffmpeg, p, hint)
                if dst:
                    report["salvaged"].append(str(dst))
                else:
                    delete_safe(p)
        except OSError:
            continue
    if report["recovered"] or report["salvaged"] or report["failed"]:
        log("recover report " + json.dumps(report, ensure_ascii=False))
    return report


# ---------------- 录制计划 ----------------
def plan_recording(output: str | Path, session: str | None = None,
                   work_dir: str | Path | None = None):
    """返回 (final, staging)：final 去重，staging 为 .building。

    指定 work_dir 时，staging 放进本次录制的临时文件夹；最终成片仍
    落在 output 所在目录。
    """
    final = claim_output(output)
    if work_dir:
        work = Path(work_dir)
        try:
            work.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        staging = work / f"{final.stem}.building{final.suffix}"
    else:
        work = Path("")
        staging = staging_path(final)
    _active_stagings.add(str(staging))
    register_staging(str(staging), str(final))
    upsert_pending({
        "output": str(final),
        "staging": str(staging),
        "work_dir": str(work) if work_dir else "",
        "started": now_ms(),
        "attempts": 0,
        "session": session or "",
        "ffmpeg_pid": 0,
    })
    return final, staging


def finish_recording(ffmpeg: str, final: str | Path, staging: str | Path,
                     require_audio: bool = False):
    """校验 + 原子提交；失败时把 staging 隔离并保留 pending 以便下次重试。"""
    final, staging = Path(final), Path(staging)
    _active_stagings.discard(str(staging))
    finalize_recording(ffmpeg, staging)
    try:
        sync_audio_to_video(ffmpeg, staging, require_audio)
    except Exception:
        pass
    ok, reason = verify_product(ffmpeg, staging, require_audio=require_audio)
    if ok:
        commit_staging(staging, final)
        remove_pending(str(final))
        unregister_staging(str(staging))
        release_output(final)
        return True, ""
    log(f"finish verify failed {staging}: {reason}")
    pending = read_pending()
    entry = pending.get(str(final)) or {"output": str(final)}
    attempts = int(entry.get("attempts", 0)) + 1
    entry.update({"staging": str(staging), "attempts": attempts})
    if attempts > MAX_ATTEMPTS:
        isolate_verify_fail(staging, final)
        remove_pending(str(final))
        unregister_staging(str(staging))
        release_output(final)
        return False, reason
    pending[str(final)] = entry
    write_pending(pending)
    return False, reason


def abandon_recording(output: str | Path, staging: str | Path):
    _active_stagings.discard(str(staging))
    remove_pending(str(output))
    unregister_staging(str(staging))
    release_output(output)
