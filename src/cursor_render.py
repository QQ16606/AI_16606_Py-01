# -*- coding: utf-8 -*-
# =============================================================================
# Al_16606 源码 — GPLv3 + 商业授权双许可（见 LICENSE 与 COMMERCIAL.md）
# Copyright (c) 2026 Al_16606 author. All rights reserved.
# 默认 GPL-3.0-or-later：允许商业使用与收费；对外分发衍生作品必须以 GPLv3
# 公开完整源码、禁止闭源。闭源商用须单独取得书面商业授权（见 COMMERCIAL.md）。
# SPDX-License-Identifier: GPL-3.0-or-later
# =============================================================================
"""结合光标镜头的「光标版」离屏渲染。

运镜逻辑移植自 运镜\\源码\\src\\render.rs（原版 focus-rig 镜头计划）：
- 镜头窗口：start = t - pre - enter，到最大倍率 = t - pre，
  保持到 t + post，完全还原 = t + post + exit；
- 缩放曲线使用 smoothstep，最大倍率固定 DEPTH=2.2；
  取景中心 = 停靠点 PARK + (目标点 - 停靠点) * (zoom - 1) / (DEPTH - 1)；
- 镜头先按 score 做冲突裁剪（窗口之间保留 SHOT_GAP_MS），最多 64 个；
- 生成 ffmpeg zoompan 表达式逐帧裁剪+缩放，支持时间轴平移 time_shift_ms。

当前只使用 `~` 热键产生的原版 Mark 镜头（tap/double/press/secondary/middle
及静止自动取景都不再触发）。每个镜头带时间 t、前置 pre、持续 post、
归一化瞄准点 (x, y) 与权重 score，按原版 render.rs 的镜头计划渲染。
"""
from __future__ import annotations

import json
import os
import subprocess
import time

from recorder import CREATE_NO_WINDOW, video_codec_args

# ---------------------------------------------------------------------------
# 运镜参数（与 运镜\源码\src\config.rs 保持一致）
# ---------------------------------------------------------------------------
ENTER_MS = 650.0
EXIT_MS = 750.0
SHOT_GAP_MS = 300.0
DEPTH = 2.2
PARK = 0.5
MAX_ZOOM_SHOTS = 64


def load_trace(path: str):
    """读取镜头轨迹（TraceShot: t/pre/post/x,y/score/cls；兼容 aim:[x,y]）。"""
    shots = []
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if "cls" not in d and "score" not in d:
                    continue
                x = d.get("x")
                y = d.get("y")
                if x is None or y is None:
                    aim = d.get("aim")
                    if isinstance(aim, (list, tuple)) and len(aim) >= 2:
                        x, y = aim[0], aim[1]
                    else:
                        x, y = 0.5, 0.5
                try:
                    shots.append({
                        "t": float(d.get("t", 0)),
                        "pre": float(d.get("pre", 350)),
                        "post": float(d.get("post", 600)),
                        "x": float(x),
                        "y": float(y),
                        "score": float(d.get("score", 1.0)),
                        "cls": str(d.get("cls", "tap")),
                    })
                except (TypeError, ValueError):
                    continue
    except OSError:
        return []
    shots.sort(key=lambda s: s["t"])
    return shots


def _num(x: float) -> str:
    """数值格式化：负数必须带括号，否则 time--0.49 会让 ffmpeg 表达式解析失败。"""
    return f"({x:.4f})" if x < 0.0 else f"{x:.4f}"


def _smoothstep(u: str) -> str:
    return f"({u}*{u}*(3-2*{u}))"


def _shot_curve(s: dict, tv: str = "time") -> str:
    """单个镜头的 y(t)（0..1，表示推镜程度）。"""
    enter = ENTER_MS / 1000.0
    exit_ = EXIT_MS / 1000.0
    a = s["t"] - s["pre"] - enter   # 开始推入
    hs = s["t"] - s["pre"]          # 到达最大倍率
    he = s["t"] + s["post"]         # 开始拉出
    b = he + exit_                  # 完全还原
    u1 = f"clip(({tv}-{_num(a)})/{enter:.4f},0,1)"
    u2 = f"clip(({tv}-{_num(he)})/{exit_:.4f},0,1)"
    return (
        f"if(lt({tv},{_num(a)}),0,if(lt({tv},{_num(hs)}),{_smoothstep(u1)},"
        f"if(lt({tv},{_num(he)}),1,if(lt({tv},{_num(b)}),1-{_smoothstep(u2)},0))))"
    )


def plan_shots(shots, time_shift_ms: float = 0.0):
    """按原版 render.rs 的规则做时间平移与镜头冲突裁剪（返回秒制）。"""
    enter = ENTER_MS / 1000.0
    exit_ = EXIT_MS / 1000.0
    gap = SHOT_GAP_MS / 1000.0
    shifted = []
    for s in shots:
        t = (float(s["t"]) - float(time_shift_ms)) / 1000.0
        pre = float(s["pre"]) / 1000.0
        post = float(s["post"]) / 1000.0
        if t + post < 0.0:
            continue
        n = dict(s)
        n.update({"t": max(0.0, t), "pre": pre, "post": post})
        shifted.append(n)

    # 高分优先；窗口重叠（含间隔）时丢弃低分镜头
    ordered = sorted(shifted, key=lambda s: float(s.get("score", 1.0)), reverse=True)
    accepted = []
    for s in ordered:
        a = s["t"] - s["pre"] - enter
        b = s["t"] + s["post"] + exit_
        clash = False
        for o in accepted:
            oa = o["t"] - o["pre"] - enter
            ob = o["t"] + o["post"] + exit_
            if a < ob + gap and oa < b + gap:
                clash = True
                break
        if not clash:
            accepted.append(s)
    accepted.sort(key=lambda s: s["t"])
    if len(accepted) > MAX_ZOOM_SHOTS:
        accepted.sort(key=lambda s: float(s.get("score", 1.0)), reverse=True)
        accepted = accepted[:MAX_ZOOM_SHOTS]
        accepted.sort(key=lambda s: s["t"])
    return accepted


def build_filter(shots, out_w: int, out_h: int, fps: int) -> str:
    """生成与原版一致的 zoompan 逐帧运镜表达式。"""
    if not shots:
        return f"scale={int(out_w)}:{int(out_h)}"
    park = PARK
    d = max(1.001, DEPTH)
    tv = "time"

    def curve_sum(fn) -> str:
        parts = [f"({fn(s)})" for s in shots]
        return "+".join(parts) if parts else "0"

    y_expr = curve_sum(lambda s: _shot_curve(s, tv))
    z_expr = f"(1+{d - 1.0:.4f}*({y_expr}))"
    cx_parts = [f"({s['x'] - park:.4f}*({_shot_curve(s, tv)}))" for s in shots]
    cy_parts = [f"({s['y'] - park:.4f}*({_shot_curve(s, tv)}))" for s in shots]
    aim_x = f"({park:.4f}+{'+'.join(cx_parts)})" if cx_parts else f"{park:.4f}"
    aim_y = f"({park:.4f}+{'+'.join(cy_parts)})" if cy_parts else f"{park:.4f}"
    # 取景中心 = 停靠点 + (目标点 - 停靠点) × ratio，其中 ratio=(zoom-1)/(depth-1)。
    # 推拉与位移由同一个 zoom 驱动，缩放到 1 时中心回到停靠点。
    ratio_expr = f"(({z_expr}-1)/{d - 1.0:.4f})"
    cx_expr = f"({park:.4f}+(({aim_x})-{park:.4f})*{ratio_expr})"
    cy_expr = f"({park:.4f}+(({aim_y})-{park:.4f})*{ratio_expr})"
    return (
        f"zoompan=z='{z_expr}':x='max(0,min(in_w-in_w/zoom,{cx_expr}*in_w-in_w/zoom/2))':"
        f"y='max(0,min(in_h-in_h/zoom,{cy_expr}*in_h-in_h/zoom/2))':"
        f"d=1:s={int(out_w)}x{int(out_h)}:fps={int(fps)}"
    )


def _encode_args(codec: str, hw_name: str, bitrate_kbps: int,
                 fps: int) -> list[str]:
    """光标版视频编码参数：NVIDIA GPU 优先，失败时由调用者回退软件。"""
    if "nvenc" in str(hw_name or "").lower():
        br = max(1, int(bitrate_kbps or 60000))
        return [
            "-c:v", "h264_nvenc", "-preset", "p1", "-tune", "ll",
            "-rc", "vbr", "-b:v", f"{br}k", "-maxrate", f"{br}k",
            "-bufsize", f"{br * 2}k", "-g", str(max(1, int(fps) * 2)),
            "-bf", "0",
        ]
    args = video_codec_args(codec, "software", bitrate_kbps, fps)
    # 显式自动（全核）；x264 默认也是这样，这里不能写死较小数值。
    args += ["-threads", "0"]
    return args


def render(ffmpeg: str, src: str, dst: str, out_w: int, out_h: int, fps: int,
           bitrate_kbps: int, codec: str, container: str, hw: str,
           trace_path: str, w_zoom: bool, log=None,
           proc_holder: list | None = None,
           time_shift_ms: float = 0.0,
           fallback_shots=None) -> tuple[bool, str]:
    # 视频编码固定 H.264，容器固定 MP4（旧任务/旧设置也不能切回其它编码）。
    codec = "h264"
    container = "mp4"
    shots = load_trace(trace_path)
    if not shots and fallback_shots:
        # 光速 pending 的逻辑：轨迹 sidecar 丢失/为空时，用任务内嵌镜头计划兜底。
        try:
            for d in fallback_shots:
                if not isinstance(d, dict):
                    continue
                x, y = d.get("x"), d.get("y")
                aim = d.get("aim")
                if x is None or y is None:
                    if isinstance(aim, (list, tuple)) and len(aim) >= 2:
                        x, y = aim[0], aim[1]
                    else:
                        x, y = 0.5, 0.5
                shots.append({
                    "t": float(d.get("t", 0)),
                    "pre": float(d.get("pre", 350)),
                    "post": float(d.get("post", 600)),
                    "x": float(x), "y": float(y),
                    "score": float(d.get("score", 1.0)),
                    "cls": str(d.get("cls", "mark")),
                })
            shots.sort(key=lambda s: s["t"])
        except (TypeError, ValueError):
            shots = []
    shots = plan_shots(shots, time_shift_ms)

    workdir = os.path.dirname(os.path.abspath(dst)) or "."
    filter_name = f".al16606_cursor_{os.getpid()}_{int(time.time() * 1000)}.filter.txt"
    filter_path = os.path.join(workdir, filter_name)
    try:
        with open(filter_path, "w", encoding="ascii", errors="ignore") as f:
            f.write(build_filter(shots, out_w, out_h, fps))
    except OSError as e:
        return False, f"写入运镜滤镜失败：{e}"

    # 滤镜保留全部线程；NVENC 优先，任何失败自动回退全核软件 x264。
    cpu_threads = max(1, os.cpu_count() or 4)
    prefix = [
        ffmpeg, "-hide_banner", "-loglevel", "warning", "-y",
        "-filter_threads", str(cpu_threads),
        "-i", src, "-/filter:v", filter_name,
    ]
    suffix = ["-r", str(int(fps)),
              # 输入为原片绝对路径；原片与临时 staging 可能不在同一目录。
              "-map", "0:v:0", "-map", "0:a?"]
    # 不直接 copy 音频：录制端音频流偶尔带空/异常 extradata，copy 会报
    # "codec frame size is not set"；重编码 AAC/Opus 更稳，音质几乎无损
    if container == "webm":
        suffix += ["-c:a", "libopus", "-b:a", "192k"]
    else:
        suffix += ["-c:a", "aac", "-b:a", "192k"]
    if container == "webm":
        suffix += ["-f", "webm", "-cluster_time_limit", "1000"]
    else:
        suffix += ["-movflags", "+frag_keyframe+empty_moov+default_base_moof", "-f", "mp4"]
    suffix.append(os.path.basename(dst))

    variants = []
    if "nvenc" in str(hw or "").lower():
        variants.append(("nvenc", _encode_args(codec, "nvenc", bitrate_kbps, fps)))
    variants.append(("software", _encode_args(codec, "software", bitrate_kbps, fps)))

    last_err = ""
    try:
        for tag, vargs in variants:
            args = prefix + vargs + suffix
            proc = None
            err = b""
            try:
                if callable(log):
                    log(f"encode {tag} threads=auto filter_threads={cpu_threads}")
                proc = subprocess.Popen(
                    args, cwd=workdir, stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE, creationflags=CREATE_NO_WINDOW)
                if proc_holder is not None:
                    proc_holder.append(proc)
                _out, err = proc.communicate()
            except Exception as e:
                last_err = str(e)
                try:
                    os.remove(dst)
                except OSError:
                    pass
                continue
            finally:
                if proc is not None and proc_holder is not None:
                    try:
                        proc_holder.remove(proc)
                    except ValueError:
                        pass
            if (proc is not None and proc.returncode == 0
                    and os.path.isfile(dst) and os.path.getsize(dst) >= 10_000):
                return True, dst
            tail = (err or b"").decode("utf-8", "ignore")[-600:]
            last_err = tail or (
                f"ffmpeg 退出码 {proc.returncode}" if proc is not None else "ffmpeg 未启动")
            if tag == "nvenc" and callable(log):
                log("nvenc failed, fallback software: " + last_err[:300])
            try:
                os.remove(dst)
            except OSError:
                pass
        return False, last_err or "未生成有效文件"
    finally:
        try:
            os.remove(filter_path)
        except OSError:
            pass
