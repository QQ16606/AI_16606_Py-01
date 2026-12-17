# -*- coding: utf-8 -*-
# =============================================================================
# Al_16606 源码 — GPLv3 + 商业授权双许可（见 LICENSE 与 COMMERCIAL.md）
# Copyright (c) 2026 Al_16606 author. All rights reserved.
# 默认 GPL-3.0-or-later：允许商业使用与收费；对外分发衍生作品必须以 GPLv3
# 公开完整源码、禁止闭源。闭源商用须单独取得书面商业授权（见 COMMERCIAL.md）。
# SPDX-License-Identifier: GPL-3.0-or-later
# =============================================================================
"""光标版崩溃恢复：持久化渲染任务 + 轨迹 sidecar 补渲染 + 重试。

录制开始就写 `<原片主名>.cursorjob.json`，首帧到达后写入镜头时间轴偏移；
正常停止后由独立渲染进程接管，成功后删除；全部进程被杀时，下次启动扫描
该任务（以及没有任务的 `.camtrace.jsonl` sidecar）继续渲染。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import guard
from recorder import FIXED_BITRATE_KBPS, FIXED_FPS

JOB_SUFFIX = ".cursorjob.json"
TRACE_SUFFIX = ".camtrace.jsonl"
DEFAULT_PRODUCT_SUFFIX = "_光标版"


def trace_path_for(src: str | Path) -> str:
    return os.path.splitext(str(src))[0] + TRACE_SUFFIX


def output_path_for(src: str | Path) -> str:
    stem, ext = os.path.splitext(str(src))
    return stem + DEFAULT_PRODUCT_SUFFIX + (ext or ".mp4")


def job_path_for(src: str | Path) -> str:
    return os.path.splitext(str(src))[0] + JOB_SUFFIX


def read_entry(path: str | Path) -> dict:
    d = guard.read_json(path, {})
    return d if isinstance(d, dict) else {}


def _write_entry(path: str | Path, entry: dict):
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    guard.atomic_write_json(p, entry)


def _base_entry(src: str, trace_path: str, cfg: dict, hw: str,
                cursor_track: bool, time_shift_ms: float = 0.0,
                work_dir: str = "") -> dict:
    return {
        "version": 1,
        "src": str(src),
        "dst": output_path_for(src),
        "trace_path": str(trace_path),
        "out_w": int(cfg.get("out_w", 0) or 0),
        "out_h": int(cfg.get("out_h", 0) or 0),
        "fps": int(cfg.get("fps", FIXED_FPS) or FIXED_FPS),
        "bitrate_kbps": int(cfg.get("kbps", FIXED_BITRATE_KBPS)
                            or FIXED_BITRATE_KBPS),
        "codec": "h264",
        "container": "mp4",
        "hw": str(hw or "software"),
        "w_zoom": bool(cfg.get("w_zoom", True)),
        "cursor_track": bool(cursor_track),
        "time_shift_ms": float(time_shift_ms or 0.0),
        "attempts": 0,
        "shots": [],
        "work_dir": str(work_dir or ""),
        "session": str(cfg.get("session", "") or ""),
        "created_ms": guard.now_ms(),
    }


def record_start(src: str, trace_path: str, cfg: dict, hw: str,
                 cursor_track: bool, tracker_started_at: float = 0.0,
                 time_shift_ms: float = 0.0,
                 work_dir: str | Path | None = None) -> str:
    """录制开始登记光标任务；已有任务时只更新配置，不重置重试次数。"""
    if work_dir:
        path = os.path.join(str(work_dir), Path(src).stem + JOB_SUFFIX)
    else:
        path = job_path_for(src)
    old = read_entry(path)
    entry = _base_entry(src, trace_path, cfg, hw, cursor_track,
                        time_shift_ms, str(work_dir or ""))
    for k in ("attempts", "failed", "created_ms", "last_error_ms"):
        if k in old:
            entry[k] = old[k]
    if tracker_started_at:
        entry["tracker_started_at"] = float(tracker_started_at)
    _write_entry(path, entry)
    return path


def update_fields(path_or_src: str | Path, *, by_path: bool = False,
                  **fields) -> dict:
    path = Path(path_or_src) if by_path else Path(job_path_for(path_or_src))
    entry = read_entry(path)
    if not entry:
        return {}
    entry.update(fields)
    entry["updated_ms"] = guard.now_ms()
    _write_entry(path, entry)
    return entry


def remove_entry(path_or_src: str | Path, *, by_path: bool = False):
    path = Path(path_or_src) if by_path else Path(job_path_for(path_or_src))
    guard.delete_safe(path)


def _log(msg: str):
    try:
        guard.log("[cursor] " + msg)
    except Exception:
        pass


def _normalise(entry: dict, info, hw: str) -> dict:
    out = dict(entry)
    dur_ms, w, h, _has_audio = info
    out["src"] = str(out.get("src", ""))
    out["dst"] = str(out.get("dst") or output_path_for(out["src"]))
    out["trace_path"] = str(out.get("trace_path") or trace_path_for(out["src"]))
    out["out_w"] = int(out.get("out_w") or w or 0)
    out["out_h"] = int(out.get("out_h") or h or 0)
    out["fps"] = int(out.get("fps") or FIXED_FPS)
    out["bitrate_kbps"] = int(out.get("bitrate_kbps") or FIXED_BITRATE_KBPS)
    out["codec"] = "h264"
    out["container"] = "mp4"
    out["hw"] = str(out.get("hw") or hw or "software")
    out["w_zoom"] = bool(out.get("w_zoom", True))
    out["cursor_track"] = bool(out.get("cursor_track", True))
    out["time_shift_ms"] = float(out.get("time_shift_ms", 0.0) or 0.0)
    out["attempts"] = int(out.get("attempts", 0) or 0)
    out["duration_ms"] = int(dur_ms or 0)
    return out


def _source_info(ffmpeg: str, src: str):
    """确认原片存在且可播；必要时把残留 .building 抢救成正式原片。"""
    source = Path(src)
    staging = guard.staging_path(src)
    if not source.is_file() and staging.is_file():
        wav = str(src) + ".wav"
        try:
            if os.path.isfile(wav):
                guard.ensure_audio(ffmpeg, staging, wav, "AAC")
            guard.finalize_recording(ffmpeg, staging)
            ok, _ = guard.verify_product(ffmpeg, staging, require_audio=False)
            if ok:
                guard.commit_staging(staging, source)
                _log(f"salvaged source -> {source}")
        except Exception as e:
            _log(f"source salvage failed {source}: {e!r}")
    if not source.is_file() or os.path.getsize(source) < 100_000:
        return None
    try:
        info = guard.probe(ffmpeg, source)
    except Exception:
        info = None
    if info is None or info[0] < 1000 or info[1] <= 0 or info[2] <= 0:
        return None
    return info


def _valid_product(ffmpeg: str, path: str, require_audio: bool) -> bool:
    try:
        ok, _ = guard.verify_product(ffmpeg, path, require_audio=require_audio)
        return bool(ok)
    except Exception:
        return False


def _is_work_dir(path: str) -> bool:
    name = os.path.basename(os.path.normpath(path or ""))
    return name.startswith("Al_16606_") and name.endswith(guard.WORK_DIR_SUFFIX)


def _candidate_from_entry(path: str, entry: dict, ffmpeg: str,
                          hw: str, current_session: str) -> dict | None:
    src = str(entry.get("src") or "")
    if not src:
        return None
    if current_session and str(entry.get("session") or "") == current_session:
        return None
    if not bool(entry.get("cursor_track", True)):
        remove_entry(path, by_path=True)
        return None
    attempts = int(entry.get("attempts", 0) or 0)
    if bool(entry.get("failed")) or attempts >= guard.MAX_ATTEMPTS:
        return None
    info = _source_info(ffmpeg, src)
    if info is None:
        return None
    try:
        finalize_need = os.path.getsize(src) >= guard.MIN_SALVAGE_BYTES
    except OSError:
        finalize_need = False
    if finalize_need:
        try:
            guard.finalize_recording(ffmpeg, src)
        except Exception:
            pass
    dst = str(entry.get("dst") or output_path_for(src))
    require_audio = bool(info[3])
    if os.path.isfile(dst) and _valid_product(ffmpeg, dst, require_audio):
        work_dir = str(entry.get("work_dir") or "")
        remove_entry(path, by_path=True)
        if work_dir:
            guard.cleanup_work_dir(work_dir)
        return None
    norm = _normalise(entry, info, hw)
    norm["descriptor_path"] = str(path)
    # 刷新缺失的参数，保留重试次数
    if norm != entry:
        norm_to_write = dict(norm)
        norm_to_write.pop("descriptor_path", None)
        try:
            _write_entry(path, norm_to_write)
        except Exception:
            pass
    return norm


def _trace_fallback(ffmpeg: str, trace_path: str, hw: str) -> dict | None:
    """没有任务 sidecar 时，由 `.camtrace.jsonl` 反推并补建任务。"""
    name = os.path.basename(trace_path)
    if not name.endswith(TRACE_SUFFIX):
        return None
    base = name[:-len(TRACE_SUFFIX)]
    if not base:
        return None
    trace_dir = os.path.dirname(trace_path)
    work_dir = trace_dir if _is_work_dir(trace_dir) else ""
    src_dir = os.path.dirname(trace_dir) if work_dir else trace_dir
    src = os.path.join(src_dir, base + ".mp4")
    desc_path = (os.path.join(trace_dir, base + JOB_SUFFIX)
                 if work_dir else job_path_for(src))
    if os.path.isfile(desc_path) or os.path.isfile(job_path_for(src)):
        return None
    info = _source_info(ffmpeg, src)
    if info is None:
        return None
    dst = output_path_for(src)
    if os.path.isfile(dst) and _valid_product(ffmpeg, dst, bool(info[3])):
        if work_dir:
            guard.cleanup_work_dir(work_dir)
        return None
    cfg = {
        "out_w": info[1],
        "out_h": info[2],
        "fps": FIXED_FPS,
        "kbps": FIXED_BITRATE_KBPS,
        "w_zoom": True,
    }
    entry = _base_entry(src, trace_path, cfg, hw, True, 0.0, work_dir)
    path = desc_path
    try:
        _write_entry(path, entry)
    except Exception:
        pass
    out = dict(entry)
    out["descriptor_path"] = path
    out["duration_ms"] = int(info[0])
    out["discovered_from_trace"] = True
    return out


def scan(ffmpeg: str, hw: str = "software",
         current_session: str = "") -> list[dict]:
    """启动时扫描可选的任务 sidecar 与轨迹 sidecar，返回待续跑任务。"""
    dirs = []
    for d in guard.known_dirs():
        if d and d not in dirs:
            dirs.append(d)
    try:
        for _k, ent in guard.read_pending().items():
            d = os.path.dirname(str(ent.get("output", "")))
            if d and d not in dirs:
                dirs.append(d)
    except Exception:
        pass
    # 由本程序创建的每次录制临时文件夹也扫描（光标任务/轨迹都在里面）。
    for d in list(dirs):
        try:
            for name in os.listdir(d):
                p = os.path.join(d, name)
                if os.path.isdir(p) and _is_work_dir(p) and p not in dirs:
                    dirs.append(p)
        except OSError:
            pass

    candidates: list[dict] = []
    seen_dst: set[str] = set()
    for d in dirs:
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for name in names:
            path = os.path.join(d, name)
            if name.endswith(JOB_SUFFIX) and os.path.isfile(path):
                try:
                    entry = read_entry(path)
                    cand = _candidate_from_entry(
                        path, entry, ffmpeg, hw, current_session)
                except Exception as e:
                    _log(f"scan job error {path}: {e!r}")
                    cand = None
                if cand:
                    key = os.path.normcase(os.path.abspath(cand["dst"]))
                    if key not in seen_dst:
                        # 上一轮独立渲染进程仍活着时不要重复启动；进程被杀后
                        # 系统会自动释放该文件锁。
                        lock = guard.acquire_render_lock(cand["dst"])
                        if lock is not None:
                            lock.release()
                            seen_dst.add(key)
                            candidates.append(cand)
            elif name.endswith(TRACE_SUFFIX) and os.path.isfile(path):
                try:
                    cand = _trace_fallback(ffmpeg, path, hw)
                except Exception as e:
                    _log(f"scan trace error {path}: {e!r}")
                    cand = None
                if cand:
                    key = os.path.normcase(os.path.abspath(cand["dst"]))
                    if key not in seen_dst:
                        lock = guard.acquire_render_lock(cand["dst"])
                        if lock is not None:
                            lock.release()
                            seen_dst.add(key)
                            candidates.append(cand)
    for cand in candidates:
        _log("resume " + str(cand.get("dst", "")))
    return candidates


def render_succeeded(descriptor_path: str, trace_hint: str = "",
                     work_dir_hint: str = ""):
    entry = read_entry(descriptor_path) if descriptor_path else {}
    trace_path = str(entry.get("trace_path") or trace_hint or "")
    work_dir = str(entry.get("work_dir") or work_dir_hint or "")
    if descriptor_path:
        remove_entry(descriptor_path, by_path=True)
    if trace_path:
        guard.delete_safe(trace_path)
    if work_dir:
        guard.cleanup_work_dir(work_dir)


def render_failed(descriptor_path: str):
    """渲染进程失败：递增 attempt；达上限后标记放弃，避免无限重试。"""
    if not descriptor_path:
        return
    path = Path(descriptor_path)
    entry = read_entry(path)
    if not entry:
        return
    attempts = int(entry.get("attempts", 0) or 0) + 1
    entry["attempts"] = attempts
    entry["last_error_ms"] = guard.now_ms()
    if attempts >= guard.MAX_ATTEMPTS:
        entry["failed"] = True
        _log(f"give up after {attempts} attempts: {entry.get('dst', '')}")
    try:
        _write_entry(path, entry)
    except Exception:
        pass
