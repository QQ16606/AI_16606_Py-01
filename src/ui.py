# -*- coding: utf-8 -*-
# =============================================================================
# Al_16606 源码 — GPLv3 + 商业授权双许可（见 LICENSE 与 COMMERCIAL.md）
# Copyright (c) 2026 Al_16606 author. All rights reserved.
# 默认 GPL-3.0-or-later：允许商业使用与收费；对外分发衍生作品必须以 GPLv3
# 公开完整源码、禁止闭源。闭源商用须单独取得书面商业授权（见 COMMERCIAL.md）。
# SPDX-License-Identifier: GPL-3.0-or-later
# =============================================================================
"""Al_16606 style frameless recorder UI (PyQt5 port of ProStream-Rust ui.rs)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import ctypes
import ctypes.wintypes as wintypes
from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import (
    QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QPainter, QPainterPath, QPen,
    QPixmap, QPolygonF, QRegion,
)
from PyQt5.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout,
    QLabel, QPushButton, QSlider, QTextEdit,
    QVBoxLayout, QWidget,
)

import audio_engine
import cursor_recovery
import cursor_render
import cursor_tracker
import guard
from input_lock import GlobalInputLock, input_desktop_name
import recorder as recmod
from recorder import (CODECS, RES_LIST,
                      PIX_FMTS, AUDIO_CODECS, AUDIO_TYPES, CAPTURE_MODES)

APP_TITLE = "Flawless Screen Capture-Al_16606"
CONTENT_W = 560
MARGIN = 22
COLLAPSED_W = 220

BLUE = "#0a84ff"
RED = "#ff453a"
TEXT = "#ffffff"
MUTED = "#96969b"
ROW_LINE = "rgba(255,255,255,0.055)"


# ---------------------------------------------------------------------------
# settings
# ---------------------------------------------------------------------------
def state_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "FlawlessScreenCapture"


def settings_path() -> Path:
    return state_dir() / "settings.json"


def debug_log(msg: str):
    if not os.environ.get("AL_16606_DEBUG"):
        return
    try:
        import tempfile
        with open(os.path.join(tempfile.gettempdir(), "al16606_ui.log"), "a",
                  encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass


def default_save_path() -> str:
    home = os.environ.get("USERPROFILE") or str(Path.home())
    p = Path(home) / "Videos"
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:
        p = Path(home)
    return str(p)


class Settings:
    __slots__ = (
        "monitor_index", "res_index", "codec", "container", "bitrate_kbps", "fps",
        "audio", "cursor_track", "w_zoom", "bbe", "audio_gain", "save_path",
        "pix_fmt", "audio_codec", "audio_type", "denoise", "highpass", "compress",
        "capture_mode",
    )

    def __init__(self):
        self.monitor_index = 0
        self.res_index = 1          # 默认 4K
        self.codec = "h264"
        self.container = "mp4"
        self.bitrate_kbps = recmod.FIXED_BITRATE_KBPS  # 固定 60 Mbps
        self.fps = recmod.FIXED_FPS  # 固定 90 FPS（界面不再提供帧率选项）
        self.audio = True
        self.cursor_track = True
        self.w_zoom = True
        self.bbe = True
        self.audio_gain = 100       # 50..300 %
        self.save_path = default_save_path()
        self.pix_fmt = "yuv420p"
        self.audio_codec = "AAC"
        self.audio_type = "外置麦"
        self.denoise = False
        self.highpass = False
        self.compress = False
        self.capture_mode = "auto"

    def copy(self) -> "Settings":
        s = Settings()
        for k in self.__slots__:
            setattr(s, k, getattr(self, k))
        return s

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__slots__}

    @classmethod
    def from_dict(cls, d: dict) -> "Settings":
        s = cls()
        if not isinstance(d, dict):
            return s
        for k in cls.__slots__:
            if k not in d:
                continue
            v = d[k]
            try:
                if k in ("monitor_index", "res_index", "bitrate_kbps", "fps", "audio_gain"):
                    setattr(s, k, int(v))
                elif k in ("audio", "cursor_track", "w_zoom", "bbe",
                           "denoise", "highpass", "compress"):
                    setattr(s, k, bool(v))
                elif k == "save_path":
                    if v:
                        s.save_path = str(v)
                else:
                    setattr(s, k, str(v))
            except (TypeError, ValueError):
                pass
        s.fps = recmod.normalize_fps(s.fps)
        if s.res_index < 0 or s.res_index >= len(RES_LIST):
            s.res_index = 0
        # 视频编码固定 H.264，容器固定 MP4。
        s.codec = "h264"
        s.container = "mp4"
        if s.capture_mode not in ("auto", "dda", "wgc"):
            s.capture_mode = "auto"
        s.audio_gain = max(50, min(300, s.audio_gain))
        # 码率固定 60 Mbps，旧配置中的其它档位统一归一化。
        s.bitrate_kbps = recmod.FIXED_BITRATE_KBPS
        # 音频编码固定 AAC，保证 MP4 兼容性（与 V01/光速一致）。
        s.audio_codec = "AAC"
        if s.audio_type not in AUDIO_TYPES:
            s.audio_type = "外置麦"
        if s.pix_fmt not in PIX_FMTS:
            s.pix_fmt = "yuv420p"
        # 两个互补组合：4K → yuv420p；原始 → yuv444p。
        s.pix_fmt = "yuv420p" if s.res_index == 1 else "yuv444p"
        if not s.save_path:
            s.save_path = default_save_path()
        return s

    def reconcile(self):
        # 视频编码固定 H.264，容器固定 MP4。
        self.codec = "h264"
        self.container = "mp4"
        if self.capture_mode not in ("auto", "dda", "wgc"):
            self.capture_mode = "auto"
        # 音频编码固定 AAC（MP4 实时双轨）。
        self.audio_codec = "AAC"
        self.fps = recmod.FIXED_FPS
        self.bitrate_kbps = recmod.FIXED_BITRATE_KBPS
        if self.pix_fmt not in PIX_FMTS:
            self.pix_fmt = "yuv420p"
        if self.audio_type not in AUDIO_TYPES:
            self.audio_type = "外置麦"
        self.pix_fmt = "yuv420p" if self.res_index == 1 else "yuv444p"


def codec_label(codec: str) -> str:
    for label, tag in CODECS:
        if tag == codec:
            return label
    return "H.264（NVENC 高速 · MP4）"


def capture_label(mode: str) -> str:
    for label, tag in CAPTURE_MODES:
        if tag == mode:
            return label
    return "自动（GPU 优先）"


def _align_audio_to_video(ffmpeg: str, wav_path: str, staging: str,
                          first_frame_at: float, wav_t0: float) -> str:
    """把 WAV 对齐到视频真实起点与时长，去掉开头未录到画面的那段时间。

    返回对齐后的临时 WAV 路径；失败返回空字符串（保留原 WAV）。
    """
    try:
        info = guard.probe(ffmpeg, staging)
        if not info:
            return ""
        duration = float(info[0]) / 1000.0
        if duration <= 0.2:
            return ""
        lead = max(0.0, float(first_frame_at) - float(wav_t0))
        if lead >= duration:
            lead = 0.0
        end = lead + duration
        dst = wav_path + ".aligned.wav"
        try:
            os.remove(dst)
        except OSError:
            pass
        af = (f"atrim=start={lead:.3f}:end={end:.3f},"
              f"asetpts=PTS-STARTPTS,apad=whole_dur={duration:.3f}")
        args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-i", wav_path, "-af", af, "-t", f"{duration:.3f}",
                "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", dst]
        r = subprocess.run(args, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=300,
                           creationflags=recmod.CREATE_NO_WINDOW)
        if r.returncode == 0 and os.path.isfile(dst) and os.path.getsize(dst) > 2000:
            return dst
    except Exception as e:
        debug_log("audio align failed: " + repr(e))
    try:
        os.remove(wav_path + ".aligned.wav")
    except OSError:
        pass
    return ""


# ---------------------------------------------------------------------------
# widgets
# ---------------------------------------------------------------------------
class ClickRow(QFrame):
    clicked = pyqtSignal()

    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        self.setObjectName("row")
        self.setFixedHeight(46)
        self.setCursor(Qt.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 14, 0)
        lay.setSpacing(8)
        self.name = QLabel(label)
        self.name.setStyleSheet("font-size:14px; color:#e4e4e6;")
        self.value = QLabel("")
        self.value.setStyleSheet("font-size:14px; color:#96969b;")
        self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.chev = QLabel("›")
        self.chev.setStyleSheet("font-size:16px; color:#96969b;")
        lay.addWidget(self.name)
        lay.addStretch(1)
        lay.addWidget(self.value)
        lay.addWidget(self.chev)
        self._full_value = ""

    def set_value(self, text: str):
        self._full_value = text
        fm = QFontMetrics(self.value.font())
        avail = max(60, self.width() - 220)
        self.value.setText(fm.elidedText(text, Qt.ElideRight, avail))

    def set_chevron(self, show: bool):
        self.chev.setVisible(bool(show))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._full_value:
            self.set_value(self._full_value)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class IconButton(QPushButton):
    """Hand-painted line icons (mic / camera / scissors) so they follow the theme color."""

    def __init__(self, kind: str, diameter: int = 40, parent=None):
        super().__init__(parent)
        self.kind = kind
        self._active = False
        self._hover = False
        self.setFixedSize(diameter, diameter)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("background: transparent; border: none;")
        self.setAttribute(Qt.WA_Hover, True)

    def set_active(self, on: bool):
        on = bool(on)
        if on != self._active:
            self._active = on
            self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = self.rect()
        if self._hover or self._active:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 26 if self._active else 16))
            p.drawRoundedRect(r.adjusted(0, 0, -1, -1), r.width() / 2.0, r.height() / 2.0)
        if not self._active and self.kind in ("mic", "cam"):
            color = QColor("#ff453a")          # 关闭状态：红色
        elif self._active or self._hover:
            color = QColor("#ffffff")
        else:
            color = QColor("#a6a6ab")
        pen = QPen(color, 1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        cx = r.width() / 2.0
        cy = r.height() / 2.0
        if self.kind == "mic":
            p.drawRoundedRect(QRectF(cx - 4.0, cy - 10.0, 8.0, 12.5), 4.0, 4.0)
            p.drawArc(QRectF(cx - 8.0, cy - 6.0, 16.0, 15.0), 180 * 16, 180 * 16)
            p.drawLine(QPointF(cx, cy + 8.5), QPointF(cx, cy + 12.0))
            p.drawLine(QPointF(cx - 4.0, cy + 12.0), QPointF(cx + 4.0, cy + 12.0))
        elif self.kind == "cam":
            body = QRectF(cx - 9.0, cy - 5.0, 18.0, 12.5)
            p.drawRoundedRect(body, 2.2, 2.2)
            p.drawEllipse(QRectF(cx - 3.2, cy - 1.0, 6.4, 6.4))
            p.drawPolyline(QPolygonF([
                QPointF(cx - 5.0, cy - 5.0),
                QPointF(cx - 4.0, cy - 8.2),
                QPointF(cx + 2.0, cy - 8.2),
                QPointF(cx + 3.0, cy - 5.0),
            ]))
        elif self.kind == "scissors":
            p.drawEllipse(QRectF(cx - 8.5, cy - 8.0, 5.2, 5.2))
            p.drawEllipse(QRectF(cx - 8.5, cy + 2.8, 5.2, 5.2))
            p.drawLine(QPointF(cx - 4.4, cy - 5.2), QPointF(cx + 8.5, cy + 6.0))
            p.drawLine(QPointF(cx - 4.4, cy + 5.2), QPointF(cx + 8.5, cy - 6.0))
        # 关闭状态加一条斜杠，一眼能看出是开还是关
        if not self._active and self.kind in ("mic", "cam"):
            a = QPointF(cx - 8.0, cy + 8.0)
            b = QPointF(cx + 8.0, cy - 8.0)
            cut = QPen(QColor(25, 25, 29, 255), 3.4)
            cut.setCapStyle(Qt.RoundCap)
            p.setPen(cut)
            p.drawLine(a, b)
            p.setPen(pen)
            p.drawLine(a, b)


class ToggleRow(QFrame):
    clicked = pyqtSignal()

    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        self.setObjectName("row")
        self.setFixedHeight(46)
        self.setCursor(Qt.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 14, 0)
        lay.setSpacing(0)
        self.name = QLabel(label)
        self.name.setStyleSheet("font-size:14px; color:#e4e4e6;")
        self.state = QLabel("开")
        self.state.setStyleSheet("font-size:13px; color:#96969b;")
        self.dot = QLabel("")
        self.dot.setFixedSize(12, 12)
        lay.addWidget(self.name)
        lay.addStretch(1)
        lay.addWidget(self.state)
        lay.addSpacing(12)
        lay.addWidget(self.dot)
        self._on = True
        self.set_on(True)

    def set_on(self, on: bool):
        self._on = bool(on)
        self.state.setText("开" if on else "关")
        color = BLUE if on else "#505055"
        self.dot.setStyleSheet(f"background:{color}; border-radius:6px;")

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class GainRow(QFrame):
    def __init__(self, value: int, parent=None):
        super().__init__(parent)
        self.setObjectName("row")
        self.setFixedHeight(46)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 14, 0)
        lay.setSpacing(12)
        self.name = QLabel("音量")
        self.name.setStyleSheet("font-size:14px; color:#dddddf;")
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(50, 300)
        self.slider.setValue(value)
        self.slider.setFixedHeight(22)
        self.slider.setCursor(Qt.PointingHandCursor)
        self.value = QLabel(f"{value}%")
        self.value.setStyleSheet(f"font-size:13px; color:{BLUE};")
        self.value.setFixedWidth(44)
        self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(self.name)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.value)

    def set_value(self, value: int):
        self.slider.blockSignals(True)
        self.slider.setValue(int(value))
        self.slider.blockSignals(False)
        self.value.setText(f"{int(value)}%")


class SaveRow(QFrame):
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("row")
        self.setFixedHeight(46)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 14, 0)
        lay.setSpacing(8)
        self.name = QLabel("保存位置")
        self.name.setStyleSheet("font-size:14px; color:#dddddf;")
        self.path = QLabel("")
        self.path.setStyleSheet("font-size:13px; color:#96969b;")
        self.path.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.link = QLabel("更改")
        self.link.setStyleSheet(f"font-size:13px; color:{BLUE};")
        self.link.setCursor(Qt.PointingHandCursor)
        self.link.mouseReleaseEvent = self._clicked
        lay.addWidget(self.name)
        lay.addStretch(1)
        lay.addWidget(self.path)
        lay.addSpacing(8)
        lay.addWidget(self.link)
        self._full = ""

    def _clicked(self, event):
        if event.button() == Qt.LeftButton:
            self.changed.emit()

    def set_path(self, path: str):
        self._full = path
        fm = QFontMetrics(self.path.font())
        self.path.setText(fm.elidedText(path, Qt.ElideLeft, 210))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._full:
            self.set_path(self._full)


class DropPopup(QFrame):
    """Dark dropdown card, positioned to the left of the clicked row."""

    def __init__(self, items, on_pick, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setObjectName("popupRoot")
        self._on_pick = on_pick
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("popupCard")
        outer.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(0)
        self.setFixedWidth(230)
        for label, sub in items:
            item = QFrame()
            item.setObjectName("popupItem")
            item.setFixedHeight(40)
            item.setCursor(Qt.PointingHandCursor)
            h = QHBoxLayout(item)
            h.setContentsMargins(12, 0, 12, 0)
            h.setSpacing(8)
            t = QLabel(label)
            t.setStyleSheet("font-size:14px; color:#e4e4e6; background:transparent;")
            h.addWidget(t)
            h.addStretch(1)
            if sub:
                s = QLabel(sub)
                s.setStyleSheet("font-size:12px; color:#96969b; background:transparent;")
                h.addWidget(s)
            item.mouseReleaseEvent = lambda ev, lab=label: self._pick(ev, lab)
            lay.addWidget(item)

    def _pick(self, event, label):
        if event.button() == Qt.LeftButton:
            self._on_pick(label)
            self.close()


class Toast(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setAlignment(Qt.AlignCenter)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_text(self, text: str, msec: int = 2600, error: bool = False):
        if error:
            self.setStyleSheet(
                "background-color: rgba(96, 12, 12, 0.94); border-radius: 12px; "
                "padding: 7px 14px; font-size: 12px; color: #ff8a80;")
        else:
            self.setStyleSheet("")
        self.setText(text)
        self.adjustSize()
        self._timer.start(msec)
        self.show()
        self.raise_()
        win = self.window()
        if hasattr(win, "_update_mask"):
            win._update_mask()

    def hideEvent(self, event):
        super().hideEvent(event)
        win = self.window()
        if hasattr(win, "_update_mask"):
            win._update_mask()


class RenderProgress(QFrame):
    """光标版后台渲染进度条（对应 运镜 源码 RenderWatch 的显示逻辑）。"""
    SPIN = ("◐", "◓", "◑", "◒")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("renderStrip")
        self.setFixedHeight(48)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(8)
        self.spin = QLabel(self.SPIN[0])
        self.spin.setStyleSheet(f"font-size:16px; color:{BLUE};")
        self.title = QLabel("光标版渲染中")
        self.title.setStyleSheet("font-size:13px; color:#ffffff; font-weight:600;")
        self.percent = QLabel("0%")
        self.percent.setStyleSheet(f"font-size:13px; color:{BLUE}; font-weight:600;")
        self.size = QLabel("0.0 MB")
        self.size.setStyleSheet("font-size:12px; color:#96969b;")
        self.elapsed = QLabel("00:00")
        self.elapsed.setStyleSheet("font-size:12px; color:#96969b;")
        lay.addWidget(self.spin)
        lay.addWidget(self.title)
        lay.addWidget(self.percent)
        lay.addStretch(1)
        lay.addWidget(self.size)
        lay.addWidget(self.elapsed)
        self.hide()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
        p.setBrush(QColor(25, 25, 29, 238))
        p.drawRoundedRect(r, 10.0, 10.0)

    def set_progress(self, pct: float, cur_bytes: int, elapsed: float, spin_idx: int):
        self.spin.setText(self.SPIN[spin_idx % len(self.SPIN)])
        self.percent.setText(f"{pct:.0f}%")
        self.size.setText(f"{cur_bytes / 1048576.0:.0f} MB")
        m, s = divmod(int(elapsed), 60)
        self.elapsed.setText(f"{m:02d}:{s:02d}")


class SnipOverlay(QWidget):
    """Full-desktop frozen-frame region selector (ProStream ui.rs draw_snip)."""

    def __init__(self, on_done, on_cancel):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setCursor(Qt.CrossCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._on_done = on_done
        self._on_cancel = on_cancel
        self._closed = False

        virtual = QRect()
        for s in QGuiApplication.screens():
            virtual = virtual.united(s.geometry())
        if virtual.isNull() or virtual.isEmpty():
            virtual = QApplication.primaryScreen().geometry()
        self.virtual = virtual
        self.setGeometry(virtual)

        bg = QPixmap(virtual.size())
        bg.fill(Qt.black)
        painter = QPainter(bg)
        for s in QGuiApplication.screens():
            pm = s.grabWindow(0)
            if not pm.isNull():
                painter.drawPixmap(s.geometry().topLeft() - virtual.topLeft(), pm)
        painter.end()
        self.bg = bg

        self.start = None
        self.cur = None
        self.selecting = False

    def show_overlay(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.ActiveWindowFocusReason)

    # ---- paint ----
    def paintEvent(self, event):
        p = QPainter(self)
        p.drawPixmap(self.rect(), self.bg)
        dim = QColor(0, 0, 0, 120)
        if self.selecting and self.start is not None and self.cur is not None:
            sel = QRect(self.start, self.cur).normalized()
            p.fillRect(QRect(0, 0, self.width(), sel.top()), dim)
            p.fillRect(QRect(0, sel.bottom(), self.width(), self.height() - sel.bottom()), dim)
            p.fillRect(QRect(0, sel.top(), sel.left(), sel.height()), dim)
            p.fillRect(QRect(sel.right(), sel.top(), self.width() - sel.right(), sel.height()), dim)
            p.drawPixmap(sel, self.bg, sel)
            p.setPen(QPen(QColor(BLUE), 2))
            p.drawRect(sel)
            label = f"{sel.width()} × {sel.height()}"
            tx = sel.left() + 6
            ty = max(18, sel.top() - 8)
            p.setPen(QPen(QColor(0, 0, 0, 180)))
            p.drawText(tx + 1, ty + 1, label)
            p.setPen(QPen(QColor(255, 255, 255)))
            p.drawText(tx, ty, label)
        else:
            p.fillRect(self.rect(), dim)

    # ---- input ----
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.start = event.pos()
            self.cur = event.pos()
            self.selecting = True
            self.update()

    def mouseMoveEvent(self, event):
        if self.selecting:
            self.cur = event.pos()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or not self.selecting:
            return
        self.selecting = False
        sel = QRect(self.start, event.pos()).normalized()
        if sel.width() >= 4 and sel.height() >= 4:
            crop = self.bg.copy(sel)
            self._finish()
            self._on_done(crop, QRect(sel.x() + self.virtual.x(), sel.y() + self.virtual.y(),
                                      sel.width(), sel.height()))
        else:
            self._cancel()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._cancel()
        else:
            super().keyPressEvent(event)

    def _finish(self):
        if self._closed:
            return
        self._closed = True
        self.close()

    def _cancel(self):
        if self._closed:
            return
        self._closed = True
        self.close()
        self._on_cancel()

    def closeEvent(self, event):
        if not self._closed:
            self._closed = True
        super().closeEvent(event)


class ErrorLogDialog(QDialog):
    def __init__(self, log: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("录制失败 — ffmpeg 输出")
        self.resize(720, 420)
        self.setStyleSheet("background:#17171c; color:#fff;")
        lay = QVBoxLayout(self)
        title = QLabel("ffmpeg 未能正常产出文件，详细输出如下：")
        title.setStyleSheet("font-size:13px; color:#ff8a80;")
        lay.addWidget(title)
        box = QTextEdit()
        box.setReadOnly(True)
        box.setPlainText(log)
        box.setStyleSheet("background:#101014; color:#ff8a80; font-family:Consolas; font-size:12px;")
        lay.addWidget(box)
        btns = QDialogButtonBox(QDialogButtonBox.Ok)
        btns.accepted.connect(self.accept)
        lay.addWidget(btns)


# ---------------------------------------------------------------------------
# panel
# ---------------------------------------------------------------------------
class Panel(QFrame):
    def __init__(self, win: "MainWindow"):
        super().__init__(win)
        self.win = win
        self.setObjectName("panel")
        self.setFixedWidth(CONTENT_W)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(0)

        self.row_screen = ClickRow("录制屏幕")
        self.row_res = ClickRow("分辨率")
        self.row_capture = ClickRow("采集方式")
        self.row_vcodec = ClickRow("视频编码")
        # 视频编码固定 H.264：保留只读显示，不再提供任何切换入口。
        self.row_vcodec.set_chevron(False)
        self.row_vcodec.setCursor(Qt.ArrowCursor)
        self.row_codec = ClickRow("音频编码")
        # 音频编码固定 AAC：只读显示。
        self.row_codec.set_chevron(False)
        self.row_codec.setCursor(Qt.ArrowCursor)
        self.row_container = ClickRow("输入")
        self.row_pixfmt = ClickRow("色彩")
        for r in (self.row_screen, self.row_res, self.row_capture, self.row_vcodec,
                  self.row_codec, self.row_container, self.row_pixfmt):
            lay.addWidget(r)

        self.toggle_cursor = ToggleRow("光标追踪（录后自动放大）")
        self.toggle_zoom = ToggleRow("~ 键放大（Esc 下方）")
        self.toggle_bbe = ToggleRow("降噪")
        self.toggle_highpass = ToggleRow("高通滤波")
        self.toggle_compress = ToggleRow("动态压缩")
        lay.addWidget(self.toggle_cursor)
        lay.addWidget(self.toggle_zoom)
        lay.addWidget(self.toggle_bbe)
        lay.addWidget(self.toggle_highpass)
        lay.addWidget(self.toggle_compress)

        self.gain_row = GainRow(100)
        lay.addWidget(self.gain_row)

        self.save_row = SaveRow()
        lay.addWidget(self.save_row)

        lay.addSpacing(12)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background:rgba(255,255,255,0.07);")
        lay.addWidget(line)
        lay.addSpacing(12)

        btn_bar = QHBoxLayout()
        btn_bar.setSpacing(12)
        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setObjectName("cancel")
        self.cancel_btn.setFixedSize(120, 38)
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.apply_btn = QPushButton("完成")
        self.apply_btn.setObjectName("apply")
        self.apply_btn.setFixedSize(120, 38)
        self.apply_btn.setCursor(Qt.PointingHandCursor)
        btn_bar.addWidget(self.cancel_btn)
        btn_bar.addWidget(self.apply_btn)
        btn_bar.addStretch(1)
        lay.addLayout(btn_bar)

        lay.addSpacing(8)
        self.status = QLabel("ffmpeg 检测中…")
        self.status.setStyleSheet("font-size:11px; color:#6e6e73;")
        self.status.setFixedHeight(20)
        lay.addWidget(self.status)

        # wiring
        self.row_screen.clicked.connect(lambda: win.open_dropdown("screen", self.row_screen))
        self.row_res.clicked.connect(lambda: win.open_dropdown("res", self.row_res))
        self.row_capture.clicked.connect(lambda: win.open_dropdown("capture", self.row_capture))
        self.row_container.clicked.connect(lambda: win.open_dropdown("container", self.row_container))
        self.row_pixfmt.clicked.connect(lambda: win.open_dropdown("pixfmt", self.row_pixfmt))
        self.toggle_cursor.clicked.connect(lambda: win.toggle_bool("cursor_track"))
        self.toggle_zoom.clicked.connect(lambda: win.toggle_bool("w_zoom"))
        self.toggle_bbe.clicked.connect(lambda: win.toggle_bool("denoise"))
        self.toggle_highpass.clicked.connect(lambda: win.toggle_bool("highpass"))
        self.toggle_compress.clicked.connect(lambda: win.toggle_bool("compress"))
        self.gain_row.slider.valueChanged.connect(win.on_gain_changed)
        self.save_row.changed.connect(win.pick_save_path)
        self.cancel_btn.clicked.connect(win.cancel_panel)
        self.apply_btn.clicked.connect(win.apply_panel)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
        p.setBrush(QColor(23, 23, 28, 250))
        p.drawRoundedRect(r, 16.0, 16.0)

    def refresh(self):
        s = self.win.settings
        screens = QGuiApplication.screens()
        if 0 <= s.monitor_index < len(screens):
            scr = screens[s.monitor_index]
            g = scr.geometry()
            dpr = scr.devicePixelRatio() or 1.0
            self.row_screen.set_value(f"显示器 {s.monitor_index + 1} · "
                                      f"{int(g.width() * dpr)}x{int(g.height() * dpr)}")
        else:
            self.row_screen.set_value("显示器 1")
        self.row_res.set_value(RES_LIST[s.res_index][2])
        self.row_capture.set_value(capture_label(s.capture_mode))
        self.row_vcodec.set_value(codec_label(s.codec))
        self.row_codec.set_value(s.audio_codec)
        self.row_container.set_value(s.audio_type)
        self.row_pixfmt.set_value(s.pix_fmt)
        self.toggle_cursor.set_on(s.cursor_track)
        self.toggle_zoom.set_on(s.w_zoom)
        self.toggle_bbe.set_on(s.denoise)
        self.toggle_highpass.set_on(s.highpass)
        self.toggle_compress.set_on(s.compress)
        self.gain_row.set_value(s.audio_gain)
        self.save_row.set_path(s.save_path)
        if getattr(self.win, "_finalizing", False):
            self.cancel_btn.setText("处理中")
        else:
            self.cancel_btn.setText("停止" if self.win.recording else "取消")


# ---------------------------------------------------------------------------
# toolbar
# ---------------------------------------------------------------------------
class Bar(QFrame):
    def __init__(self, win: "MainWindow"):
        super().__init__(win)
        self.win = win
        self.setObjectName("bar")
        self.setFixedHeight(66)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(8)

        self.screen_btn = QPushButton("选择屏幕")
        self.screen_btn.setObjectName("screen")
        self.screen_btn.setFixedHeight(42)
        self.screen_btn.setMinimumWidth(128)
        self.screen_btn.setCursor(Qt.PointingHandCursor)
        self.screen_btn.clicked.connect(win.toggle_panel)

        self.sep1 = self._sep()
        self.mic_btn = IconButton("mic")
        self.mic_btn.clicked.connect(win.toggle_audio)
        self.cam_btn = IconButton("cam")
        self.cam_btn.clicked.connect(win.toggle_camera)
        self.shot_btn = IconButton("scissors")
        self.shot_btn.clicked.connect(win.start_snip)

        self.time_label = QLabel("")
        self.time_label.setStyleSheet(f"font-size:15px; color:{RED}; font-weight:600;")
        self.time_label.hide()

        self.rec_btn = QPushButton("▶")
        self.rec_btn.setObjectName("record")
        self.rec_btn.setFixedSize(48, 48)
        self.rec_btn.setCursor(Qt.PointingHandCursor)
        self.rec_btn.clicked.connect(win.toggle_record)

        self.sep2 = self._sep()
        self.collapse_btn = self._chrome("⌄", "收起")
        self.collapse_btn.clicked.connect(win.collapse)
        self.min_btn = self._chrome("—", "最小化")
        self.min_btn.clicked.connect(win.minimize_window)
        self.close_btn = self._chrome("✕", "关闭")
        self.close_btn.clicked.connect(win.close_app)

        self.collapsed_label = QLabel("控制台已隐藏")
        self.collapsed_label.setStyleSheet("font-size:14px; color:#ffffff;")
        self.collapsed_label.hide()
        self.expand_btn = self._chrome("⌃", "展开")
        self.expand_btn.clicked.connect(win.expand)
        self.expand_btn.hide()

        lay.addWidget(self.screen_btn)
        lay.addWidget(self.sep1)
        lay.addWidget(self.mic_btn)
        lay.addWidget(self.cam_btn)
        lay.addWidget(self.shot_btn)
        lay.addWidget(self.time_label)
        lay.addSpacing(6)
        lay.addWidget(self.rec_btn)
        lay.addWidget(self.sep2)
        lay.addWidget(self.collapsed_label)
        lay.addWidget(self.expand_btn)
        lay.addWidget(self.collapse_btn)
        lay.addWidget(self.min_btn)
        lay.addWidget(self.close_btn)
        lay.addStretch(1)

        self._drag = None

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = r.height() / 2.0
        p.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
        p.setBrush(QColor(25, 25, 29, 238))
        p.drawRoundedRect(r, radius, radius)

    @staticmethod
    def _sep() -> QFrame:
        f = QFrame()
        f.setFixedSize(1, 28)
        f.setStyleSheet("background:rgba(255,255,255,0.10);")
        return f

    @staticmethod
    def _chrome(text: str, tip: str) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("chrome")
        b.setFixedSize(30, 34)
        b.setCursor(Qt.PointingHandCursor)
        return b

    # drag on empty bar space
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag = event.globalPos() - self.window().frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.LeftButton:
            self.window().move(event.globalPos() - self._drag)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag = None
        super().mouseReleaseEvent(event)

    def refresh(self):
        win = self.win
        s = win.settings
        screens = QGuiApplication.screens()
        res = RES_LIST[s.res_index][2]
        if win.has_config and 0 <= s.monitor_index < len(screens):
            self.screen_btn.setText(f"显示器 {s.monitor_index + 1} · {res}")
            self.screen_btn.setProperty("attention", False)
        else:
            self.screen_btn.setText("选择屏幕")
            self.screen_btn.setProperty("attention", True)
        self.screen_btn.style().unpolish(self.screen_btn)
        self.screen_btn.style().polish(self.screen_btn)

        self.mic_btn.set_active(s.audio)
        self.cam_btn.set_active(win.cam_enabled)
        self.shot_btn.set_active(False)
        self._set_recording(win.recording)
        self.set_finalizing(getattr(win, "_finalizing", False))

    def _set_recording(self, recording: bool):
        self.rec_btn.setText("■" if recording else "▶")
        self.rec_btn.setProperty("recording", bool(recording))
        self.rec_btn.style().unpolish(self.rec_btn)
        self.rec_btn.style().polish(self.rec_btn)

    def set_finalizing(self, busy: bool):
        busy = bool(busy)
        self.rec_btn.setEnabled(not busy)
        if busy:
            self.rec_btn.setText("…")
            self.rec_btn.setToolTip("正在合并音频与视频，请稍候")
        else:
            self.rec_btn.setToolTip("")
            self._set_recording(self.win.recording)

    def set_time(self, text: str):
        if text:
            self.time_label.setText(text)
            self.time_label.setVisible(not self.win.collapsed)
            if self.win.collapsed:
                self.collapsed_label.setText(text)
        else:
            self.time_label.hide()
            if self.win.collapsed and not self.win.recording:
                self.collapsed_label.setText("控制台已隐藏")

    def set_collapsed(self, collapsed: bool):
        for w in (self.screen_btn, self.sep1, self.mic_btn, self.cam_btn, self.shot_btn,
                  self.rec_btn, self.sep2, self.time_label):
            w.setVisible(not collapsed)
        # 参考 Al_16606：收起态只留「控制台已隐藏 + ⌃」，不再放最小化/关闭
        self.min_btn.setVisible(not collapsed)
        self.close_btn.setVisible(not collapsed)
        self.collapsed_label.setVisible(collapsed)
        self.expand_btn.setVisible(collapsed)
        self.collapse_btn.setVisible(not collapsed)
        self.setFixedHeight(48 if collapsed else 66)
        margin = 6 if collapsed else 10
        self.layout().setContentsMargins(14, margin, 14, margin)
        if collapsed:
            if self.win.recording:
                self.collapsed_label.setText(self.time_label.text() or "● 00:00")
            else:
                self.collapsed_label.setText("控制台已隐藏")


# ---------------------------------------------------------------------------
# main window
# ---------------------------------------------------------------------------
class MainWindow(QWidget):
    audio_failed = pyqtSignal(str)
    cam_listed = pyqtSignal(list)
    ffmpeg_ready = pyqtSignal(str, str)
    hw_ready = pyqtSignal(str)
    cursor_done = pyqtSignal(str)
    cursor_fail = pyqtSignal(str)
    finalize_done = pyqtSignal(bool, str)
    recovery_ready = pyqtSignal(object)

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(self._icon())
        self.setStyleSheet(STYLE)

        self.settings, self.has_config = self._load_settings()
        self.snapshot = self.settings.copy()
        self.panel_open = False
        self.collapsed = False
        self.recording = False
        self._finalizing = False
        self._finalize_thread = None
        self._finalize_ctx = {}
        self._close_after_finalize = False
        self.recorder: recmod.Recorder | None = None
        self.feeder: audio_engine.AudioFeeder | None = None
        self.cam_enabled = False
        self.cam_device = ""
        self.cam_recorder: recmod.WebcamRecorder | None = None
        self.cam_devices_cache: list[str] = []
        self.snip = None
        self._tracker = None
        self._trace_path = ""
        self._rec_cfg: dict = {}
        self._cursor_job_path = ""
        self._work_dir = ""
        self._cursor_shift_saved = False
        self._audio_timing_saved = False
        self._cursor_heartbeat_at = 0.0
        self._render_procs: list = []
        self._record_locked = False
        self._input_lock: GlobalInputLock | None = None
        self._auto_resume_pending = False
        self._auto_resume_count = 0
        self._auto_hooks_ready = False
        self._render_watch = None
        self._render_spin_idx = 0
        self._fsync_watcher = None
        self._staging = ""
        self._final = ""
        self._session = f"{os.getpid()}-{guard.now_ms()}"
        self._user32 = ctypes.windll.user32
        self._record_start = 0.0
        self._record_spawn_at = 0.0
        self._wav_t0 = 0.0
        self._output = ""
        self._ffmpeg = recmod.resolve_ffmpeg()
        self._ffmpeg_info = ""
        self._ffmpeg_checked = False
        self._hw_checked = False
        self._start_when_ready = False
        self._hw = "software"
        self._audio_ok = audio_engine.probe_loopback()

        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._tick)
        self._auto_resume_timer = QTimer(self)
        self._auto_resume_timer.setInterval(500)
        self._auto_resume_timer.timeout.connect(self._try_auto_resume)
        self._render_watch_timer = QTimer(self)
        self._render_watch_timer.setInterval(300)
        self._render_watch_timer.timeout.connect(self._tick_render_progress)

        self._build_ui()
        self._layout_window()
        self.refresh()
        self.panel.show()
        self.panel_open = True
        self.audio_failed.connect(self._on_audio_failed)
        self.cam_listed.connect(self._on_cam_listed)
        self.ffmpeg_ready.connect(self._on_ffmpeg_ready)
        self.hw_ready.connect(self._on_hw_ready)
        self.cursor_done.connect(self._on_cursor_done)
        self.cursor_fail.connect(self._on_cursor_fail)
        self.finalize_done.connect(self._on_finalize_done)
        self.recovery_ready.connect(self._on_recovery_ready)
        self._start_detection()

    # ---------- setup ----------
    @staticmethod
    def _icon() -> QIcon:
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        for name in ("app.ico", "app_icon.png"):
            p = os.path.join(base, name)
            if os.path.isfile(p):
                return QIcon(p)
        return QIcon()

    @staticmethod
    def _load_settings():
        try:
            p = settings_path()
            if p.is_file():
                with open(p, "r", encoding="utf-8") as f:
                    return Settings.from_dict(json.load(f)), True
        except Exception:
            pass
        return Settings(), False

    def _save_settings(self):
        try:
            state_dir().mkdir(parents=True, exist_ok=True)
            guard.atomic_write_json(settings_path(), self.settings.to_dict())
        except Exception:
            pass

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        root.setSpacing(10)
        self.bar = Bar(self)
        self.panel = Panel(self)
        self.render_progress = RenderProgress(self)
        root.addWidget(self.bar)
        root.addWidget(self.render_progress)
        root.addWidget(self.panel)
        root.addStretch(1)

        self.toast = Toast(self)

    def _layout_window(self):
        width = COLLAPSED_W if self.collapsed else CONTENT_W + MARGIN * 2
        self.setFixedWidth(width)
        self.adjustSize()
        if not getattr(self, "_placed", False):
            scr = QApplication.primaryScreen().geometry()
            self.move(max(0, (scr.width() - self.width()) // 2), 90)
            self._placed = True
        self.toast.move((self.width() - self.toast.width()) // 2, self.height() - 60)
        self._update_mask()

    def _update_mask(self):
        """把窗口裁成「工具条 + 面板 + 提示」的形状，杜绝窗口矩形背景露黑边。"""
        if not hasattr(self, "bar") or not hasattr(self, "panel"):
            return
        region = QRegion()
        widgets = [(self.bar, self.bar.height() / 2.0),
                   (getattr(self, "render_progress", None), 10.0),
                   (self.panel, 16.0),
                   (self.toast, 12.0)]
        for w, radius in widgets:
            if w is None:
                continue
            if not w.isVisible():
                continue
            r = QRectF(w.geometry()).adjusted(-3, -3, 3, 3)
            path = QPainterPath()
            path.addRoundedRect(r, radius, radius)
            poly = path.toFillPolygon().toPolygon()
            region = region.united(QRegion(poly))
        self.setMask(region)

    # ---------- detection ----------
    def _start_detection(self):
        ff = self._ffmpeg
        win = self

        def work():
            ver = recmod.ffmpeg_version(ff) if ff else ""
            if os.environ.get("AL_16606_DEBUG"):
                try:
                    import subprocess, tempfile
                    log = os.path.join(tempfile.gettempdir(), "al16606_detect.log")
                    with open(log, "w", encoding="utf-8") as f:
                        f.write(f"ff={ff!r} exists={os.path.isfile(ff)} "
                                f"meipass={getattr(sys, '_MEIPASS', None)!r}\n")
                        try:
                            r = subprocess.run([ff, "-hide_banner", "-version"],
                                               capture_output=True, timeout=10,
                                               creationflags=recmod.CREATE_NO_WINDOW)
                            f.write(f"rc={r.returncode}\nout={r.stdout[:300]!r}\nerr={r.stderr[:300]!r}\n")
                        except Exception as e:
                            f.write(f"run-error={e!r}\n")
                        f.write(f"version={ver!r}\n")
                except Exception:
                    pass
            # 先报「版本就绪」，硬件编码探测可能被安全软件拖到十几秒，不能挡住录制
            win.ffmpeg_ready.emit(ver, "software")
            if ver:
                report: dict = {}
                jobs: list = []
                try:
                    report = guard.recover_on_launch(ff, session=win._session)
                except Exception:
                    report = {}
                try:
                    # 光速机制 6/7：扫描持久化光标任务和 `.camtrace.jsonl`
                    # sidecar，全部进程被杀后继续封装光标版。
                    jobs = cursor_recovery.scan(
                        ff, str(getattr(win, "_hw", "software") or "software"),
                        current_session=win._session)
                except Exception:
                    jobs = []
                if jobs or any(report.get(k) for k in
                               ("recovered", "salvaged", "failed", "cleaned")):
                    win.recovery_ready.emit({"report": report, "cursor_jobs": jobs})
                hw = recmod.detect_h264_hw(ff)
                win.ffmpeg_ready.emit(ver, hw)
                win.hw_ready.emit(hw)
            else:
                win.hw_ready.emit("software")

        threading.Thread(target=work, daemon=True).start()

    def _on_ffmpeg_ready(self, ver: str, hw: str):
        self._ffmpeg_info = ver
        self._hw = hw
        self._ffmpeg_checked = True
        self.panel.refresh()
        self.refresh_status()

    def _on_hw_ready(self, hw: str):
        self._hw = hw
        self._hw_checked = True
        self.refresh_status()
        if self._start_when_ready:
            self._start_when_ready = False
            QTimer.singleShot(0, self.start_recording)

    def refresh_status(self):
        if not self._ffmpeg_checked:
            text = "ffmpeg 检测中…"
        elif not self._ffmpeg_info:
            text = "ffmpeg 未就绪 · 未找到 ffmpeg.exe"
        elif not self._hw_checked:
            text = "ffmpeg 就绪 · 硬件编码检测中…"
        else:
            tag = ""
            if self.settings.codec == "h264":
                if self._hw == "software":
                    tag = " · 软编 (x264)"
                else:
                    tag = f" · 硬编 {recmod.hw_label(self._hw)}"
            else:
                tag = f" · 软编 {self.settings.codec.upper()}"
            tag += " · 固定 90FPS · 60Mbps"
            ver = self._ffmpeg_info
            if ver.startswith("ffmpeg version "):
                ver = ver[len("ffmpeg version "):]
            text = f"ffmpeg 就绪 · {ver}{tag}"
        fm = QFontMetrics(self.panel.status.font())
        self.panel.status.setToolTip(text)
        self.panel.status.setText(fm.elidedText(text, Qt.ElideRight, CONTENT_W - 40))

    # ---------- view ----------
    def refresh(self):
        self.panel.refresh()
        self.bar.refresh()
        self.refresh_status()

    def toggle_panel(self):
        if self.panel_open:
            self.close_panel()
        else:
            self.open_panel()

    def open_panel(self):
        if self.recording or self.collapsed:
            return
        self.snapshot = self.settings.copy()
        self.panel.show()
        self.panel_open = True
        self.panel.refresh()
        self._layout_window()

    def close_panel(self):
        self.panel.hide()
        self.panel_open = False
        self._layout_window()

    def cancel_panel(self):
        if self._finalizing:
            self.toast_text("上一段视频正在合并，请稍候…", 3000)
            return
        if self.recording:
            self.stop_recording()
            return
        self.settings = self.snapshot.copy()
        self.refresh()
        self.close_panel()

    def apply_panel(self):
        self.settings.reconcile()
        self.settings.fps = recmod.normalize_fps(self.settings.fps)
        self._save_settings()
        self.has_config = True
        self.snapshot = self.settings.copy()
        self.refresh()
        self.close_panel()

    def _engage_input_lock(self):
        if self._record_locked:
            return
        self._record_locked = True
        if self._input_lock is None:
            self._input_lock = GlobalInputLock()
        if self._input_lock.install():
            debug_log("input lock installed")
        else:
            debug_log("input lock not installed: " + self._input_lock.last_error)

    def _release_input_lock(self):
        was_active = bool(self._record_locked)
        if getattr(self, "_auto_resume_timer", None) is not None:
            self._auto_resume_timer.stop()
        self._auto_resume_pending = False
        self._auto_hooks_ready = False
        if self._input_lock is not None:
            try:
                self._input_lock.uninstall()
            except Exception:
                pass
        self._record_locked = False
        self._auto_resume_count = 0
        if was_active:
            debug_log("input lock released")

    def _handle_unexpected_recorder_exit(self):
        """锁定录制期间采集进程退出（如 Ctrl+Alt+Del 安全桌面）：保留键鼠锁定并自动续录。"""
        try:
            secure_now = input_desktop_name().lower() != "default"
        except Exception:
            secure_now = False
        ran = (time.monotonic() - self._record_spawn_at) if self._record_spawn_at else 0.0
        if ran >= 10.0 or secure_now:
            self._auto_resume_count = 0
        self._auto_resume_count += 1
        if self._auto_resume_count > 8:
            debug_log("auto-resume limit reached; keeping lock")
            self.stop_recording(crashed=True, keep_lock=True)
            try:
                self.bar.collapsed_label.setText("● 录制中断，点 ^ 展开")
            except Exception:
                pass
            return
        debug_log(f"recorder exited while locked (ran={ran:.1f}s); scheduling auto-resume")
        self.stop_recording(crashed=True, keep_lock=True, auto_resume=True)
        try:
            self.bar.collapsed_label.setText("● 恢复中…")
        except Exception:
            pass

    def _try_auto_resume(self):
        if not self._auto_resume_pending or not self._record_locked:
            return
        try:
            desktop = input_desktop_name()
        except Exception:
            desktop = ""
        if desktop.lower() != "default":
            return
        if not self._auto_hooks_ready:
            # 安全桌面切换后重新安装钩子，避免系统已卸掉旧钩子而出现“看起来还锁着”的窗口。
            if self._input_lock is not None:
                try:
                    self._input_lock.uninstall()
                except Exception:
                    pass
            self._record_locked = False
            self._engage_input_lock()
            self._auto_hooks_ready = True
        if self.recording or self._finalizing:
            return
        if QApplication.activeModalWidget() is not None:
            return
        self._auto_resume_pending = False
        self._auto_resume_timer.stop()
        debug_log("auto-resume: starting new recording")
        self.start_recording()

    def collapse(self):
        self.collapsed = True
        self.panel.hide()
        self.panel_open = False
        self.bar.set_collapsed(True)
        if hasattr(self, "render_progress"):
            self.render_progress.hide()
        self._layout_window()
        if self.recording:
            self._engage_input_lock()

    def expand(self):
        if self._record_locked:
            self._release_input_lock()
        self.collapsed = False
        self.bar.set_collapsed(False)
        if getattr(self, "_render_watch", None) is not None and hasattr(self, "render_progress"):
            self.render_progress.show()
        self._layout_window()

    def minimize_window(self):
        if self.recording:
            self.collapse()
        else:
            self.showMinimized()

    def _minimized_during_record(self):
        if not self.recording:
            return
        if self.isMinimized():
            self.showNormal()
        if not self.collapsed:
            self.collapse()
        else:
            self._engage_input_lock()

    def changeEvent(self, event):
        super().changeEvent(event)
        if (event.type() == QEvent.WindowStateChange and self.recording
                and self.isMinimized()):
            QTimer.singleShot(0, self._minimized_during_record)

    def toast_text(self, text: str, msec: int = 2600, error: bool = False):
        self.toast.show_text(text, msec, error)
        self.toast.move((self.width() - self.toast.width()) // 2,
                        self.height() - self.toast.height() - MARGIN)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.toast.isVisible():
            self.toast.move((self.width() - self.toast.width()) // 2,
                            self.height() - self.toast.height() - MARGIN)
        self._update_mask()

    # ---------- dropdowns ----------
    def open_dropdown(self, kind: str, row: ClickRow):
        screens = QGuiApplication.screens()
        if kind == "screen":
            items = []
            for i, s in enumerate(screens):
                g = s.geometry()
                dpr = s.devicePixelRatio() or 1.0
                items.append((f"显示器 {i + 1} · {int(g.width() * dpr)}x{int(g.height() * dpr)}", ""))
        elif kind == "res":
            items = [(name, (f"{w} × {h}" if w else "")) for (w, h, name) in RES_LIST]
        elif kind == "capture":
            items = [(label, "") for label, _tag in CAPTURE_MODES]
        elif kind == "codec":
            items = [(c, "") for c in AUDIO_CODECS]
        elif kind == "container":
            items = [(t, "") for t in AUDIO_TYPES]
        else:
            items = [(p, "") for p in PIX_FMTS]
        popup = DropPopup(items, lambda label: self._on_pick(kind, label), self)
        popup.adjustSize()
        anchor = row.mapToGlobal(QPoint(row.width(), row.height()))
        x = anchor.x() - popup.width() - 6
        y = anchor.y() - 20
        scr = QGuiApplication.screenAt(anchor) or QApplication.primaryScreen()
        if scr:
            g = scr.availableGeometry()
            x = max(g.left() + 4, min(x, g.right() - popup.width() - 4))
            y = max(g.top() + 4, min(y, g.bottom() - popup.height() - 4))
        popup.move(x, y)
        popup.show()

    def _on_pick(self, kind: str, label: str):
        s = self.settings
        if kind == "screen":
            for i, scr in enumerate(QGuiApplication.screens()):
                g = scr.geometry()
                dpr = scr.devicePixelRatio() or 1.0
                if label == f"显示器 {i + 1} · {int(g.width() * dpr)}x{int(g.height() * dpr)}":
                    s.monitor_index = i
                    break
        elif kind == "res":
            for i, (_w, _h, name) in enumerate(RES_LIST):
                if name == label:
                    s.res_index = i
                    break
            s.pix_fmt = "yuv420p" if s.res_index == 1 else "yuv444p"
        elif kind == "capture":
            for _label, tag in CAPTURE_MODES:
                if _label == label:
                    s.capture_mode = tag
                    break
        elif kind == "codec":
            s.audio_codec = label
        elif kind == "container":
            s.audio_type = label
        elif kind == "pixfmt":
            s.pix_fmt = label
            s.res_index = 1 if s.pix_fmt == "yuv420p" else 0
        s.reconcile()
        self.refresh()

    def toggle_bool(self, field: str):
        setattr(self.settings, field, not getattr(self.settings, field))
        self.refresh()

    def on_gain_changed(self, value: int):
        self.settings.audio_gain = int(value)
        self.panel.gain_row.value.setText(f"{int(value)}%")

    def pick_save_path(self):
        p = QFileDialog.getExistingDirectory(self, "选择保存位置", self.settings.save_path)
        if p:
            self.settings.save_path = p
            self.refresh()

    # ---------- toolbar actions ----------
    def toggle_audio(self):
        if self.recording or self._finalizing:
            return
        self.settings.audio = not self.settings.audio
        if self.settings.audio and not audio_engine.probe_loopback():
            self.settings.audio = False
            self.toast_text("未找到系统声音（WASAPI loopback）设备")
        self.refresh()

    def toggle_camera(self):
        if self.recording or self._finalizing:
            return
        if self.cam_enabled:
            self.cam_enabled = False
            self.refresh()
            return
        if not self.cam_devices_cache:
            ff = self._ffmpeg

            def work():
                self.cam_listed.emit(recmod.list_video_devices(ff))

            threading.Thread(target=work, daemon=True).start()
            return
        self.cam_device = self.cam_devices_cache[0]
        self.cam_enabled = True
        self.refresh()

    def _on_cam_listed(self, devices: list):
        self.cam_devices_cache = list(devices)
        if not devices:
            self.toast_text("未检测到摄像头设备")
            return
        self.cam_device = devices[0]
        self.cam_enabled = True
        self.refresh()

    # ---------- snip ----------
    def start_snip(self):
        # 参考 X-13-13：录制中也能截图，录制链路不受影响
        self.hide()
        QTimer.singleShot(180, self._snip_begin)

    def _snip_begin(self):
        self.snip = SnipOverlay(self._snip_done, self._snip_cancel)
        self.snip.show_overlay()

    def _restore_after_snip(self):
        self.snip = None
        self.show()
        self.raise_()
        self.activateWindow()

    def _snip_done(self, crop: QPixmap, rect: QRect):
        try:
            name = "Al_16606_截图_" + datetime.now().strftime("%H%M%S") + ".png"
            os.makedirs(self.settings.save_path, exist_ok=True)
            path = os.path.join(self.settings.save_path, name)
            crop.save(path, "PNG")
            # 保存位置在设置里已经选好，截图成功不再弹路径提示
        except Exception as e:
            self.toast_text(f"截图失败：{e}")
        self._restore_after_snip()

    def _snip_cancel(self):
        self._restore_after_snip()

    # ---------- recording ----------
    def toggle_record(self):
        if self._finalizing:
            self.toast_text("上一段视频正在合并，请稍候…", 3000)
            return
        if self.recording:
            self.stop_recording()
        else:
            self.start_recording()

    def _monitor_rect(self) -> tuple[int, int, int, int]:
        screens = QGuiApplication.screens()
        idx = min(max(0, self.settings.monitor_index), len(screens) - 1) if screens else 0
        if not screens:
            return 0, 0, 1920, 1080
        scr = screens[idx]
        g = scr.geometry()
        dpr = scr.devicePixelRatio() or 1.0
        x = int(round(g.x() * dpr))
        y = int(round(g.y() * dpr))
        w = int(round(g.width() * dpr))
        h = int(round(g.height() * dpr))
        w -= w % 2
        h -= h % 2
        return x, y, max(2, w), max(2, h)

    def _audio_filters(self, s) -> str:
        # 断电版的音频滤镜链（按输入类型 + 降噪/高通/压缩 + 音量）
        f = ['equalizer=f=50:t=o:w=1:g=-20', 'equalizer=f=100:t=o:w=1:g=-15',
             'equalizer=f=60:t=o:w=1:g=-20', 'equalizer=f=120:t=o:w=1:g=-15']
        if s.highpass:
            f.append('highpass=f=150' if s.audio_type == '内置麦' else 'highpass=f=80')
        gain = s.audio_gain / 100.0
        if abs(gain - 1.0) > 1e-6:
            f.append('volume=%.2f' % gain)
        if s.audio_type == '外置麦':
            f += ['equalizer=f=100:width_type=o:w=1.5:g=1',
                  'equalizer=f=3000:width_type=o:w=2.0:g=2',
                  'equalizer=f=8000:width_type=h:w=0.5:g=2']
        elif s.audio_type == '内置麦':
            f += ['equalizer=f=200:width_type=o:w=2.0:g=-2',
                  'equalizer=f=2500:width_type=o:w=2.5:g=4',
                  'equalizer=f=6000:width_type=h:w=1.0:g=5',
                  'equalizer=f=10000:width_type=h:w=0.5:g=3']
        else:
            f += ['equalizer=f=80:width_type=o:w=1.5:g=1',
                  'equalizer=f=3000:width_type=o:w=2.0:g=1']
        if s.denoise:
            f.append('afftdn=nr=70:nf=-40:tn=1' if s.audio_type == '内置麦'
                     else 'afftdn=nr=45:nf=-35:tn=1')
        if s.compress:
            f += ['acompressor=threshold=-20dB:ratio=4:attack=5:release=50:makeup=1',
                  'alimiter=limit=-1dB']
        return ','.join(f)

    def start_recording(self):
        debug_log(f"start_recording: recording={self.recording} ffmpeg={self._ffmpeg!r}")
        if self.recording or self._finalizing:
            if self._finalizing:
                self.toast_text("上一段视频正在合并，请稍候…", 3000)
            return
        if not self._ffmpeg:
            self.toast_text("ffmpeg 未就绪，无法录制")
            debug_log("start_recording: no ffmpeg")
            return
        if not (self._ffmpeg_checked and self._hw_checked):
            self._start_when_ready = True
            self.toast_text("正在检测硬件编码，完成后自动开始录制…", 3200)
            return
        s = self.settings
        s.reconcile()
        s.fps = recmod.normalize_fps(s.fps)
        rect = self._monitor_rect()
        out_w, out_h = RES_LIST[s.res_index][0], RES_LIST[s.res_index][1]
        if not out_w or not out_h:
            out_w, out_h = rect[2], rect[3]
        kbps = recmod.FIXED_BITRATE_KBPS
        ext = "webm" if s.container == "webm" else "mp4"
        os.makedirs(s.save_path, exist_ok=True)
        base = "Al_16606_" + datetime.now().strftime("%Y%m%d_%H%M%S")
        out = os.path.join(s.save_path, f"{base}.{ext}")
        guard.remember_output_dir(s.save_path)
        work_dir = guard.work_dir_path(s.save_path, base)
        try:
            os.makedirs(work_dir, exist_ok=True)
        except OSError:
            pass
        self._work_dir = str(work_dir)
        final, staging = guard.plan_recording(
            out, session=self._session, work_dir=work_dir)

        use_audio = bool(s.audio) and self._audio_ok
        if s.audio and not use_audio:
            self.toast_text("未找到系统声音设备，本段只录画面")

        recorder = recmod.Recorder(self._ffmpeg, self._hw, s.capture_mode)
        # V01/光速同款实时音轨：先建立音频 TCP 监听，FFmpeg 启动后由 AudioFeeder
        # 直接灌入 s16le PCM；同一个 MP4 边录边封装，不再等停止后再合并。
        audio_feeder = None
        audio_port = None
        if use_audio:
            try:
                audio_feeder = audio_engine.AudioFeeder()
                audio_port = audio_feeder.create_listener()
                debug_log(f"live audio listener port={audio_port}")
            except Exception as e:
                debug_log("audio feeder listener failed: " + repr(e))
                if audio_feeder is not None:
                    try:
                        audio_feeder.stop()
                    except Exception:
                        pass
                audio_feeder = None
                audio_port = None
        try:
            args = recorder.build_args(
                rect=rect, out_w=out_w, out_h=out_h, fps=s.fps,
                bitrate_kbps=kbps, codec=s.codec, container=s.container,
                audio_port=audio_port, out_path=str(staging),
                pix_fmt=s.pix_fmt, screen_index=s.monitor_index,
                audio_codec="AAC",
            )
        except Exception as e:
            import traceback
            debug_log("build args error: " + traceback.format_exc())
            if audio_feeder is not None:
                try:
                    audio_feeder.stop()
                except Exception:
                    pass
            guard.abandon_recording(final, staging)
            guard.cleanup_work_dir(work_dir)
            self.toast_text(f"无法开始录制：{e}", 5000)
            return
        self._ffmpeg_cmd = " ".join(args)
        debug_log("cmd: " + self._ffmpeg_cmd)
        debug_log(
            f"capture backend: {recorder.capture_backend} (mode={s.capture_mode})"
        )
        t0 = time.monotonic()
        self._wav_t0 = t0
        try:
            ok, err = recorder.start(args, str(staging))
        except Exception as e:
            import traceback
            debug_log("start error: " + traceback.format_exc())
            ok, err = False, str(e)
        if not ok:
            debug_log(f"spawn failed: {err}")
            if audio_feeder is not None:
                try:
                    audio_feeder.stop()
                except Exception:
                    pass
            guard.abandon_recording(final, staging)
            guard.cleanup_work_dir(work_dir)
            self.toast_text(f"启动 ffmpeg 失败：{err}")
            return
        if recorder.capture_backend == recmod.CAPTURE_GDI:
            self.toast_text("未检测到 GPU，使用 GDI 兼容采集", 3600)
        try:
            if recorder.proc is not None:
                guard.update_pending(str(final), ffmpeg_pid=recorder.proc.pid)
        except Exception:
            pass
        self._wav_path = ""
        self._wav_rec = None
        if audio_feeder is not None:
            try:
                audio_feeder.launch(
                    t0, True, s.audio_gain / 100.0,
                    video_origin=lambda r=recorder: float(
                        getattr(r, "video_origin_at", 0.0) or 0.0))
                self.feeder = audio_feeder
                debug_log("live audio feeder started")
            except Exception as e:
                debug_log("audio feeder launch failed: " + repr(e))
                try:
                    audio_feeder.stop()
                except Exception:
                    pass
                try:
                    recorder.stop(timeout=5.0)
                except Exception:
                    pass
                guard.abandon_recording(final, staging)
                guard.cleanup_work_dir(work_dir)
                self.toast_text("实时音频启动失败，录制已中止", 5000)
                return
        if use_audio:
            try:
                import duandian_audio
                self._wav_path = os.path.join(
                    str(work_dir), Path(final).stem + ".wav")
                # 与 v7 相同的音频逻辑：soundcard loopback + Al_16606 DSP(BBE/音量/限幅)
                self._wav_rec = duandian_audio.WavLoopbackRecorder(
                    self._wav_path, t0, True, s.audio_gain / 100.0)
                self._wav_rec.start()
            except Exception as e:
                debug_log("wav recorder failed: " + repr(e))
                self._wav_rec = None
                self._wav_path = ""
        try:
            guard.update_pending(
                str(final),
                wav_path=str(self._wav_path) if use_audio else "",
                wav_t0=float(t0) if use_audio else 0.0,
                audio_codec=s.audio_codec,
                cursor_track=bool(s.cursor_track),
                audio_expected=bool(
                    use_audio and (self.feeder is not None or self._wav_rec is not None)),
            )
        except Exception:
            pass
        self.recorder = recorder
        self._output = str(final)
        self._final = str(final)
        self._staging = str(staging)
        self._fsync_watcher = guard.FsyncWatcher(staging)
        self._fsync_watcher.start()
        self.recording = True
        self._record_start = 0.0
        self._record_spawn_at = time.monotonic()
        self._trace_path = os.path.join(
            str(work_dir), Path(final).stem + ".camtrace.jsonl")
        self._rec_cfg = {
            "base": base, "ext": ext, "out_w": out_w, "out_h": out_h,
            "fps": s.fps, "kbps": kbps, "codec": s.codec, "container": s.container,
            "cursor_track": s.cursor_track, "w_zoom": s.w_zoom,
            "session": self._session,
            "audio_codec": s.audio_codec,
            "audio_live": bool(self.feeder is not None),
            "audio_filters": "",
            "capture_mode": s.capture_mode,
            "capture_backend": recorder.capture_backend,
            "work_dir": str(work_dir),
        }
        self.timer.start()
        self._cursor_job_path = ""
        self._cursor_shift_saved = False
        self._audio_timing_saved = False
        self._cursor_heartbeat_at = 0.0
        if s.cursor_track or s.w_zoom:
            self._tracker = cursor_tracker.CursorTracker(
                cursor_tracker.ScreenRect(rect[0], rect[1], rect[2], rect[3]),
                self._trace_path, w_zoom=s.w_zoom, quiet=False)
            self._tracker.start()
            try:
                # 光速机制 6：任务一开始就持久化，崩溃后启动可续跑光标版。
                self._cursor_job_path = cursor_recovery.record_start(
                    self._output, self._trace_path, self._rec_cfg, self._hw,
                    bool(s.cursor_track),
                    tracker_started_at=float(
                        getattr(self._tracker, "started_at", 0.0) or 0.0),
                    work_dir=str(work_dir))
            except Exception as e:
                debug_log("cursor descriptor failed: " + repr(e))
                self._cursor_job_path = ""
        self.panel.cancel_btn.setText("停止")
        self.bar._set_recording(True)
        self.bar.set_time("● 00:00")
        self.refresh_status()
        if self.cam_enabled:
            self._start_camera_capture(base)
        debug_log(f"recording started: {out}")
        # 启动录制后保持控制条界面；只有用户主动点最小化才收起成小条并启用键鼠锁定。

    def _start_camera_capture(self, base: str):
        if not self.cam_enabled or not self.cam_device:
            return
        wr = recmod.WebcamRecorder(self._ffmpeg)
        path = os.path.join(self.settings.save_path, f"{base}_摄像头.mp4")
        ok, err = wr.start(self.cam_device, path)
        if ok:
            self.cam_recorder = wr
        else:
            self.toast_text(f"摄像头启动失败：{err}")

    def _stop_camera_capture(self):
        wr = self.cam_recorder
        self.cam_recorder = None
        if wr is not None:
            threading.Thread(target=wr.stop, daemon=True).start()

    def stop_recording(self, crashed: bool = False, keep_lock: bool = False,
                       auto_resume: bool = False):
        if not self.recording:
            return
        self.recording = False
        was_locked = self._record_locked
        if not keep_lock:
            self._release_input_lock()
            self._auto_resume_pending = False
            if self._auto_resume_timer is not None:
                self._auto_resume_timer.stop()
            self._auto_resume_count = 0
            if was_locked and self.collapsed:
                self.expand()
        elif auto_resume:
            self._auto_resume_pending = True
            self._auto_hooks_ready = False
            if self._auto_resume_timer is not None:
                self._auto_resume_timer.start()
        else:
            self._auto_resume_pending = False
            if self._auto_resume_timer is not None:
                self._auto_resume_timer.stop()
        self.timer.stop()
        if self._fsync_watcher is not None:
            self._fsync_watcher.halt()
            self._fsync_watcher = None
        # 音频不在这里提前停：等 Recorder 发出「视频停止」信号的同一刻，
        # 通过 audio_stop 回调与画面一起收尾，避免音轨短几十/上百毫秒。
        feeder = self.feeder
        self.feeder = None
        recorder = self.recorder
        self.recorder = None
        staging = self._staging
        final = self._final
        wav_rec = self._wav_rec
        wav_path = self._wav_path
        self._wav_rec = None
        self._wav_path = ""
        audio_codec = self._rec_cfg.get("audio_codec", "AAC")
        audio_expected = bool(
            self._rec_cfg.get("audio_live") or (wav_rec is not None and wav_path))
        wav_t0 = getattr(self, "_wav_t0", 0.0)
        first_frame_at = float(getattr(recorder, "first_frame_at", 0.0) or 0.0) if recorder is not None else 0.0
        video_origin_at = float(getattr(recorder, "video_origin_at", 0.0) or 0.0) if recorder is not None else 0.0
        timeline_origin = video_origin_at or first_frame_at
        tracker = self._tracker
        self._tracker = None
        trace = []
        if tracker is not None:
            try:
                tracker.stop()
                trace = list(tracker.shots)
            except Exception:
                pass
        # 轨迹时间以 tracker 启动为 0；视频时间以真实视频 0 点（wallclock
        # 首帧时刻）为 0，而不是比它晚数百毫秒的编码首帧日志。
        # 与原版 render.rs 一样，把时间轴平移量传给光标版渲染。
        self._rec_cfg["time_shift_ms"] = 0.0
        if tracker is not None and timeline_origin:
            t0 = float(getattr(tracker, "started_at", 0.0) or 0.0)
            if t0 > 0.0:
                self._rec_cfg["time_shift_ms"] = (timeline_origin - t0) * 1000.0
        if timeline_origin:
            self._rec_cfg["duration_s"] = max(1.0, time.monotonic() - timeline_origin)
        if (not self._audio_timing_saved and timeline_origin and wav_t0 and final):
            try:
                guard.update_pending(
                    str(final),
                    audio_lead_s=max(0.0, timeline_origin - float(wav_t0)),
                    video_origin_at=timeline_origin)
                self._audio_timing_saved = True
            except Exception:
                pass
        if self._cursor_job_path:
            try:
                cursor_recovery.update_fields(
                    self._cursor_job_path, by_path=True,
                    time_shift_ms=float(self._rec_cfg.get("time_shift_ms", 0.0)),
                    duration_s=float(self._rec_cfg.get("duration_s", 0.0) or 0.0),
                    shots=list(trace))
            except Exception:
                pass
        self._stop_camera_capture()
        cfg = dict(self._rec_cfg)
        # 停止录制后合并/校验放到后台线程，界面不卡死；最终结果通过信号回主线程。
        self._finalizing = True
        self._finalize_ctx = {
            "final": final,
            "staging": staging,
            "audio_expected": audio_expected,
            "trace": trace,
            "cfg": cfg,
            "crashed": bool(crashed),
        }
        self.refresh()
        self.bar.set_time("")
        self.toast_text("正在收尾与校验音频/视频，请稍候…", 3600000)
        try:
            guard.update_pending(
                str(final),
                wav_path=str(wav_path) if audio_expected else "",
                audio_codec=audio_codec,
                audio_expected=audio_expected,
            )
        except Exception:
            pass

        def work():
            code, tail = (None, "")
            ok, reason = False, ""
            try:
                if recorder is not None:
                    def _stop_audio(_f=feeder):
                        if _f is not None:
                            try:
                                _f.stop()
                            except Exception:
                                pass
                    code, tail = recorder.stop(audio_stop=_stop_audio)
                elif feeder is not None:
                    try:
                        feeder.stop()
                    except Exception:
                        pass
                if wav_rec is not None:
                    try:
                        wav_rec.stop()
                    except Exception:
                        pass
                if staging and os.path.isfile(staging):
                    has_audio = False
                    try:
                        info = guard.probe(self._ffmpeg, staging)
                        has_audio = bool(info and info[3])
                    except Exception:
                        has_audio = False
                    # 实时双轨已经把 AAC 音轨写进 MP4；只有没音轨时才回退到
                    # 旧 WAV 对齐+合并路径。强杀后已写入的音轨也会留在 staging 中。
                    if (audio_expected or (wav_path and os.path.isfile(wav_path))) and not has_audio:
                        def _mux_started(pid):
                            try:
                                guard.update_pending(
                                    str(final), mux_pid=int(pid),
                                    mux_started=guard.now_ms(),
                                )
                            except Exception:
                                pass

                        aligned = ""
                        wav_for_mux = wav_path
                        try:
                            if timeline_origin and wav_t0:
                                aligned = _align_audio_to_video(
                                    self._ffmpeg, wav_path, staging,
                                    timeline_origin, wav_t0)
                                if aligned:
                                    wav_for_mux = aligned
                                    debug_log(
                                        f"audio aligned: lead={timeline_origin - wav_t0:.3f}s")
                            mux_ok, mux_reason = guard.ensure_audio(
                                self._ffmpeg, staging, wav_for_mux, audio_codec,
                                on_start=_mux_started,
                            )
                        finally:
                            if aligned:
                                try:
                                    os.remove(aligned)
                                except OSError:
                                    pass
                        try:
                            guard.update_pending(str(final), mux_pid=0)
                        except Exception:
                            pass
                        if not mux_ok:
                            ok, reason = False, f"音轨合并失败：{mux_reason}"
                        else:
                            ok, reason = guard.finish_recording(
                                self._ffmpeg, final, staging,
                                require_audio=audio_expected,
                            )
                    else:
                        ok, reason = guard.finish_recording(
                            self._ffmpeg, final, staging,
                            require_audio=audio_expected,
                        )
                elif final and os.path.isfile(final):
                    ok = os.path.getsize(final) > 100_000
                else:
                    ok, reason = False, "录制文件不存在"
                if ok and wav_path:
                    try:
                        os.remove(wav_path)
                    except OSError:
                        pass
            except Exception as e:
                ok, reason = False, repr(e)
            size = os.path.getsize(final) if final and os.path.exists(final) else 0
            debug_log(
                f"recording finalized: code={code} ok={ok} reason={reason} "
                f"size={size} out={final} tail={tail[-500:]}"
            )
            try:
                guard.log(
                    f"finalize ok={ok} code={code} reason={reason or '-'} "
                    f"tail={tail[-300:]!r}"
                )
            except Exception:
                pass
            self._finalize_ctx.update({"tail": tail, "size": size})
            self.finalize_done.emit(bool(ok), str(reason))

        self._finalize_thread = threading.Thread(
            target=work, name="finalize-record", daemon=True,
        )
        self._finalize_thread.start()

    def _on_finalize_done(self, ok: bool, reason: str):
        ctx = self._finalize_ctx or {}
        self._finalize_ctx = {}
        self._finalizing = False
        self._finalize_thread = None
        self._staging = ""
        final = ctx.get("final", "") or self._final
        trace = ctx.get("trace") or []
        cfg = ctx.get("cfg") or {}
        tail = ctx.get("tail") or ""
        audio_expected = bool(ctx.get("audio_expected"))
        self.refresh()
        close_after = bool(self._close_after_finalize)
        if ok:
            if cfg.get("cursor_track"):
                # 光标版始终封装：没有按 ~ 时也生成一份无放大的光标版，并显示进度
                self._start_cursor_render(trace)
            else:
                if self._cursor_job_path:
                    try:
                        cursor_recovery.remove_entry(
                            self._cursor_job_path, by_path=True)
                    except Exception:
                        pass
                if getattr(self, "_trace_path", ""):
                    try:
                        os.remove(self._trace_path)
                    except OSError:
                        pass
                if getattr(self, "_work_dir", ""):
                    guard.cleanup_work_dir(self._work_dir)
                self.toast_text("视频已保存" + ("（含音轨）" if audio_expected else ""), 3200)
        else:
            retryable = str(final) in guard.read_pending()
            message = reason or "录制收尾失败"
            if tail and not retryable:
                if getattr(self, "_error_dlg", None) is not None:
                    try:
                        self._error_dlg.close()
                    except Exception:
                        pass
                self._error_dlg = ErrorLogDialog(tail, self)
                self._error_dlg.setModal(False)
                self._error_dlg.show()
            else:
                self.toast_text("录制处理失败：" + message[:120], 6000)
        if close_after:
            self._close_after_finalize = False
            QTimer.singleShot(0, self.close)

    def _on_recovery_ready(self, info):
        info = info if isinstance(info, dict) else {}
        report = info.get("report") or {}
        jobs = list(info.get("cursor_jobs") or [])
        rec = report.get("recovered") or []
        sal = report.get("salvaged") or []
        fail = report.get("failed") or []
        cleaned = int(report.get("cleaned", 0) or 0)
        if not (jobs or rec or sal or fail or cleaned):
            return
        # 光速的启动恢复语义：先报红提示上次进程异常中断，再继续后台封装
        # 光标版；错误提示不阻止恢复任务。
        if jobs:
            msg = f"上次录制异常中断：已恢复 {len(rec)} 个原片；继续封装光标版（{len(jobs)} 个）…"
        elif fail:
            msg = f"上次录制异常中断：{len(fail)} 个文件校验失败，已隔离"
        elif sal:
            msg = f"上次录制异常中断：已抢救 {len(sal)} 个可播文件"
        else:
            msg = "上次录制异常中断：已恢复原片/清理残留"
        self.toast_text(msg, 8000, error=True)
        for job in jobs:
            try:
                self._start_cursor_render(None, desc=job, recovered=True)
            except Exception:
                pass

    # ---------- cursor trace / tracked version ----------

    def _start_cursor_render(self, trace, desc=None, recovered=False):
        """启动光标版渲染；desc 为崩溃恢复任务，正常录制时取自当前配置。"""
        if desc:
            src = str(desc.get("src") or "")
            dst = str(desc.get("dst") or cursor_recovery.output_path_for(src))
            trace_path = str(
                desc.get("trace_path") or cursor_recovery.trace_path_for(src))
            cfg = {
                "out_w": int(desc.get("out_w", 0) or 0),
                "out_h": int(desc.get("out_h", 0) or 0),
                "fps": int(desc.get("fps", recmod.FIXED_FPS)),
                "kbps": int(desc.get("bitrate_kbps",
                                     recmod.FIXED_BITRATE_KBPS)),
                "codec": "h264",
                "container": "mp4",
                "w_zoom": bool(desc.get("w_zoom", True)),
                "cursor_track": True,
                "time_shift_ms": float(desc.get("time_shift_ms", 0.0) or 0.0),
                "duration_s": float(desc.get("duration_ms", 0) or 0) / 1000.0,
            }
            hw = str(desc.get("hw") or self._hw or "software")
            work_dir = str(desc.get("work_dir") or "")
            descriptor_path = str(
                desc.get("descriptor_path")
                or cursor_recovery.job_path_for(src))
            fallback_shots = list(desc.get("shots") or [])
        else:
            src = self._output
            cfg = dict(self._rec_cfg)
            work_dir = str(getattr(self, "_work_dir", "") or "")
            ext = cfg.get("ext", "mp4")
            dst = os.path.join(os.path.dirname(src),
                               f"{Path(src).stem}_光标版.{ext}")
            trace_path = self._trace_path
            fallback_shots = list(trace) if trace else []
            hw = self._hw
            if work_dir:
                fallback_desc = os.path.join(
                    work_dir, Path(src).stem + cursor_recovery.JOB_SUFFIX)
            else:
                fallback_desc = cursor_recovery.job_path_for(src)
            descriptor_path = self._cursor_job_path or fallback_desc
            self._cursor_job_path = descriptor_path
            try:
                existing = cursor_recovery.read_entry(descriptor_path)
                if existing:
                    cursor_recovery.update_fields(
                        descriptor_path, by_path=True,
                        time_shift_ms=float(cfg.get("time_shift_ms", 0.0) or 0.0))
                else:
                    descriptor_path = cursor_recovery.record_start(
                        src, trace_path, cfg, hw,
                        bool(cfg.get("cursor_track", True)),
                        time_shift_ms=float(cfg.get("time_shift_ms", 0.0) or 0.0),
                        work_dir=work_dir)
                    self._cursor_job_path = descriptor_path
            except Exception:
                descriptor_path = ""
        if not src or not os.path.isfile(src):
            if not recovered:
                self.toast_text("找不到原片，无法生成光标版", 5000)
            return
        guard.remember_output_dir(os.path.dirname(src))
        if work_dir:
            staging = str(Path(work_dir) / (
                Path(dst).stem + ".building" + Path(dst).suffix))
        else:
            staging = str(guard.staging_path(dst))
        self._last_tracked = dst
        state = guard.ensure_state_dir()
        job_dir = state / "render-jobs"
        job_dir.mkdir(parents=True, exist_ok=True)
        job_path = job_dir / f"cursor-{os.getpid()}-{guard.now_ms()}.json"
        log_path = str(state / "cursor_render.log")
        job = {
            "ffmpeg": self._ffmpeg,
            "src": src,
            "dst": dst,
            "staging": staging,
            "out_w": int(cfg.get("out_w", 1920)),
            "out_h": int(cfg.get("out_h", 1080)),
            "fps": int(cfg.get("fps", recmod.FIXED_FPS)),
            "bitrate_kbps": int(cfg.get("kbps", recmod.FIXED_BITRATE_KBPS)),
            "codec": str(cfg.get("codec", "h264")),
            "container": str(cfg.get("container", "mp4")),
            "hw": hw,
            "trace_path": trace_path,
            "w_zoom": bool(cfg.get("w_zoom", True)),
            "time_shift_ms": float(cfg.get("time_shift_ms", 0.0)),
            "shots": fallback_shots,
            "pending_descriptor": descriptor_path,
            "work_dir": work_dir,
            "log_path": log_path,
        }
        # 预计成品字节数 = 码率(kbps) × 时长(s) / 8，供进度百分比估算（与原版一致）
        expect_bytes = 1
        try:
            dur_s = float(cfg.get("duration_s", 0.0) or 0.0)
            if dur_s <= 0.0:
                info = guard.probe(self._ffmpeg, src)
                dur_s = float(info[0]) / 1000.0 if info and info[0] else 1.0
            kbps = max(1, int(cfg.get("kbps", recmod.FIXED_BITRATE_KBPS)))
            expect_bytes = max(1, int(kbps * 1000.0 / 8.0 * max(1.0, dur_s)))
        except Exception:
            expect_bytes = 1
        try:
            log_start = os.path.getsize(log_path) if os.path.isfile(log_path) else 0
        except OSError:
            log_start = 0

        # 光速机制 9：同一光标版只允许一个渲染进程；独立进程被杀后系统
        # 自动释放锁，下一次启动会继续。
        probe_lock = guard.acquire_render_lock(dst)
        if probe_lock is None:
            if not recovered:
                self.toast_text("光标版仍在渲染中，请稍候…", 3500)
            return
        probe_lock.release()
        try:
            job_path.write_text(json.dumps(job, ensure_ascii=False, indent=2),
                                encoding="utf-8")
            if getattr(sys, "frozen", False):
                cmd = [sys.executable, "--render-job", str(job_path)]
            else:
                cmd = [sys.executable,
                       os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py"),
                       "--render-job", str(job_path)]
            with open(log_path, "ab") as logf:
                subprocess.Popen(
                    cmd, stdin=subprocess.DEVNULL, stdout=logf, stderr=logf,
                    creationflags=recmod.CREATE_NO_WINDOW,
                )
            self._begin_render_watch(
                dst, expect_bytes, log_path, log_start,
                staging=staging, work_dir=work_dir)
            if not recovered:
                self.toast_text("已保存原片；光标版后台渲染中", 3500)
        except Exception as e:
            if not recovered:
                self.toast_text(f"光标版渲染启动失败：{str(e)[:100]}", 5000)

    def _begin_render_watch(self, out: str, expect_bytes: int,
                            log_path: str = "", log_start: int = 0,
                            staging: str = "", work_dir: str = ""):
        self._render_watch = {
            "out": out,
            "start": time.monotonic(),
            "expect_bytes": max(1, int(expect_bytes)),
            "log_path": log_path,
            "log_start": int(log_start or 0),
            "staging": staging,
            "work_dir": work_dir,
        }
        self._render_spin_idx = 0
        self.render_progress.set_progress(0.0, 0, 0.0, 0)
        self._sync_render_progress_visibility()
        self._render_watch_timer.start()

    def _sync_render_progress_visibility(self):
        if not hasattr(self, "render_progress"):
            return
        show = bool(self._render_watch) and not self.collapsed
        if show:
            self.render_progress.show()
        else:
            self.render_progress.hide()
        self._layout_window()

    def _finish_render_watch(self, success: bool, message: str = ""):
        w = self._render_watch
        self._render_watch = None
        self._render_watch_timer.stop()
        if hasattr(self, "render_progress"):
            self.render_progress.hide()
            self._layout_window()
        if success:
            wd = str(w.get("work_dir") or "") if w else ""
            if wd:
                guard.cleanup_work_dir(wd)
            name = os.path.basename(str(w.get("out", ""))) if w else ""
            self.toast_text("光标版已完成" + (f"：{name}" if name else ""), 4200)
        else:
            self.toast_text(message or "光标版渲染失败（未产生文件）", 5000)

    def _tick_render_progress(self):
        w = self._render_watch
        if not w:
            self._render_watch_timer.stop()
            return
        out = str(w.get("out", ""))
        try:
            cur = os.path.getsize(
                str(w.get("staging") or guard.staging_path(out)))
        except OSError:
            cur = 0
        elapsed = time.monotonic() - float(w.get("start", time.monotonic()))
        if os.path.isfile(out):
            self._finish_render_watch(True)
            return
        lp = str(w.get("log_path") or "")
        if lp:
            try:
                size = os.path.getsize(lp)
                start = int(w.get("log_start", 0) or 0)
                if size > start:
                    with open(lp, "rb") as f:
                        f.seek(start)
                        chunk = f.read(8192)
                    if b"FAIL " in chunk:
                        self._finish_render_watch(False, "光标版渲染失败")
                        return
            except OSError:
                pass
        if cur == 0 and elapsed > 60.0:
            self._finish_render_watch(False, "光标版渲染失败（未产生文件）")
            return
        expect = max(1, int(w.get("expect_bytes", 1) or 1))
        pct = min(99.0, max(0.0, cur * 100.0 / expect))
        self._render_spin_idx = (self._render_spin_idx + 1) % len(RenderProgress.SPIN)
        self.render_progress.set_progress(pct, cur, elapsed, self._render_spin_idx)
        if not self.render_progress.isVisible() and not self.collapsed:
            self._sync_render_progress_visibility()

    def _on_cursor_done(self, path: str):
        pass

    def _on_cursor_fail(self, msg: str):
        self.toast_text(f"光标版渲染失败：{str(msg)[:120]}", 5000)

    def _tick(self):
        if not self.recording:
            return
        if self.recorder is None or not self.recorder.running:
            if self._record_locked and not self._finalizing:
                self._handle_unexpected_recorder_exit()
            else:
                self.stop_recording(crashed=True)
            return
        if not self._record_start:
            ff = float(getattr(self.recorder, "video_origin_at", 0.0) or 0.0)
            if not ff:
                ff = float(getattr(self.recorder, "first_frame_at", 0.0) or 0.0)
            if ff:
                # 以首帧到达时间作为录制计时起点，避免界面秒数与成片时长不一致。
                self._record_start = ff
            elif self._record_spawn_at and time.monotonic() - self._record_spawn_at > 3.0:
                self._record_start = self._record_spawn_at
            else:
                self.bar.set_time("● 00:00")
                return
        if self._cursor_job_path and not self._cursor_shift_saved:
            ff_now = float(getattr(self.recorder, "video_origin_at", 0.0) or 0.0)
            if not ff_now:
                ff_now = float(getattr(self.recorder, "first_frame_at", 0.0) or 0.0)
            t_track = float(getattr(self._tracker, "started_at", 0.0) or 0.0) \
                if self._tracker is not None else 0.0
            if ff_now and t_track:
                try:
                    shift = (ff_now - t_track) * 1000.0
                    cursor_recovery.update_fields(
                        self._cursor_job_path, by_path=True, time_shift_ms=shift)
                    self._rec_cfg["time_shift_ms"] = shift
                    self._cursor_shift_saved = True
                except Exception:
                    pass
        if (not self._audio_timing_saved and self._wav_t0 and self._final):
            origin_now = float(getattr(self.recorder, "video_origin_at", 0.0) or 0.0)
            if not origin_now:
                origin_now = float(getattr(self.recorder, "first_frame_at", 0.0) or 0.0)
            if origin_now:
                try:
                    lead = max(0.0, origin_now - float(self._wav_t0))
                    guard.update_pending(
                        str(self._final), audio_lead_s=lead,
                        video_origin_at=origin_now)
                    self._rec_cfg["audio_lead_s"] = lead
                    self._audio_timing_saved = True
                except Exception:
                    pass
        if (self._cursor_job_path and self._tracker is not None
                and self._rec_cfg.get("cursor_track")):
            now_hb = time.monotonic()
            if now_hb - self._cursor_heartbeat_at >= 1.0:
                try:
                    cursor_recovery.update_fields(
                        self._cursor_job_path, by_path=True,
                        shots=list(self._tracker.shots))
                    self._cursor_heartbeat_at = now_hb
                except Exception:
                    pass
        secs = int(time.monotonic() - self._record_start)
        self.bar.set_time(f"● {secs // 60:02d}:{secs % 60:02d}")

    def _on_audio_failed(self, msg: str):
        self.toast_text(msg, 4200)

    # ---------- lifecycle ----------
    def close_app(self):
        self.close()

    def closeEvent(self, event):
        self._release_input_lock()
        if self.recording:
            self._close_after_finalize = True
            self.stop_recording()
            event.ignore()
            self.toast_text("正在保存并合并视频，完成后自动关闭…", 4000)
            return
        if self._finalizing:
            self._close_after_finalize = True
            event.ignore()
            self.toast_text("正在合并音频与视频，完成后自动关闭…", 4000)
            return
        # 先杀掉仍在跑的光标版渲染 ffmpeg，否则 onefile 临时目录删不掉会弹 Warning
        for proc in list(self._render_procs):
            try:
                proc.kill()
            except Exception:
                pass
            try:
                proc.wait(timeout=2)
            except Exception:
                pass
        self._render_procs.clear()
        wr = self.cam_recorder
        self.cam_recorder = None
        if wr is not None:
            try:
                wr.stop(timeout=3.0)
            except Exception:
                pass
        try:
            self._save_settings()
        except Exception:
            pass
        event.accept()


# ---------------------------------------------------------------------------
# stylesheet
# ---------------------------------------------------------------------------
STYLE = f"""
QWidget {{
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    color: {TEXT};
}}
QFrame#bar {{
    background: transparent;
    border: none;
}}
QPushButton#screen {{
    background-color: rgba(255, 255, 255, 0.06);
    border: none;
    border-radius: 21px;
    padding: 0 16px;
    color: {TEXT};
    font-size: 15px;
}}
QPushButton#screen:hover {{ background-color: rgba(255, 255, 255, 0.10); }}
QPushButton#screen[attention="true"] {{
    background-color: rgba(10, 132, 255, 0.16);
    color: #74b9ff;
}}
QPushButton#icon {{
    background: transparent;
    border: none;
    border-radius: 20px;
    font-size: 18px;
    color: {MUTED};
}}
QPushButton#icon:hover {{ background-color: rgba(255, 255, 255, 0.08); }}
QPushButton#icon[active="true"] {{
    background-color: rgba(255, 255, 255, 0.10);
    color: {TEXT};
}}
QPushButton#record {{
    background-color: #ffffff;
    color: #000000;
    border: none;
    border-radius: 24px;
    font-size: 16px;
}}
QPushButton#record:hover {{ background-color: #f0f0f0; }}
QPushButton#record[recording="true"] {{
    background-color: {RED};
    color: #ffffff;
}}
QPushButton#chrome {{
    background: transparent;
    border: none;
    color: {MUTED};
    font-size: 15px;
}}
QPushButton#chrome:hover {{ color: {TEXT}; }}
QFrame#panel {{
    background: transparent;
    border: none;
}}
QFrame#row {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {ROW_LINE};
    border-radius: 6px;
}}
QFrame#row:hover {{ background-color: rgba(255, 255, 255, 0.035); }}
QFrame#popupRoot {{ background: transparent; }}
QFrame#popupCard {{
    background-color: #34343a;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 10px;
}}
QFrame#popupItem {{ background: transparent; border-radius: 6px; }}
QFrame#popupItem:hover {{ background-color: rgba(255, 255, 255, 0.08); }}
QPushButton#cancel {{
    background-color: rgba(255, 255, 255, 0.06);
    border: none;
    border-radius: 8px;
    color: #cccccc;
    font-size: 14px;
}}
QPushButton#cancel:hover {{ background-color: rgba(255, 255, 255, 0.10); }}
QPushButton#apply {{
    background-color: {BLUE};
    border: none;
    border-radius: 8px;
    color: #ffffff;
    font-size: 14px;
    font-weight: 600;
}}
QPushButton#apply:hover {{ background-color: #2b95ff; }}
QLabel#toast {{
    background-color: rgba(0, 0, 0, 0.86);
    border-radius: 12px;
    padding: 7px 14px;
    font-size: 12px;
    color: {TEXT};
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: #3a3a3f;
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {BLUE};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
    background: #ffffff;
}}
"""
