# =============================================================================
# Al_16606 源码 — GPLv3 + 商业授权双许可（见 LICENSE 与 COMMERCIAL.md）
# Copyright (c) 2026 Al_16606 author. All rights reserved.
# 默认 GPL-3.0-or-later：允许商业使用与收费；对外分发衍生作品必须以 GPLv3
# 公开完整源码、禁止闭源。闭源商用须单独取得书面商业授权（见 COMMERCIAL.md）。
# SPDX-License-Identifier: GPL-3.0-or-later
# =============================================================================
import os
import struct
import threading
import time

import numpy as np

import audio_engine


class _WavWriter:
    def __init__(self, path: str, rate: int, channels: int):
        self.path = path
        self.rate = rate
        self.channels = channels
        self.data_bytes = 0
        self.f = open(path, "wb")
        self.f.write(b"RIFF" + b"\x00\x00\x00\x00" + b"WAVEfmt ")
        self.f.write(struct.pack("<IHHIIHH", 16, 1, channels, rate,
                                 rate * channels * 2, channels * 2, 16))
        self.f.write(b"data" + b"\x00\x00\x00\x00")

    def write(self, data: bytes):
        self.f.write(data)
        self.data_bytes += len(data)

    def close(self):
        try:
            self.f.seek(4)
            self.f.write(struct.pack("<I", 36 + self.data_bytes))
            self.f.seek(40)
            self.f.write(struct.pack("<I", self.data_bytes))
        except OSError:
            pass
        try:
            self.f.close()
        except OSError:
            pass


class WavLoopbackRecorder:
    """Capture system sound (WASAPI loopback) into a PCM wav file.

    The video is recorded by ffmpeg exactly as before (no audio input), and the
    audio is muxed afterwards, so the video pipeline is never affected.
    """

    def __init__(self, path: str, t0: float, bbe: bool = True, gain: float = 1.0):
        self.path = path
        self.t0 = float(t0)
        self.bbe = bool(bbe)
        self.gain = max(0.0, float(gain))
        self.error = None
        self.frames = 0
        self._stop = threading.Event()
        self._thread = None

    def start(self) -> bool:
        self._thread = threading.Thread(target=self._run, name="wav-loopback", daemon=True)
        self._thread.start()
        return True

    def stop(self, timeout: float = 6.0):
        self._stop.set()
        th = self._thread
        if th is not None:
            th.join(timeout)
            self._thread = None

    def _run(self):
        try:
            import ctypes
            ctypes.windll.ole32.CoInitializeEx(None, 0)
        except Exception:
            pass
        mic = audio_engine.default_loopback()
        if mic is None:
            self.error = "未找到系统声音（WASAPI loopback）设备"
            return
        writer = None
        try:
            with mic.recorder(samplerate=audio_engine.RATE,
                              channels=audio_engine.CHANNELS,
                              blocksize=audio_engine.BLOCK_FRAMES) as rec:
                writer = _WavWriter(self.path, audio_engine.RATE, audio_engine.CHANNELS)
                t_audio = time.monotonic()
                delay = max(0.0, min(2.0, t_audio - self.t0))
                if delay > 0.0:
                    writer.write(b"\x00" * (int(delay * audio_engine.RATE)
                                            * audio_engine.CHANNELS * 2))
                dsp = audio_engine.AudioDsp(audio_engine.RATE, self.bbe, self.gain)
                while not self._stop.is_set():
                    data = rec.record(numframes=audio_engine.BLOCK_FRAMES)
                    if data is None:
                        continue
                    arr = np.asarray(data, dtype=np.float32)
                    if arr.ndim == 1:
                        arr = arr.reshape(-1, 1)
                    if arr.shape[1] == 0:
                        continue
                    if arr.shape[1] == 1:
                        arr = np.repeat(arr, 2, axis=1)
                    elif arr.shape[1] > 2:
                        arr = arr[:, :2]
                    proc = dsp.process(arr)
                    pcm = (np.clip(proc, -1.0, 1.0) * 32767.0).astype("<i2")
                    writer.write(pcm.tobytes())
                    self.frames += arr.shape[0]
        except Exception as exc:
            self.error = "系统声音采集失败：%r" % (exc,)
        finally:
            if writer is not None:
                writer.close()
