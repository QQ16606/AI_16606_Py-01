# -*- coding: utf-8 -*-
# =============================================================================
# Al_16606 源码 — GPLv3 + 商业授权双许可（见 LICENSE 与 COMMERCIAL.md）
# Copyright (c) 2026 Al_16606 author. All rights reserved.
# 默认 GPL-3.0-or-later：允许商业使用与收费；对外分发衍生作品必须以 GPLv3
# 公开完整源码、禁止闭源。闭源商用须单独取得书面商业授权（见 COMMERCIAL.md）。
# SPDX-License-Identifier: GPL-3.0-or-later
# =============================================================================
"""ffmpeg discovery / hardware detection / recording process management."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from functools import lru_cache
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000

RES_LIST = [(0, 0, "原始"), (3840, 2160, "4K")]
FIXED_FPS = 90
FIXED_BITRATE_KBPS = 60_000
FPS_LIST = [FIXED_FPS]
PIX_FMTS = ["yuv420p", "yuv444p"]
AUDIO_CODECS = ["AAC"]
AUDIO_TYPES = ["外置麦", "内置麦", "立体声"]
CODECS = [
    ("H.264（NVENC 高速 · MP4）", "h264"),
]
CAPTURE_MODES = [
    ("自动（GPU 优先）", "auto"),
    ("DDA（桌面复制）", "dda"),
    ("WGC（图形捕获）", "wgc"),
]
CAPTURE_AUTO = "auto"
CAPTURE_DDA = "dda"
CAPTURE_WGC = "wgc"
CAPTURE_GDI = "gdi"
#: WGC 的采集帧率；输出时间轴仍为 90FPS，由 FFmpeg 用 wallclock 时间戳补齐。
WGC_INPUT_FPS = 60
CONTAINERS = [("MP4", "mp4"), ("WebM", "webm")]

def container_for_codec(codec: str) -> str:
    """视频编码固定为 H.264，容器固定为 MP4。"""
    return "mp4"


def auto_bitrate(w: int, h: int) -> int:
    # 90 FPS 固定 60 Mbps：兼顾画质与体积。
    return FIXED_BITRATE_KBPS


def normalize_fps(fps: int) -> int:
    # 界面不再提供帧率选项；旧设置（30/60/120/144/165/240/360）统一归一化为 90。
    return FIXED_FPS


def effective_fps(out_w: int, out_h: int, pix_fmt: str) -> int:
    """当前版本的两个互补组合都按 90 FPS 录制。"""
    return FIXED_FPS


@lru_cache(maxsize=1)
def has_hardware_gpu() -> bool:
    """是否能创建硬件 D3D11 设备；DDA/WGC 依赖 GPU，无 GPU 时才启用 gdigrab。"""
    try:
        import ctypes
        d3d11 = ctypes.WinDLL("d3d11")
        device = ctypes.c_void_p()
        hr = d3d11.D3D11CreateDevice(
            None, 1, None, 0, None, 0, 7,  # HARDWARE, SDK_VERSION=7
            ctypes.byref(device), None, None,
        )
        if int(hr) != 0 or not device.value:
            return False
        try:
            vtable_ptr = ctypes.cast(device, ctypes.POINTER(ctypes.c_void_p))[0]
            vtable = ctypes.cast(vtable_ptr, ctypes.POINTER(ctypes.c_void_p))
            release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])
            release(device)
        except Exception:
            pass
        return True
    except Exception:
        return False


def resolve_capture_backend(ffmpeg: str, requested: str = CAPTURE_AUTO) -> str:
    """Decide the capture backend.

    * no hardware GPU -> gdigrab fallback;
    * GPU present -> DDA by default (when ddagrab exists), WGC when selected
      or when DDA is unavailable in auto/dda mode.
    """
    requested = str(requested or CAPTURE_AUTO).lower()
    if not has_hardware_gpu():
        return CAPTURE_GDI
    if requested == CAPTURE_WGC:
        return CAPTURE_WGC
    if requested == CAPTURE_DDA:
        if has_ddagrab(ffmpeg):
            return CAPTURE_DDA
        raise RuntimeError("当前 ffmpeg 缺少 ddagrab（DDA），请改用 WGC 或自动模式")
    if has_ddagrab(ffmpeg):
        return CAPTURE_DDA
    return CAPTURE_WGC


def capture_backend_label(backend: str) -> str:
    return {
        CAPTURE_DDA: "DDA",
        CAPTURE_WGC: "WGC",
        CAPTURE_GDI: "GDI 兜底",
    }.get(backend, backend)


def video_codec_args(codec: str, hw: str = "software", bitrate_kbps: int = 0,
                     fps: int = FIXED_FPS, pix_fmt: str | None = None) -> list[str]:
    """Video encoder arguments (H.264 only)."""
    if codec != "h264":
        raise ValueError("视频编码固定为 H.264，已移除其它编码")
    # 断电版参数：libx264 ultrafast + CRF18
    gop = str(max(1, normalize_fps(fps) * 2))
    args = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-g", gop]
    if pix_fmt:
        args += ["-pix_fmt", pix_fmt]
    return args


def _bundle_dir() -> str:
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def resolve_ffmpeg() -> str:
    """ffmpeg search order: env override -> bundled -> exe dir -> source dir -> PATH."""
    for key in ("PROSTREAM_FFMPEG", "FFMPEG"):
        p = os.environ.get(key)
        if p and os.path.isfile(p):
            return os.path.abspath(p)
    candidates = []
    base = _bundle_dir()
    candidates.append(os.path.join(base, "ffmpeg.exe"))
    # 源码模式（未打包）时 ffmpeg 位于项目的 ffmpeg\ 子目录。
    candidates.append(os.path.join(base, "ffmpeg", "ffmpeg.exe"))
    # 冻结版：把内置 ffmpeg 复制到稳定目录再运行。
    # 直接跑 _MEI 里的 ffmpeg 会锁住临时目录，退出时 PyInstaller 删不掉，
    # 就会弹 "Failed to remove temporary directory"。
    bundled = os.path.join(base, "ffmpeg.exe")
    if getattr(sys, "frozen", False) and os.path.isfile(bundled):
        try:
            stable_dir = os.path.join(
                os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or base,
                "FlawlessScreenCapture")
            os.makedirs(stable_dir, exist_ok=True)
            stable = os.path.join(stable_dir, "ffmpeg.exe")
            if not os.path.isfile(stable) or os.path.getsize(stable) != os.path.getsize(bundled):
                shutil.copy2(bundled, stable)
            if os.path.isfile(stable):
                return os.path.abspath(stable)
        except OSError:
            pass
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(os.path.dirname(sys.executable), "ffmpeg.exe"))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffmpeg.exe"))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffmpeg", "ffmpeg.exe"))
    candidates.append(os.path.join(os.getcwd(), "ffmpeg.exe"))
    candidates.append(os.path.join(os.getcwd(), "ffmpeg", "ffmpeg.exe"))
    for p in candidates:
        if p and os.path.isfile(p):
            return os.path.abspath(p)
    return "ffmpeg"


def _run_quiet(args, timeout=10) -> subprocess.CompletedProcess:
    return subprocess.run(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )


@lru_cache(maxsize=4)
def ffmpeg_version(ffmpeg: str) -> str:
    try:
        r = _run_quiet([ffmpeg, "-hide_banner", "-version"], timeout=8)
        text = (r.stdout or b"").decode("utf-8", "ignore").splitlines()
        if text:
            line = text[0].strip()
            # "ffmpeg version 9.1-essentials_build-www.gyan.dev Copyright ..."
            parts = line.split()
            if len(parts) >= 3 and parts[0].lower() == "ffmpeg" and parts[1] == "version":
                return " ".join(parts[0:3])
            return line[:80]
    except Exception:
        pass
    return ""


@lru_cache(maxsize=4)
def detect_h264_hw(ffmpeg: str) -> str:
    """Actually encode one frame with each hw encoder; return nvenc/amf/qsv/software."""
    for name in ("nvenc", "amf", "qsv"):
        encoder = {"nvenc": "h264_nvenc", "amf": "h264_amf", "qsv": "h264_qsv"}[name]
        try:
            r = _run_quiet(
                [
                    ffmpeg, "-hide_banner", "-v", "error", "-f", "lavfi",
                    "-i", "color=black:s=256x256:d=0.04", "-frames:v", "1",
                    "-c:v", encoder, "-f", "null", "-",
                ],
                timeout=12,
            )
            if r.returncode == 0:
                return name
        except Exception:
            continue
    return "software"


@lru_cache(maxsize=4)
def has_ddagrab(ffmpeg: str) -> bool:
    """桌面复制（Desktop Duplication）采集是否可用，用于高帧率模式。"""
    try:
        r = _run_quiet([ffmpeg, "-hide_banner", "-filters"], timeout=8)
        text = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "ignore")
        return "ddagrab" in text
    except Exception:
        return False


def hw_label(hw: str) -> str:
    return {
        "nvenc": "NVIDIA (NVENC)",
        "amf": "AMD (AMF)",
        "qsv": "Intel (QSV)",
        "software": "软编 (x264)",
    }.get(hw, hw)


def list_video_devices(ffmpeg: str):
    """Enumerate DirectShow video devices (for the camera toggle)."""
    try:
        r = _run_quiet([ffmpeg, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"], timeout=12)
        text = (r.stderr or b"").decode("utf-8", "ignore")
    except Exception:
        return []
    devices = []
    for line in text.splitlines():
        if "(video)" not in line or '"' not in line:
            continue
        name = line.split('"')[1].strip()
        if name and name not in devices:
            devices.append(name)
    return devices


class Recorder:
    """Spawns one ffmpeg: DDA/WGC 采集；无 GPU 时 gdigrab 兜底。"""

    def __init__(self, ffmpeg: str, hw: str = "software",
                 capture_mode: str = CAPTURE_AUTO):
        self.ffmpeg = ffmpeg
        self.hw = hw
        self.capture_mode = (
            capture_mode if capture_mode in (CAPTURE_AUTO, CAPTURE_DDA, CAPTURE_WGC)
            else CAPTURE_AUTO
        )
        self.capture_backend = ""
        self.proc: subprocess.Popen | None = None
        self.out_path: str = ""
        self.log: deque[str] = deque(maxlen=400)
        self._reader: threading.Thread | None = None
        self.started_at = 0.0
        self.first_frame_at = 0.0
        # 视频输入首帧的绝对时刻（wallclock）及其单调时钟换算值；
        # 音频以它作为 0 点，与 V01/光速一样按真实时间轴对齐。
        self.video_origin_epoch = 0.0
        self.video_origin_at = 0.0
        self._wall_mono_offset = 0.0
        self._in_video_input = False
        # WGC capture state
        self._wgc_capture = None
        self._wgc_control = None
        self._wgc_pump: threading.Thread | None = None
        self._wgc_stop: threading.Event | None = None
        self._wgc_frame_event: threading.Event | None = None
        self._wgc_lock: threading.Lock | None = None
        self._wgc_latest = None
        self._wgc_last_copy = 0.0
        self._wgc_input_w = 0
        self._wgc_input_h = 0
        self._wgc_monitor_index = 1
        self._wgc_closed = False
        self._wgc_copy_error = ""

    # ---- command ----
    def build_args(
        self,
        *,
        rect: tuple[int, int, int, int],
        out_w: int,
        out_h: int,
        fps: int,
        bitrate_kbps: int,
        codec: str,
        container: str,
        audio_port: int | None,
        out_path: str,
        pix_fmt: str = "yuv420p",
        audio_codec: str = "AAC",
        audio_filters: str = "",
        screen_index: int = 0,
    ) -> list[str]:
        x, y, w, h = rect
        fps = normalize_fps(fps)
        if not out_w or not out_h:
            out_w, out_h = w, h
        if not bitrate_kbps or int(bitrate_kbps) <= 0:
            bitrate_kbps = auto_bitrate(out_w, out_h)
        bitrate_kbps = int(bitrate_kbps)
        # 视频编码固定为 H.264，容器固定为 MP4；外部旧参数也不能切回其它编码。
        codec = "h264"
        container = "mp4"
        # MP4 音频固定 AAC，与 V01/光速一致，避免 MP4+Opus 等兼容性问题。
        audio_codec = "AAC"

        if pix_fmt not in ("yuv420p", "yuv444p"):
            pix_fmt = "yuv420p"
        self.capture_backend = resolve_capture_backend(self.ffmpeg, self.capture_mode)
        backend = self.capture_backend
        target_w, target_h = int(out_w), int(out_h)
        target_fps = effective_fps(target_w, target_h, pix_fmt)
        nvenc_h264 = (
            backend in (CAPTURE_DDA, CAPTURE_WGC)
            and codec == "h264"
            and container == "mp4"
            and self.hw == "nvenc"
        )
        scale_flags = "fast_bilinear" if nvenc_h264 else "bicubic"
        args = [self.ffmpeg, "-hide_banner", "-loglevel", "info", "-y",
                "-stats_period", "0.1"]

        if backend == CAPTURE_GDI:
            # 仅在无 GPU 时使用 gdigrab 兜底。FFmpeg 9.1 下不能把
            # -thread_queue_size 放在输入前（它现在是输出/muxer 选项）。
            args += ["-use_wallclock_as_timestamps", "1",
                     "-f", "gdigrab", "-framerate", str(fps)]
            args += ["-offset_x", str(int(x)), "-offset_y", str(int(y)),
                     "-video_size", f"{int(w)}x{int(h)}"]
            args += ["-i", "desktop"]
            if audio_port:
                args += ["-f", "s16le", "-ar", "48000", "-ac", "2",
                         "-i", f"tcp://127.0.0.1:{audio_port}"]
            args += video_codec_args(codec, "software", bitrate_kbps, fps, pix_fmt=pix_fmt)
            if target_w != int(w) or target_h != int(h):
                args += ["-vf", f"scale={target_w}:{target_h}"]
        else:
            out_fmt = "nv12" if (nvenc_h264 and pix_fmt == "yuv420p") else pix_fmt
            vf = None
            if backend == CAPTURE_DDA:
                if not has_ddagrab(self.ffmpeg):
                    raise RuntimeError("当前 ffmpeg 缺少 ddagrab（DDA）")
                if target_w != int(w) or target_h != int(h):
                    vf = (f"hwdownload,format=bgra,"
                          f"scale={target_w}:{target_h}:flags={scale_flags},"
                          f"format={out_fmt}")
                else:
                    vf = f"hwdownload,format=bgra,format={out_fmt}"
                args += [
                    "-use_wallclock_as_timestamps", "1",
                    "-f", "lavfi",
                    "-i", f"ddagrab=output_idx={max(0, int(screen_index))}:framerate={target_fps}",
                ]
            else:
                # WGC：windows-capture 输出 BGRA 帧，经 stdin 送给 FFmpeg。
                # 以 60Hz 采样，并用 wallclock 时间戳让 90FPS 输出时长对齐真实时间。
                self._wgc_monitor_index = max(1, int(screen_index) + 1)
                self._wgc_input_w = int(w)
                self._wgc_input_h = int(h)
                vf = (
                    f"scale={target_w}:{target_h}:flags={scale_flags}:"
                    f"in_color_matrix=bt709:out_color_matrix=bt709:"
                    f"in_range=pc:out_range=tv,format={out_fmt},"
                    f"setparams=color_primaries=bt709:color_trc=bt709:"
                    f"colorspace=bt709:range=tv"
                )
                args += [
                    "-f", "rawvideo", "-pix_fmt", "bgra",
                    "-s", f"{int(w)}x{int(h)}", "-framerate", str(WGC_INPUT_FPS),
                    "-use_wallclock_as_timestamps", "1", "-i", "pipe:0",
                ]
            if audio_port:
                args += ["-f", "s16le", "-ar", "48000", "-ac", "2",
                         "-i", f"tcp://127.0.0.1:{audio_port}"]
            args += ["-vf", vf]
            if nvenc_h264:
                args += [
                    "-c:v", "h264_nvenc",
                    "-preset", "p1",
                    "-tune", "ll",
                    "-rc", "vbr",
                    "-b:v", f"{bitrate_kbps}k",
                    "-maxrate", f"{bitrate_kbps}k",
                    "-bufsize", f"{bitrate_kbps * 2}k",
                    # 分片 MP4 依赖关键帧；GOP 与光速版一致为 2 秒，
                    # 这样录制中/强杀后已经有可播分片。
                    "-g", str(max(1, target_fps * 2)),
                    "-bf", "0",
                ]
            else:
                args += video_codec_args(codec, "software", bitrate_kbps, fps,
                                         pix_fmt=pix_fmt)
        # ---- audio mapping / codec ----
        if audio_port:
            args += ["-map", "0:v", "-map", "1:a"]
            if audio_codec == "MP3":
                args += ["-c:a", "libmp3lame", "-b:a", "256k"]
            elif audio_codec == "Opus":
                args += ["-c:a", "libopus", "-b:a", "192k", "-strict", "-2"]
            else:
                args += ["-c:a", "aac", "-b:a", "192k"]
            if audio_filters:
                args += ["-af", audio_filters]
        else:
            args += ["-map", "0:v:0"]
        # 所有编码统一锁定 90 FPS（WGC 输入用 wallclock 时间戳，由 FFmpeg 补帧）。
        args += ["-fps_mode", "cfr", "-r", str(target_fps)]
        # ---- container ----
        if container == "webm":
            args += ["-f", "webm", "-cluster_time_limit", "1000"]
        else:
            args += ["-movflags", "+frag_keyframe+empty_moov+default_base_moof", "-f", "mp4"]
        args.append(out_path)
        return args

    # ---- start / stop ----
    def start(self, args: list[str], out_path: str) -> tuple[bool, str]:
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        self.out_path = out_path
        self.video_origin_epoch = 0.0
        self.video_origin_at = 0.0
        self._in_video_input = False
        self._wall_mono_offset = time.monotonic() - time.time()
        try:
            self.proc = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception as e:
            return False, str(e)
        self.started_at = time.monotonic()
        self.log.clear()
        self._reader = threading.Thread(target=self._drain, name="ffmpeg-log", daemon=True)
        self._reader.start()
        if self.capture_backend == CAPTURE_WGC:
            ok, err = self._start_wgc()
            if not ok:
                self._stop_wgc()
                self._kill_ffmpeg()
                return False, err
        return True, ""

    # ---- WGC capture backend ----
    def _start_wgc(self) -> tuple[bool, str]:
        try:
            import numpy as _np
            from windows_capture import WindowsCapture
        except Exception as e:
            return False, f"WGC 组件不可用：{e}"

        self._wgc_stop = threading.Event()
        self._wgc_frame_event = threading.Event()
        self._wgc_lock = threading.Lock()
        self._wgc_latest = None
        self._wgc_last_copy = 0.0
        self._wgc_closed = False
        self._wgc_copy_error = ""
        stop_event = self._wgc_stop
        frame_event = self._wgc_frame_event
        lock = self._wgc_lock
        expected_w = self._wgc_input_w
        expected_h = self._wgc_input_h
        min_interval = 1.0 / (WGC_INPUT_FPS * 1.25)

        def fail(message: str):
            self._wgc_copy_error = message
            self._wgc_closed = True
            stop_event.set()
            frame_event.set()

        def on_frame_arrived(frame, capture_control):
            if stop_event.is_set() or self._wgc_closed:
                try:
                    capture_control.stop()
                except Exception:
                    pass
                return
            now = time.perf_counter()
            if now - self._wgc_last_copy < min_interval:
                return
            try:
                arr = _np.ascontiguousarray(frame.frame_buffer)
            except Exception as e:
                fail(f"读取 WGC 帧失败：{e}")
                try:
                    capture_control.stop()
                except Exception:
                    pass
                return
            if (arr.ndim != 3 or arr.shape[0] != expected_h
                    or arr.shape[1] != expected_w or arr.shape[2] != 4):
                fail(f"WGC 帧尺寸异常 {arr.shape[1]}x{arr.shape[0]}，"
                     f"期望 {expected_w}x{expected_h}")
                try:
                    capture_control.stop()
                except Exception:
                    pass
                return
            self._wgc_last_copy = now
            with lock:
                self._wgc_latest = arr
            frame_event.set()

        def on_closed():
            self._wgc_closed = True
            frame_event.set()
            if not stop_event.is_set():
                stop_event.set()

        cap = None
        control = None
        last_err = None
        for attempt in (0, 1):
            try:
                if attempt == 0:
                    cap = WindowsCapture(cursor_capture=True, draw_border=False,
                                         monitor_index=self._wgc_monitor_index)
                else:
                    # 旧版 Windows 可能不支持显式 cursor/border 设置。
                    cap = WindowsCapture(cursor_capture=None, draw_border=None,
                                         monitor_index=self._wgc_monitor_index)
                cap.event(on_frame_arrived)
                cap.event(on_closed)
                control = cap.start_free_threaded()
                break
            except Exception as e:
                last_err = e
                cap = None
                control = None
        if control is None:
            self._wgc_closed = True
            stop_event.set()
            return False, f"WGC 启动失败：{last_err}"

        self._wgc_capture = cap
        self._wgc_control = control
        self._wgc_pump = threading.Thread(
            target=self._wgc_pump_loop, name="wgc-frame-pump", daemon=True,
        )
        self._wgc_pump.start()
        return True, ""

    def _wgc_pump_loop(self):
        """Push the latest WGC frame at 60Hz into FFmpeg's stdin."""
        stop_event = self._wgc_stop
        frame_event = self._wgc_frame_event
        lock = self._wgc_lock
        proc = self.proc
        if proc is None or proc.stdin is None or stop_event is None or frame_event is None:
            return
        timer_ok = False
        ctypes = None
        try:
            import ctypes as _ctypes
            ctypes = _ctypes
            ctypes.windll.winmm.timeBeginPeriod(1)
            timer_ok = True
        except Exception:
            pass
        interval = 1.0 / WGC_INPUT_FPS
        next_t = time.perf_counter()
        try:
            while not stop_event.is_set():
                if not frame_event.wait(0.1):
                    if self._wgc_closed:
                        break
                    continue
                if stop_event.is_set():
                    break
                with lock:
                    arr = self._wgc_latest
                if arr is None:
                    if self._wgc_closed:
                        break
                    stop_event.wait(0.002)
                    continue
                now = time.perf_counter()
                while now < next_t and not stop_event.is_set():
                    time.sleep(min(max(next_t - now, 0.0005), 0.005))
                    now = time.perf_counter()
                if stop_event.is_set():
                    break
                try:
                    proc.stdin.write(arr)
                except (BrokenPipeError, ValueError, OSError):
                    break
                next_t += interval
                if time.perf_counter() - next_t > 0.5:
                    next_t = time.perf_counter()
        finally:
            if timer_ok and ctypes is not None:
                try:
                    ctypes.windll.winmm.timeEndPeriod(1)
                except Exception:
                    pass
            self._close_ffmpeg_stdin()

    def _stop_wgc(self, audio_stop=None):
        if self._wgc_stop is not None:
            self._wgc_stop.set()
        control = self._wgc_control
        self._wgc_control = None
        if control is not None:
            try:
                control.stop()
            except Exception:
                pass
            try:
                control.wait()
            except Exception:
                pass
        self._close_ffmpeg_stdin()
        if audio_stop is not None:
            try:
                audio_stop()
            except Exception:
                pass
        pump = self._wgc_pump
        self._wgc_pump = None
        if pump is not None:
            try:
                pump.join(timeout=3.0)
            except Exception:
                pass
        self._wgc_capture = None

    def _close_ffmpeg_stdin(self):
        proc = self.proc
        try:
            if proc is not None and proc.stdin is not None and not proc.stdin.closed:
                proc.stdin.close()
        except Exception:
            pass

    def _kill_ffmpeg(self):
        proc = self.proc
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.kill()
        except Exception:
            pass
        try:
            proc.wait(timeout=3)
        except Exception:
            pass
        self.proc = None

    def _drain(self):
        proc = self.proc
        if proc is None or proc.stderr is None:
            return
        def handle(line: str):
            line = line.rstrip()
            if not line:
                return
            if not self.first_frame_at and line.lstrip().startswith("frame="):
                self.first_frame_at = time.monotonic()
            if line.startswith("Input #0,"):
                self._in_video_input = True
            elif line.startswith("Input #"):
                self._in_video_input = False
            if (self._in_video_input and not self.video_origin_epoch
                    and "Duration:" in line and "start:" in line):
                m_start = re.search(r"start:\s*([0-9]+(?:\.[0-9]+)?)", line)
                if m_start:
                    try:
                        epoch = float(m_start.group(1))
                        if epoch > 1_000_000_000.0:
                            self.video_origin_epoch = epoch
                            self.video_origin_at = epoch + self._wall_mono_offset
                    except ValueError:
                        pass
            self.log.append(line)

        buf = ""
        try:
            while True:
                read = getattr(proc.stderr, "read1", proc.stderr.read)
                chunk = read(4096)
                if not chunk:
                    break
                buf += chunk.decode("utf-8", "ignore")
                parts = re.split(r"[\r\n]+", buf)
                buf = parts.pop()
                for line in parts:
                    handle(line)
            if buf:
                handle(buf)
        except Exception:
            pass

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def elapsed(self) -> float:
        return time.monotonic() - self.started_at if self.started_at else 0.0

    def stop(self, timeout: float = 15.0,
             audio_stop=None) -> tuple[int | None, str]:
        proc = self.proc
        if proc is None:
            if audio_stop is not None:
                try:
                    audio_stop()
                except Exception:
                    pass
            return None, ""
        if self.capture_backend == CAPTURE_WGC:
            self._stop_wgc(audio_stop=audio_stop)
            timeout = max(timeout, 30.0)
        else:
            try:
                if proc.poll() is None and proc.stdin is not None:
                    proc.stdin.write(b"q")
                    proc.stdin.flush()
            except Exception:
                pass
            # 与视频停止信号同一时刻收音频，避免音频提前几十到上百毫秒结束。
            if audio_stop is not None:
                try:
                    audio_stop()
                except Exception:
                    pass
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=3)
                except Exception:
                    pass
        code = proc.returncode
        self.proc = None
        return code, self.tail(20)

    def tail(self, n: int = 20) -> str:
        return "\n".join(list(self.log)[-n:])


class WebcamRecorder:
    """Optional webcam recording (the camera button), mirrors ProStream-Rust webcam.rs."""

    def __init__(self, ffmpeg: str):
        self.ffmpeg = ffmpeg
        self.proc: subprocess.Popen | None = None
        self.out_path = ""

    def start(self, device: str, out_path: str) -> tuple[bool, str]:
        args = [
            self.ffmpeg, "-hide_banner", "-loglevel", "warning", "-y",
            "-f", "dshow", "-i", f"video={device}",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            out_path,
        ]
        try:
            self.proc = subprocess.Popen(
                args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW,
            )
        except Exception as e:
            return False, str(e)
        self.out_path = out_path
        return True, ""

    def stop(self, timeout: float = 6.0):
        proc = self.proc
        self.proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None and proc.stdin is not None:
                proc.stdin.write(b"q")
                proc.stdin.flush()
        except Exception:
            pass
        try:
            proc.wait(timeout=timeout)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
