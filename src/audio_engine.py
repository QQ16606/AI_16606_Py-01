# -*- coding: utf-8 -*-
# =============================================================================
# Al_16606 源码 — GPLv3 + 商业授权双许可（见 LICENSE 与 COMMERCIAL.md）
# Copyright (c) 2026 Al_16606 author. All rights reserved.
# 默认 GPL-3.0-or-later：允许商业使用与收费；对外分发衍生作品必须以 GPLv3
# 公开完整源码、禁止闭源。闭源商用须单独取得书面商业授权（见 COMMERCIAL.md）。
# SPDX-License-Identifier: GPL-3.0-or-later
# =============================================================================
"""
WASAPI loopback audio capture + BBEE/Limiter DSP, exactly mirroring the
ProStream (AI_16606) audio chain:

    loopback (system sound, 48 kHz stereo)
        -> lowshelf 80 Hz +2 dB
        -> peaking 3000 Hz +2 dB Q=1
        -> highshelf 5000 Hz +4 dB
        -> gain (0..200 %)
        -> limiter (-2 dB, 20:1, attack 1 ms, release 100 ms)
        -> s16le stereo -> ffmpeg TCP input (muxed into MP4/WebM)

The DSP is a faithful port of ProStream-Rust src/audio.rs, which itself mirrors
the WebAudio graph in the Electron build (setupAudioPipeline).
"""
from __future__ import annotations

import math
import socket
import threading
import time
from typing import Optional

import numpy as np

try:
    import soundcard as sc
except Exception:  # pragma: no cover - only matters on non-Windows
    sc = None


def _dbg(msg: str):
    """Optional startup diagnostics (AL_16606_DEBUG=1)."""
    import os
    if not os.environ.get("AL_16606_DEBUG"):
        return
    try:
        import tempfile
        with open(os.path.join(tempfile.gettempdir(), "al16606_audio.log"), "a",
                  encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass


_dbg(f"import soundcard={sc!r}")

RATE = 48000
CHANNELS = 2
BLOCK_FRAMES = 960  # 20 ms

# ---- 与原版 index.html / audio.rs 一致的参数 ----
BBE_LOW_HZ = 80.0
BBE_LOW_GAIN_DB = 2.0
BBE_MID_HZ = 3000.0
BBE_MID_GAIN_DB = 2.0
BBE_MID_Q = 1.0
BBE_HIGH_HZ = 5000.0
BBE_HIGH_GAIN_DB = 4.0
AUDIO_GAIN_DEFAULT = 1.2
LIMITER_THRESHOLD_DB = -2.0
LIMITER_RATIO = 20.0
LIMITER_ATTACK_S = 0.001
LIMITER_RELEASE_S = 0.1
#: 音频时间轴从「ffmpeg 连上音频端口」开始计，不需要用启动耗时补静音。
AUDIO_PREROLL_TRIM_S = 0.0
#: 与光速 audio.rs 一致：静音补齐的间隙阈值/单次补齐上限/最大前置静音。
AUDIO_GAP_IDLE_S = 0.060
AUDIO_GAP_CHUNK_S = 0.050
AUDIO_PREROLL_LIMIT_S = 5.0
#: 需要时再整体校准的音频延迟；我们的 0 点取 FFmpeg 视频输入首帧的
#: wallclock 时间，因此默认不额外加延迟。
AUDIO_SYNC_DELAY_S = 0.0


class Biquad:
    """RBJ biquad, transposed direct form II, per-channel state (port of audio.rs)."""

    __slots__ = ("b0", "b1", "b2", "a1", "a2", "z1", "z2")

    def __init__(self, b0: float, b1: float, b2: float, a1: float, a2: float):
        self.b0 = b0
        self.b1 = b1
        self.b2 = b2
        self.a1 = a1
        self.a2 = a2
        self.z1 = [0.0, 0.0]
        self.z2 = [0.0, 0.0]

    @classmethod
    def shelf(cls, low: bool, hz: float, gain_db: float, rate: float) -> "Biquad":
        a = 10.0 ** (gain_db / 40.0)
        w = 2.0 * math.pi * hz / rate
        sn, cs = math.sin(w), math.cos(w)
        alpha = sn * 0.5 * math.sqrt(2.0)  # S = 1
        sa = 2.0 * math.sqrt(a) * alpha
        if low:
            b0 = a * ((a + 1.0) - (a - 1.0) * cs + sa)
            b1 = 2.0 * a * ((a - 1.0) - (a + 1.0) * cs)
            b2 = a * ((a + 1.0) - (a - 1.0) * cs - sa)
            a0 = (a + 1.0) + (a - 1.0) * cs + sa
            a1 = -2.0 * ((a - 1.0) + (a + 1.0) * cs)
            a2 = (a + 1.0) + (a - 1.0) * cs - sa
        else:
            b0 = a * ((a + 1.0) + (a - 1.0) * cs + sa)
            b1 = -2.0 * a * ((a - 1.0) + (a + 1.0) * cs)
            b2 = a * ((a + 1.0) + (a - 1.0) * cs - sa)
            a0 = (a + 1.0) - (a - 1.0) * cs + sa
            a1 = 2.0 * ((a - 1.0) - (a + 1.0) * cs)
            a2 = (a + 1.0) - (a - 1.0) * cs - sa
        return cls(b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)

    @classmethod
    def peak(cls, hz: float, gain_db: float, q: float, rate: float) -> "Biquad":
        a = 10.0 ** (gain_db / 40.0)
        w = 2.0 * math.pi * hz / rate
        sn, cs = math.sin(w), math.cos(w)
        alpha = sn / (2.0 * q)
        a0 = 1.0 + alpha / a
        return cls(
            (1.0 + alpha * a) / a0,
            (-2.0 * cs) / a0,
            (1.0 - alpha * a) / a0,
            (-2.0 * cs) / a0,
            (1.0 - alpha / a) / a0,
        )

    def process(self, ch: int, x: float) -> float:
        y = self.b0 * x + self.z1[ch]
        self.z1[ch] = self.b1 * x - self.a1 * y + self.z2[ch]
        self.z2[ch] = self.b2 * x - self.a2 * y
        return y


class AudioDsp:
    """BBEE + gain + limiter (port of AudioDsp in audio.rs)."""

    def __init__(self, rate: float, bbe: bool, gain: float):
        self.bbe = bbe
        self.low = Biquad.shelf(True, BBE_LOW_HZ, BBE_LOW_GAIN_DB, rate)
        self.mid = Biquad.peak(BBE_MID_HZ, BBE_MID_GAIN_DB, BBE_MID_Q, rate)
        self.high = Biquad.shelf(False, BBE_HIGH_HZ, BBE_HIGH_GAIN_DB, rate)
        self.gain = gain if gain > 0.0 else AUDIO_GAIN_DEFAULT
        self.env = 1.0
        self.attack = math.exp(-1.0 / (LIMITER_ATTACK_S * rate))
        self.release = math.exp(-1.0 / (LIMITER_RELEASE_S * rate))
        self.threshold = 10.0 ** (LIMITER_THRESHOLD_DB / 20.0)
        self.ratio_exp = 1.0 - 1.0 / LIMITER_RATIO

    def process(self, frames: np.ndarray) -> np.ndarray:
        n = frames.shape[0]
        out = np.empty((n, 2), dtype=np.float32)
        low, mid, high = self.low, self.mid, self.high
        l0, l1, l2 = low.process, mid.process, high.process
        bbe = self.bbe
        gain = self.gain
        env = self.env
        attack, release = self.attack, self.release
        threshold, rexp = self.threshold, self.ratio_exp
        src = frames.tolist()
        for i in range(n):
            x0, x1 = src[i]
            if bbe:
                x0 = l2(0, l1(0, l0(0, x0)))
                x1 = l2(1, l1(1, l0(1, x1)))
            x0 *= gain
            x1 *= gain
            peak = x0 if abs(x0) > abs(x1) else x1
            peak = abs(peak)
            target = (threshold / peak) ** rexp if peak > threshold else 1.0
            coef = attack if target < env else release
            env = coef * env + (1.0 - coef) * target
            out[i, 0] = x0 * env
            out[i, 1] = x1 * env
        self.env = env
        return out


def list_loopback_devices():
    """Return [(display_name, mic)] for every WASAPI loopback endpoint."""
    if sc is None:
        return []
    result = []
    try:
        speakers = sc.all_speakers()
    except Exception:
        speakers = []
    for spk in speakers:
        try:
            mic = sc.get_microphone(spk.name, include_loopback=True)
        except Exception:
            mic = None
        if mic is None:
            continue
        name = str(mic)
        if "loopback" not in name.lower():
            continue
        result.append((name, mic))
    if result:
        return result
    try:
        for mic in sc.all_microphones(include_loopback=True):
            if "loopback" in str(mic).lower():
                result.append((str(mic), mic))
    except Exception:
        pass
    return result


def default_loopback():
    """Default speaker's loopback; falls back to the first loopback endpoint."""
    if sc is None:
        _dbg("default_loopback: sc is None")
        return None
    try:
        spk = sc.default_speaker()
    except Exception:
        spk = None
    if spk is not None:
        try:
            mic = sc.get_microphone(spk.name, include_loopback=True)
            _dbg(f"default speaker={spk!r} mic={mic!r}")
            if mic is not None and "loopback" in str(mic).lower():
                return mic
        except Exception as e:
            _dbg(f"get_microphone error: {e!r}")
    devs = list_loopback_devices()
    _dbg(f"fallback loopbacks={devs!r}")
    return devs[0][1] if devs else None


def probe_loopback() -> bool:
    """Open/close the default loopback quickly to confirm it is usable."""
    mic = default_loopback()
    if mic is None:
        _dbg("probe: no loopback device")
        return False
    try:
        with mic.recorder(samplerate=RATE, channels=CHANNELS, blocksize=BLOCK_FRAMES) as rec:
            rec.record(numframes=BLOCK_FRAMES)
        _dbg("probe ok")
        return True
    except Exception as e:
        _dbg(f"probe error: {e!r}")
        return False


class AudioFeeder:
    """Feeds processed s16le PCM into ffmpeg's TCP audio input.

    Usage:
        feeder = AudioFeeder()
        port = feeder.create_listener()
        ... spawn ffmpeg with -i tcp://127.0.0.1:port ...
        t0 = time.monotonic()            # right before spawn
        feeder.launch(t0, bbe=True, gain=1.2)
        ...
        feeder.stop()
    """

    def __init__(self, on_error=None):
        self.on_error = on_error
        self.port: Optional[int] = None
        self.error: Optional[str] = None
        self.bytes_sent = 0
        self.frames_sent = 0
        self._srv: Optional[socket.socket] = None
        self._conn: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._t0 = 0.0
        self._t_conn = 0.0
        self._bbe = True
        self._gain = AUDIO_GAIN_DEFAULT
        self._mic = None
        self._video_origin = None
        self._emitted_frames = 0

    # ---- lifecycle ----
    def create_listener(self) -> int:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        srv.settimeout(20.0)
        self._srv = srv
        self.port = srv.getsockname()[1]
        return self.port

    def launch(self, t0: float, bbe: bool, gain: float, video_origin=None):
        self._t0 = t0
        self._bbe = bool(bbe)
        self._gain = max(0.0, float(gain))
        self._video_origin = video_origin
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="wasapi-loopback", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 4.0):
        self._stop.set()
        conn = self._conn
        if conn is not None:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                conn.close()
            except OSError:
                pass
            self._conn = None
        srv = self._srv
        if srv is not None:
            try:
                srv.close()
            except OSError:
                pass
            self._srv = None
        th = self._thread
        if th is not None:
            th.join(timeout)
            self._thread = None

    @property
    def alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # ---- worker ----
    def _report(self, msg: str):
        self.error = msg
        cb = self.on_error
        if cb:
            try:
                cb(msg)
            except Exception:
                pass

    def _write(self, data: bytes):
        conn = self._conn
        if conn is None:
            return
        conn.sendall(data)
        self.bytes_sent += len(data)

    def _write_silence(self, frames: int):
        chunk = RATE  # 1 s chunks
        left = frames
        while left > 0 and not self._stop.is_set():
            n = min(chunk, left)
            self._write(b"\x00" * (n * CHANNELS * 2))
            left -= n

    def _run(self):
        try:
            # soundcard 的 COM 对象在 GUI 主线程 STA 中创建，采集线程需要自己的 COM 套间
            import ctypes
            ctypes.windll.ole32.CoInitializeEx(None, 0)
            _dbg("audio thread CoInitializeEx ok")
        except Exception as e:
            _dbg(f"audio thread CoInitializeEx error: {e!r}")
        srv = self._srv
        if srv is None:
            self._report("音频端口未创建")
            return
        try:
            conn, _addr = srv.accept()
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._conn = conn
            self._t_conn = time.monotonic()
            _dbg("ffmpeg audio connected")
        except Exception as e:
            self._report(f"等待 ffmpeg 音频连接失败：{e}")
            return

        # 光速 audio.rs 的同步基准：以视频输入首帧的绝对时刻作为音频 0 点。
        # 视频输入带 -use_wallclock_as_timestamps 后，Recorder 从 FFmpeg 的
        # Input #0 "Duration ... start: <epoch>" 日志解析出该时刻。
        base = 0.0
        wait_started = time.monotonic()
        while not self._stop.is_set():
            origin_cb = self._video_origin
            if origin_cb is not None:
                try:
                    v = float(origin_cb() if callable(origin_cb) else origin_cb)
                    if v > 0.0:
                        base = v
                        break
                except Exception:
                    pass
            if time.monotonic() - wait_started >= 3.0:
                break
            time.sleep(0.005)
        if base <= 0.0:
            # 解析失败时的兼容回退；正常 DDA/WGC/GDI 都会走上面的真实 0 点。
            base = self._t_conn or self._t0

        mic = self._mic or default_loopback()
        if mic is None:
            _dbg("no loopback device at capture time")
            self._report("未找到系统声音（WASAPI loopback）设备")
            self._close_conn()
            return

        try:
            _dbg(f"opening recorder {mic!r}")
            with mic.recorder(samplerate=RATE, channels=CHANNELS, blocksize=BLOCK_FRAMES) as rec:
                _dbg("recorder opened")
                # 从真实视频 0 点到现在补静音；这样音频样本在文件中的
                # 时间坐标与画面严格一致。
                delay = max(0.0, time.monotonic() - base - AUDIO_PREROLL_TRIM_S
                            + AUDIO_SYNC_DELAY_S)
                delay = min(delay, AUDIO_PREROLL_LIMIT_S)
                emitted = 0
                if delay > 0.0:
                    pre = int(delay * RATE)
                    self._write_silence(pre)
                    emitted += pre
                last_packet = time.monotonic()
                dsp = AudioDsp(RATE, self._bbe, self._gain)
                while not self._stop.is_set():
                    data = rec.record(numframes=BLOCK_FRAMES)
                    if data is None:
                        continue
                    now = time.monotonic()
                    arr = np.asarray(data, dtype=np.float32)
                    if arr.ndim == 1:
                        arr = arr.reshape(-1, 1)
                    if arr.shape[1] == 0:
                        continue
                    if arr.shape[1] == 1:
                        arr = np.repeat(arr, 2, axis=1)
                    elif arr.shape[1] > 2:
                        arr = arr[:, :2]
                    # 光速 audio.rs：设备短暂没有数据时按视频经过的样本数
                    # 补静音，避免内部音频丢包造成越录越偏。
                    if now - last_packet >= AUDIO_GAP_IDLE_S:
                        target_before = int((now - base) * RATE) - arr.shape[0]
                        missing = target_before - emitted
                        if missing > 0:
                            need = min(missing, int(AUDIO_GAP_CHUNK_S * RATE))
                            self._write_silence(need)
                            emitted += need
                    proc = dsp.process(arr)
                    pcm = (np.clip(proc, -1.0, 1.0) * 32767.0).astype("<i2")
                    self._write(pcm.tobytes())
                    self.frames_sent += arr.shape[0]
                    emitted += arr.shape[0]
                    last_packet = now
                self._emitted_frames = emitted
        except Exception as e:
            _dbg(f"capture error: {e!r}")
            if not self._stop.is_set():
                self._report(f"系统声音采集失败：{e}")
        finally:
            self._close_conn()

    def _close_conn(self):
        conn = self._conn
        self._conn = None
        if conn is not None:
            try:
                conn.shutdown(socket.SHUT_WR)
            except OSError:
                pass
            try:
                conn.close()
            except OSError:
                pass

    # 兼容旧接口
    def set_device(self, mic):
        self._mic = mic
