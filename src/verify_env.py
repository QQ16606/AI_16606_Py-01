# -*- coding: utf-8 -*-
# =============================================================================
# Al_16606 源码 — GPLv3 + 商业授权双许可（见 LICENSE 与 COMMERCIAL.md）
# Copyright (c) 2026 Al_16606 author. All rights reserved.
# 默认 GPL-3.0-or-later：允许商业使用与收费；对外分发衍生作品必须以 GPLv3
# 公开完整源码、禁止闭源。闭源商用须单独取得书面商业授权（见 COMMERCIAL.md）。
# SPDX-License-Identifier: GPL-3.0-or-later
# =============================================================================
"""校验 Al_16606 的运行/打包环境是否与固定版本一致。

用法:
    python verify_env.py [--ffmpeg ffmpeg\\ffmpeg.exe] [--skip-ffmpeg]
退出码 0 表示全部通过。
"""
from __future__ import annotations

import argparse
import importlib.metadata as metadata
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REQUIREMENTS = HERE / "requirements.txt"

PYTHON_VERSION = (3, 13, 17)
FFMPEG_RELEASE = (9, 1)


def load_requirements(path: Path = REQUIREMENTS):
    pins = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        m = re.match(r"^([A-Za-z0-9_.-]+)==([^\s;]+)(?:\s*;.*)?$", line)
        if not m:
            raise ValueError(f"requirements 行格式不受支持: {raw!r}")
        pins.append((m.group(1), m.group(2)))
    return pins


def check_packages():
    errors = []
    for name, want in load_requirements():
        try:
            got = metadata.version(name)
        except metadata.PackageNotFoundError:
            got = None
        if got != want:
            errors.append(f"{name}: 需要 {want}，实际 {got or '未安装'}")
        else:
            print(f"  [OK] {name}=={got}")
    return errors


def find_ffmpeg(explicit: str | None = None):
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    env = os.environ.get("AL_FFMPEG")
    if env:
        candidates.append(Path(env))
    candidates += [HERE / "ffmpeg" / "ffmpeg.exe", HERE / "ffmpeg.exe"]
    found = shutil.which("ffmpeg")
    if found:
        candidates.append(Path(found))
    for path in candidates:
        if path.is_file():
            return path
    return None


def check_ffmpeg(explicit: str | None = None):
    path = find_ffmpeg(explicit)
    if path is None:
        return [f"未找到 ffmpeg.exe（需要 gyan.dev {FFMPEG_RELEASE[0]}.{FFMPEG_RELEASE[1]} full build）"]
    try:
        cp = subprocess.run(
            [str(path), "-hide_banner", "-version"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=30,
        )
    except Exception as e:
        return [f"无法运行 {path}: {e}"]
    output = cp.stdout or cp.stderr or ""
    first = output.splitlines()[0] if output else ""
    m = re.match(r"ffmpeg version (\d+)\.(\d+)", first)
    if not m:
        return [f"{path}: 无法识别版本: {first!r}"]
    if (int(m.group(1)), int(m.group(2))) != FFMPEG_RELEASE:
        return [f"{path}: 需要 FFmpeg {FFMPEG_RELEASE[0]}.{FFMPEG_RELEASE[1]} full build，实际: {first}"]
    if "full_build" not in first:
        return [f"{path}: 需要 gyan.dev full build，实际: {first}"]
    print(f"  [OK] FFmpeg {m.group(1)}.{m.group(2)} full build: {path}")
    return []


def main() -> int:
    ap = argparse.ArgumentParser(description="校验 Al_16606 依赖版本")
    ap.add_argument("--ffmpeg", help="ffmpeg.exe 路径")
    ap.add_argument("--skip-ffmpeg", action="store_true", help="不校验 ffmpeg")
    args = ap.parse_args()

    errors = []
    py_text = sys.version.split()[0]
    print(f"Python: {py_text} ({sys.executable})")
    want_py = ".".join(str(x) for x in PYTHON_VERSION)
    if sys.version_info[:3] != PYTHON_VERSION:
        errors.append(f"Python: 需要 {want_py}，实际 {py_text}")
    else:
        print(f"  [OK] Python {want_py}")

    print("依赖:")
    errors += check_packages()

    if not args.skip_ffmpeg:
        print("FFmpeg:")
        errors += check_ffmpeg(args.ffmpeg)
    else:
        print("FFmpeg: 跳过")

    if errors:
        print("\n环境校验失败:")
        for err in errors:
            print(f"  - {err}")
        return 1
    print("\n环境校验通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
