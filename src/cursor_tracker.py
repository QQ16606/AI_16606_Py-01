# -*- coding: utf-8 -*-
# =============================================================================
# Al_16606 源码 — GPLv3 + 商业授权双许可（见 LICENSE 与 COMMERCIAL.md）
# Copyright (c) 2026 Al_16606 author. All rights reserved.
# 默认 GPL-3.0-or-later：允许商业使用与收费；对外分发衍生作品必须以 GPLv3
# 公开完整源码、禁止闭源。闭源商用须单独取得书面商业授权（见 COMMERCIAL.md）。
# SPDX-License-Identifier: GPL-3.0-or-later
# =============================================================================
"""指针/按键采样（移植 ProStream-Rust cursor.rs 的 Mark 热键规则）。

独立线程 20ms 轮询 GetCursorPos + GetAsyncKeyState；当前只保留 `~` 热键：
按下 ~ 立即记录一个原版 Mark 镜头。鼠标单击/双击/长按、右键、中键、拖动和
静止画面自动取景全部不再触发运镜。每个镜头立即 append+flush 到轨迹文件。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import threading
import time

POLL_MS = 20
PRE_HOLD_MS = 350.0
DRAG_CANCEL_RADIUS = 0.04
TAP_MAX_HOLD_MS = 450.0
TAP_PAIR_GAP_MS = 450.0
TAP_PAIR_RADIUS = 0.055
BUTTON_DEBOUNCE_MS = 200.0
MARK_DEBOUNCE_MS = 200.0
MIN_HOLD_MS = 600.0
HOLD_TAP = 1150.0
HOLD_DOUBLE = 1600.0
HOLD_PRESS = 900.0
HOLD_SECONDARY = 1000.0
HOLD_MIDDLE = 1000.0
HOLD_MARK = 1100.0
SCORE_TAP = 1.0
SCORE_DOUBLE = 1.7
SCORE_PRESS = 0.55
SCORE_SECONDARY = 0.85
SCORE_MIDDLE = 0.75
SCORE_MARK = 1.1

# ---- 静止画面自动取景（与 运镜\源码\src\analysis.rs / config.rs 一致） ----
EXIT_MS = 750.0
GRID_MS = 40.0
SMOOTHING = 0.4
SETTLE_TICKS = 3
STILL_ENTER_SPEED = 0.06
STILL_EXIT_SPEED = 0.18
QUIET_MIN_MS = 500.0
QUIET_MAX_MS = 3000.0
QUIET_MIN_SCORE = 0.55
QUIET_MAX_SCORE = 1.0
QUIET_HOLD_FACTOR = 0.8
QUIET_HOLD_MIN_MS = 850.0
QUIET_HOLD_MAX_MS = 1800.0
MOTION_GW = 64
MOTION_GH = 36

VK_LBUTTON = 0x01
VK_RBUTTON = 0x02
VK_MBUTTON = 0x04
VK_TILDE = 0xC0

_user32 = ctypes.windll.user32
_user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
_user32.GetCursorPos.restype = ctypes.c_int


def _key_down(vk: int) -> bool:
    return bool(_user32.GetAsyncKeyState(vk) & 0x8000)


def _dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32),
        ("biHeight", ctypes.c_int32), ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
        ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("bmiHeader", _BitmapInfoHeader), ("bmiColors", ctypes.c_uint32 * 3)]


class _ScreenSampler:
    """64x36 低分辨率桌面采样（GDI StretchBlt），用于静止场判定。"""

    def __init__(self):
        self.ok = False
        self._u = None
        self._g = None
        self._sd = None
        self._md = None
        self._bmp = None
        self._bi = None
        self._buf = None
        try:
            u = ctypes.WinDLL("user32", use_last_error=True)
            g = ctypes.WinDLL("gdi32", use_last_error=True)
            u.GetDC.argtypes = [ctypes.c_void_p]
            u.GetDC.restype = ctypes.c_void_p
            u.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            u.ReleaseDC.restype = ctypes.c_int
            g.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
            g.CreateCompatibleDC.restype = ctypes.c_void_p
            g.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
            g.CreateCompatibleBitmap.restype = ctypes.c_void_p
            g.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            g.SelectObject.restype = ctypes.c_void_p
            g.SetStretchBltMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
            g.SetStretchBltMode.restype = ctypes.c_int
            g.StretchBlt.argtypes = [
                ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                ctypes.c_uint32,
            ]
            g.StretchBlt.restype = ctypes.c_int
            g.GetDIBits.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32,
            ]
            g.GetDIBits.restype = ctypes.c_int
            g.DeleteObject.argtypes = [ctypes.c_void_p]
            g.DeleteObject.restype = ctypes.c_int
            g.DeleteDC.argtypes = [ctypes.c_void_p]
            g.DeleteDC.restype = ctypes.c_int
            self._u, self._g = u, g
            self._sd = u.GetDC(None)
            if not self._sd:
                raise OSError("GetDC failed")
            self._md = g.CreateCompatibleDC(self._sd)
            if not self._md:
                raise OSError("CreateCompatibleDC failed")
            self._bmp = g.CreateCompatibleBitmap(self._sd, MOTION_GW, MOTION_GH)
            if not self._bmp:
                raise OSError("CreateCompatibleBitmap failed")
            g.SetStretchBltMode(self._md, 3)  # COLORONCOLOR
            bi = _BitmapInfo()
            bi.bmiHeader.biSize = ctypes.sizeof(_BitmapInfoHeader)
            bi.bmiHeader.biWidth = MOTION_GW
            bi.bmiHeader.biHeight = -MOTION_GH  # 负值 = 自上而下
            bi.bmiHeader.biPlanes = 1
            bi.bmiHeader.biBitCount = 32
            bi.bmiHeader.biCompression = 0
            self._bi = bi
            self._buf = (ctypes.c_ubyte * (MOTION_GW * MOTION_GH * 4))()
            self.ok = True
        except Exception:
            self.ok = False
            self.close()

    def grab(self, left, top, width, height):
        if not self.ok:
            return None
        try:
            old = self._g.SelectObject(self._md, self._bmp)
            try:
                ok = self._g.StretchBlt(
                    self._md, 0, 0, MOTION_GW, MOTION_GH, self._sd,
                    int(left), int(top), int(width), int(height), 0x00CC0020,
                )
            finally:
                self._g.SelectObject(self._md, old)
            if not ok:
                return None
            lines = self._g.GetDIBits(
                self._md, self._bmp, 0, MOTION_GH, self._buf,
                ctypes.byref(self._bi), 0,
            )
            if lines != MOTION_GH:
                return None
            raw = bytes(self._buf)
            gray = bytearray(MOTION_GW * MOTION_GH)
            for i in range(MOTION_GW * MOTION_GH):
                j = i * 4
                gray[i] = (raw[j] * 29 + raw[j + 1] * 150 + raw[j + 2] * 77) >> 8
            return gray
        except Exception:
            return None

    def close(self):
        try:
            if self._g is not None:
                if self._bmp is not None:
                    try:
                        self._g.DeleteObject(self._bmp)
                    except Exception:
                        pass
                if self._md is not None:
                    try:
                        self._g.DeleteDC(self._md)
                    except Exception:
                        pass
            if self._u is not None and self._sd is not None:
                try:
                    self._u.ReleaseDC(None, self._sd)
                except Exception:
                    pass
        finally:
            self._sd = self._md = self._bmp = self._bi = self._buf = None
            self.ok = False


class MotionAnalyzer:
    """静止场检测：40ms 网格降采样帧差 + EMA 滞回，静止 500ms 后产生 quiet 镜头。"""

    def __init__(self):
        self.prev = None
        self.ema = 0.0
        self.still_run = 0
        self.still = False
        self.still_start = 0.0
        self.last_t = float("-inf")
        self.sum_x = 0.0
        self.sum_y = 0.0
        self.samples = 0
        self.quiet_at = None
        self.primed = False

    def feed(self, gray, t_ms: float, cursor):
        """返回本次产生的 quiet 镜头 (t, pre, post, aim, score, cls) 列表。"""
        out = []
        if t_ms - self.last_t < GRID_MS:
            return out
        self.last_t = t_ms
        if not self.primed:
            self.prev = bytes(gray)
            self.primed = True
            return out
        cur = bytes(gray)
        prev = self.prev
        self.prev = cur
        diff = 0
        for a, b in zip(cur, prev):
            diff += a - b if a >= b else b - a
        speed = diff / float(MOTION_GW * MOTION_GH * 255)
        self.ema = SMOOTHING * speed + (1.0 - SMOOTHING) * self.ema
        if self.ema <= STILL_ENTER_SPEED:
            self.still_run += 1
        else:
            self.still_run = 0
        if not self.still:
            if self.still_run >= SETTLE_TICKS:
                self.still = True
                self.still_start = max(0.0, t_ms - SETTLE_TICKS * GRID_MS)
                self.sum_x = 0.0
                self.sum_y = 0.0
                self.samples = 0
                self.quiet_at = None
            return out
        # 仍然静止：累积指针采样，作为静止场的取景中心
        self.sum_x += float(cursor[0])
        self.sum_y += float(cursor[1])
        self.samples += 1
        if self.ema >= STILL_EXIT_SPEED:
            self.still = False
            self.quiet_at = None
            return out
        length = t_ms - self.still_start
        if length < QUIET_MIN_MS:
            return out
        if self.quiet_at is not None and t_ms > self.quiet_at + QUIET_MAX_MS + EXIT_MS:
            self.quiet_at = None
        if self.samples > 0:
            aim = (self.sum_x / self.samples, self.sum_y / self.samples)
        else:
            aim = (float(cursor[0]), float(cursor[1]))
        if self.quiet_at is None:
            hold = min(max(float(length) * QUIET_HOLD_FACTOR, QUIET_HOLD_MIN_MS),
                       QUIET_HOLD_MAX_MS)
            hold = float(int(hold + 0.5))
            ratio = min(1.0, max(0.0, (length - QUIET_MIN_MS) /
                                 (QUIET_MAX_MS - QUIET_MIN_MS)))
            score = QUIET_MIN_SCORE + (QUIET_MAX_SCORE - QUIET_MIN_SCORE) * ratio
            out.append((t_ms, hold * 0.5, hold * 0.5, aim, score, "quiet"))
            self.quiet_at = t_ms
        return out


class ScreenRect:
    __slots__ = ("left", "top", "width", "height")

    def __init__(self, left: float, top: float, width: float, height: float):
        self.left = float(left)
        self.top = float(top)
        self.width = max(1.0, float(width))
        self.height = max(1.0, float(height))

    def norm(self, x: int, y: int):
        nx = (x - self.left) / self.width
        ny = (y - self.top) / self.height
        return (min(1.0, max(0.0, nx)), min(1.0, max(0.0, ny)))


class CursorTracker:
    """光标采样 + 镜头事件封装；trace_path 每产生一个镜头就落盘。"""

    def __init__(self, rect: ScreenRect, trace_path: str, w_zoom: bool = True,
                 quiet: bool = False):
        self.rect = rect
        self.trace_path = trace_path
        self.w_zoom = bool(w_zoom)
        self.quiet = bool(quiet)
        self.shots: list[dict] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._motion_thread: threading.Thread | None = None
        self._sampler: _ScreenSampler | None = None
        self._motion: MotionAnalyzer | None = None
        self._lock = threading.Lock()
        self._cursor_pos = (0.5, 0.5)
        self._fh = None
        self._t0 = 0.0
        self.started_at = 0.0

    def start(self):
        try:
            if self.trace_path:
                os.makedirs(os.path.dirname(self.trace_path) or ".", exist_ok=True)
                self._fh = open(self.trace_path, "w", encoding="utf-8")
        except OSError:
            self._fh = None
        self.started_at = time.monotonic()
        self._t0 = self.started_at
        self._thread = threading.Thread(target=self._run, name="cursor-tracker", daemon=True)
        self._thread.start()
        if self.quiet:
            self._sampler = _ScreenSampler()
            if self._sampler.ok:
                self._motion = MotionAnalyzer()
                self._motion_thread = threading.Thread(
                    target=self._motion_run, name="cursor-motion", daemon=True)
                self._motion_thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None
        if self._motion_thread is not None:
            self._motion_thread.join(timeout=2.0)
            self._motion_thread = None
        if self._sampler is not None:
            self._sampler.close()
            self._sampler = None
        try:
            if self._fh is not None:
                self._fh.close()
        except OSError:
            pass
        self._fh = None

    @property
    def alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # ---- trace ----
    def _push(self, t: float, aim, post: float, score: float, cls: str,
              pre: float = PRE_HOLD_MS):
        shot = {"t": round(t, 1), "pre": round(pre, 1), "post": round(post, 1),
                "x": round(aim[0], 5), "y": round(aim[1], 5),
                "score": score, "cls": cls}
        with self._lock:
            self.shots.append(shot)
            if self._fh is not None:
                try:
                    self._fh.write(json.dumps(shot, ensure_ascii=False) + "\n")
                    self._fh.flush()
                except OSError:
                    pass

    # ---- worker ----
    def _run(self):
        """只监听 ~ 热键；其它鼠标/静止触发都不产生镜头。"""
        last_mark = None
        prev_mark = False

        while not self._stop.is_set():
            time.sleep(POLL_MS / 1000.0)
            t = (time.monotonic() - self._t0) * 1000.0
            pt = wt.POINT()
            if _user32.GetCursorPos(ctypes.byref(pt)):
                pos = self.rect.norm(pt.x, pt.y)
            else:
                pos = (0.5, 0.5)
            self._cursor_pos = pos
            mark = self.w_zoom and _key_down(VK_TILDE)

            if mark and not prev_mark:
                if last_mark is None or t - last_mark >= MARK_DEBOUNCE_MS:
                    last_mark = t
                    post = max(HOLD_MARK - PRE_HOLD_MS, MIN_HOLD_MS)
                    self._push(t, pos, post, SCORE_MARK, "mark")
            prev_mark = mark

    # ---- 静止画面自动取景 ----
    def _motion_run(self):
        next_t = time.monotonic()
        while not self._stop.is_set():
            now = time.monotonic()
            if now < next_t:
                self._stop.wait(next_t - now)
                if self._stop.is_set():
                    break
            next_t += GRID_MS / 1000.0
            now = time.monotonic()
            if now - next_t > 0.25:
                next_t = now
            t = (now - self._t0) * 1000.0
            sampler = self._sampler
            motion = self._motion
            if sampler is None or motion is None:
                break
            gray = sampler.grab(self.rect.left, self.rect.top,
                                self.rect.width, self.rect.height)
            if gray is None:
                continue
            try:
                events = motion.feed(gray, t, self._cursor_pos)
            except Exception:
                continue
            for et, pre, post, aim, score, cls in events:
                self._push(et, aim, post, score, cls, pre=pre)

    # 原始轨迹（可选，供调试/未来用）
    def positions(self):
        return []
