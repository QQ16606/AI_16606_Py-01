# -*- coding: utf-8 -*-
# =============================================================================
# Al_16606 源码 — GPLv3 + 商业授权双许可（见 LICENSE 与 COMMERCIAL.md）
# Copyright (c) 2026 Al_16606 author. All rights reserved.
# 默认 GPL-3.0-or-later：允许商业使用与收费；对外分发衍生作品必须以 GPLv3
# 公开完整源码、禁止闭源。闭源商用须单独取得书面商业授权（见 COMMERCIAL.md）。
# SPDX-License-Identifier: GPL-3.0-or-later
# =============================================================================
"""Entry point for the Al_16606 (PyQt5) screen recorder."""
import os
import sys

# High-DPI before QApplication exists
os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")


def _write_crash(kind: str, text: str):
    try:
        import tempfile
        with open(os.path.join(tempfile.gettempdir(), "al16606_crash.log"), "w",
                  encoding="utf-8") as f:
            f.write(kind + "\n" + text)
    except Exception:
        pass


def _excepthook(exc_type, exc, tb):
    import traceback
    _write_crash("uncaught", "".join(traceback.format_exception(exc_type, exc, tb)))
    sys.__excepthook__(exc_type, exc, tb)


sys.excepthook = _excepthook


def _run_render_job(job_path: str) -> int:
    """独立后台进程：渲染光标版并按原 guard 流程校验落盘。"""
    import json
    import time
    import traceback

    with open(job_path, "r", encoding="utf-8-sig") as f:
        job = json.load(f)
    log_path = job.get("log_path") or ""

    def log(text: str):
        if not log_path:
            return
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")
        except OSError:
            pass

    import guard
    import cursor_render
    import cursor_recovery

    ffmpeg = str(job["ffmpeg"])
    src = str(job["src"])
    dst = str(job["dst"])
    staging = str(job["staging"])
    desc_path = str(job.get("pending_descriptor") or "")
    if not desc_path and src:
        desc_path = cursor_recovery.job_path_for(src)
    ok, msg = False, ""
    lock = guard.acquire_render_lock(dst)
    if lock is None:
        # 另一个独立渲染进程正在负责同一输出；不要重复写 staging。
        log("FAIL another cursor render is active")
        try:
            os.remove(job_path)
        except OSError:
            pass
        return 1
    fsync = None
    try:
        try:
            guard.register_staging(staging, dst, src)
        except Exception:
            pass
        try:
            fsync = guard.FsyncWatcher(staging)
            fsync.start()
        except Exception:
            fsync = None
        # 旧光标版退让，永不直接覆盖（机制 5）。
        try:
            guard.retreat_old_product(dst)
        except Exception:
            pass
        src_info = guard.probe(ffmpeg, src)
        require_audio = bool(src_info and src_info[3])
        ok, msg = cursor_render.render(
            ffmpeg, src, staging,
            int(job["out_w"]), int(job["out_h"]), int(job["fps"]),
            int(job["bitrate_kbps"]), str(job["codec"]), str(job["container"]),
            str(job.get("hw", "software")), job["trace_path"],
            bool(job.get("w_zoom", True)),
            time_shift_ms=float(job.get("time_shift_ms", 0.0)),
            fallback_shots=job.get("shots"),
            log=log,
        )
        if ok:
            try:
                guard.sync_audio_to_video(ffmpeg, staging, require_audio)
            except Exception:
                pass
            guard.finalize_recording(ffmpeg, staging)
            ok2, reason = guard.verify_product(
                ffmpeg, staging, require_audio=require_audio)
            if ok2:
                guard.commit_staging(staging, dst)
                cursor_recovery.render_succeeded(desc_path)
                msg = "ok"
            else:
                guard.isolate_verify_fail(staging, dst)
                cursor_recovery.render_failed(desc_path)
                ok, msg = False, reason
        else:
            # 进程被杀/渲染失败时保留可播部分（机制 7），任务仍可下次重试。
            try:
                guard.salvage_staging(ffmpeg, staging, dst)
            except Exception:
                pass
            cursor_recovery.render_failed(desc_path)
    except Exception:
        ok, msg = False, traceback.format_exc()
        try:
            guard.salvage_staging(ffmpeg, staging, dst)
        except Exception:
            pass
        cursor_recovery.render_failed(desc_path)
    finally:
        if fsync is not None:
            try:
                fsync.halt()
            except Exception:
                pass
        try:
            guard.unregister_staging(staging)
        except Exception:
            pass
        try:
            lock.release()
        except Exception:
            pass
        log(("OK " if ok else "FAIL ") + str(msg))
        try:
            os.remove(job_path)
        except OSError:
            pass
    return 0 if ok else 1


def _run_capture_selftest(argv: list[str]) -> int:
    """内部打包自测：无界面启动指定采集后端写一个短片段，结果写 <out>.json。"""
    import ctypes
    import json
    import time
    import traceback

    try:
        idx = argv.index("--capture-selftest")
        mode = argv[idx + 1]
        requested_codec = argv[idx + 2]
        codec = "h264"  # 视频编码固定 H.264
        out_path = argv[idx + 3]
        out_w = int(argv[idx + 4])
        out_h = int(argv[idx + 5])
        pix_fmt = argv[idx + 6]
        seconds = float(argv[idx + 7]) if len(argv) > idx + 7 else 3.0
    except Exception:
        return 2

    result = {"ok": False, "requested_mode": mode, "codec": codec,
              "requested_codec": requested_codec,
              "out": out_path, "seconds": seconds}
    force_no_gpu = "--force-no-gpu" in argv
    try:
        import recorder as recmod
        if force_no_gpu:
            # 仅用于自测：在本进程内模拟无 GPU，验证 gdigrab 自动兜底。
            recmod.has_hardware_gpu = lambda: False
            result["forced_no_gpu"] = True
        ff = recmod.resolve_ffmpeg()
        hw = recmod.detect_h264_hw(ff)
        sw = int(ctypes.windll.user32.GetSystemMetrics(0))
        sh = int(ctypes.windll.user32.GetSystemMetrics(1))
        container = recmod.container_for_codec(codec)
        rec = recmod.Recorder(ff, hw, mode)
        args = rec.build_args(
            rect=(0, 0, sw, sh), out_w=out_w, out_h=out_h, fps=recmod.FIXED_FPS,
            bitrate_kbps=recmod.FIXED_BITRATE_KBPS, codec=codec, container=container,
            audio_port=None, out_path=out_path, pix_fmt=pix_fmt, screen_index=0,
        )
        result.update({
            "backend": rec.capture_backend, "ffmpeg": ff, "hw": hw,
            "desktop": [sw, sh], "target": [out_w, out_h],
        })
        ok, err = rec.start(args, out_path)
        result["start"] = bool(ok)
        result["start_error"] = err
        if ok:
            time.sleep(seconds)
            code, tail = rec.stop(timeout=45.0)
            result["stop_code"] = code
            result["tail"] = tail
            result["ok"] = (
                code == 0 and os.path.isfile(out_path)
                and os.path.getsize(out_path) > 10_000
            )
    except Exception:
        result["exception"] = traceback.format_exc()
    try:
        with open(out_path + ".json", "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    return 0 if result.get("ok") else 1


from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QApplication


def run() -> int:
    return _run()


def _run() -> int:
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName("Al_16606")
    app.setOrganizationName("Al_16606")
    app.setFont(QFont("Microsoft YaHei UI", 9))

    # 防护 9：单实例锁，避免两个进程同时写同一输出
    import guard
    instance = guard.acquire_single_instance()
    if instance is None:
        from PyQt5.QtWidgets import QMessageBox
        QMessageBox.information(None, "Flawless Screen Capture", "程序已在运行，请先关闭已有窗口。")
        return 0

    from ui import MainWindow

    win = MainWindow()
    win.show()

    auto = os.environ.get("AL_16606_AUTORECORD")
    if auto:
        try:
            secs = float(auto)
        except ValueError:
            secs = 5.0
        from PyQt5.QtCore import QTimer
        QTimer.singleShot(4000, win.start_recording)
        QTimer.singleShot(int(4000 + secs * 1000), win.stop_recording)
        try:
            quit_delay = int(os.environ.get("AL_16606_QUIT_DELAY", "6000"))
        except ValueError:
            quit_delay = 6000
        QTimer.singleShot(int(4000 + secs * 1000 + quit_delay), app.quit)

    code = app.exec_()
    instance.release()
    return code


if __name__ == "__main__":
    if "--capture-selftest" in sys.argv:
        sys.exit(_run_capture_selftest(sys.argv))
    if "--render-job" in sys.argv:
        try:
            idx = sys.argv.index("--render-job")
            job = sys.argv[idx + 1]
        except IndexError:
            sys.exit(2)
        sys.exit(_run_render_job(job))
    try:
        sys.exit(run())
    except SystemExit:
        raise
    except BaseException:
        import traceback
        _write_crash("fatal", traceback.format_exc())
        raise
