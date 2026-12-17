# -*- coding: utf-8 -*-
# =============================================================================
# Al_16606 源码 — GPLv3 + 商业授权双许可（见 LICENSE 与 COMMERCIAL.md）
# Copyright (c) 2026 Al_16606 author. All rights reserved.
# 默认 GPL-3.0-or-later：允许商业使用与收费；对外分发衍生作品必须以 GPLv3
# 公开完整源码、禁止闭源。闭源商用须单独取得书面商业授权（见 COMMERCIAL.md）。
# SPDX-License-Identifier: GPL-3.0-or-later
# =============================================================================
r"""Al_16606 一键打包脚本（PyInstaller onefile）。

产出：<输出目录>\\Al_16606.exe  （单文件，内置 ffmpeg.exe）

固定命名约定
------------
* 二进制文件名                          : Al_16606.exe
* 任务管理器「名称」列（FileDescription） : Flawless Screen Capture-Al_16606
* ProductName                           : Flawless Screen Capture-Al_16606
* 内置的 ffmpeg.exe 也写入同一 FileDescription / ProductName，
  这样任务管理器里主进程和 ffmpeg 子进程显示同一个名字。
  ffmpeg 的程序代码没有任何改动，只是新增了版本信息资源；
  其 Comments 字段注明它是 FFmpeg，属性对话框里仍可看出真实身份。

用法
----
    python build_exe.py                                  # 自动在上级目录的 ffmpeg-*\\**\\bin 里找 ffmpeg.exe
    python build_exe.py --ffmpeg X:\\path\\ffmpeg.exe    # 指定 ffmpeg
    python build_exe.py --out D:\\out --work D:\\tmp     # 指定输出 / 工作目录
    python build_exe.py --no-install-deps                # 不自动 pip 安装依赖，只做版本校验

构建环境（重要）
----------------
* 必须用 **Python 3.13** 打包（原件 Al_16606_新界面.exe 内置 python313.dll = 3.13.17）。
  建议固定 3.13.17；用 3.15 打包会改变运行行为，曾导致录制逻辑异常，切勿再用 3.15。
  解释器：C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe
* ffmpeg 必须用 gyan.dev 的 **9.1 full build**（项目 ffmpeg\\ 已附带）。
  9.1 已删除 -vsync，但本程序全程使用 -fps_mode cfr，不受影响；
  屏幕采集主路径为 ddagrab（DDA）与 WGC（windows-capture）；仅无 GPU 时回退 gdigrab。
  也不要使用 BtbN GPL 裁剪版（缺 libaom/libsvtav1/libvvenc/whisper 等编码器）。

依赖版本锁定在 requirements.txt。默认缺失/版本不符时会自动 pip 安装；
完整环境（含 Python 3.13.17 与 FFmpeg 9.1）可用 install_deps.bat 一键准备。
"""
from __future__ import annotations

import argparse
import ctypes
import glob
import importlib.metadata as metadata
import os
import re
import shutil
import struct
import subprocess
import sys

APP_NAME = "Al_16606"                      # 二进制文件名：Al_16606.exe
DISPLAY_NAME = "Flawless Screen Capture-Al_16606"   # 任务管理器显示名
APP_VERSION = (1, 0, 0, 0)
LANG_ID = 1033                            # en-US
CODEPAGE = 1200                           # Unicode

HERE = os.path.dirname(os.path.abspath(__file__))

MAIN_STRINGS = {
    "FileDescription": DISPLAY_NAME,
    "FileVersion": ".".join(str(x) for x in APP_VERSION),
    "InternalName": APP_NAME,
    "OriginalFilename": APP_NAME + ".exe",
    "ProductName": DISPLAY_NAME,
    "ProductVersion": ".".join(str(x) for x in APP_VERSION),
}

FFMPEG_REQUIRED = (9, 1)
FFMPEG_RELEASE = ".".join(str(x) for x in FFMPEG_REQUIRED)

FFMPEG_STRINGS = {
    "FileDescription": DISPLAY_NAME,
    "FileVersion": FFMPEG_RELEASE,
    "InternalName": "ffmpeg",
    "OriginalFilename": "ffmpeg.exe",
    "ProductName": DISPLAY_NAME,
    "ProductVersion": FFMPEG_RELEASE,
    "Comments": f"Bundled FFmpeg {FFMPEG_RELEASE} (GPL, gyan.dev full build). Program code unmodified; "
                "version resource added by the Al_16606 build.",
}

PYTHON_REQUIRED = (3, 13)
PYTHON_RECOMMENDED = (3, 13, 17)


# ---------------------------------------------------------------------------
# 版本信息资源（VS_VERSIONINFO）的构造与写入
# ---------------------------------------------------------------------------
def _pad4(b: bytes) -> bytes:
    return b + b"\x00" * (-len(b) % 4)


def _node(key: str, value: bytes = b"", text: bool = False, children=()) -> bytes:
    """一个 VS_VERSIONINFO 节点：6 字节头 + UTF-16 键 + 值 + 子节点。

    对齐要点（这正是之前 ERROR_INVALID_DATA 的根因）：
    szKey 紧跟在 6 字节头之后，Value 必须落在 4 字节边界上。
    因此 padding 要按「绝对偏移 6 + len(szKey)」来算，让 (6 + len(key_b)) % 4 == 0，
    而不是把 szKey 单独 pad4（那样 6 + 4k 永远 ≡ 2，Value 会错位）。
    """
    key_raw = key.encode("utf-16-le") + b"\x00\x00"
    key_b = key_raw + b"\x00" * (-(6 + len(key_raw)) % 4)
    if text:
        vlen = len(value) // 2          # 以 WORD 计，含结尾的 NUL
    else:
        vlen = len(value)
    body = _pad4(value) if value else b""
    kids = b"".join(children)
    total = 6 + len(key_b) + len(body) + len(kids)
    return struct.pack("<HHH", total, vlen, 1 if text else 0) + key_b + body + kids


def _string_node(name: str, value: str) -> bytes:
    return _node(name, value.encode("utf-16-le") + b"\x00\x00", text=True)


def build_version_resource(strings: dict, file_version: tuple, product_version: tuple) -> bytes:
    fixed = struct.pack(
        "<13I",
        0xFEEF04BD, 0x00010000,
        (file_version[0] << 16) | file_version[1],
        (file_version[2] << 16) | file_version[3],
        (product_version[0] << 16) | product_version[1],
        (product_version[2] << 16) | product_version[3],
        0x3F,            # dwFileFlagsMask
        0x0,             # dwFileFlags
        0x40004,         # VOS_NT_WINDOWS32
        0x1,             # VFT_APP
        0x0, 0x0, 0x0,
    )
    table = _node(f"{LANG_ID:04x}{CODEPAGE:04x}", children=[_string_node(k, v) for k, v in strings.items()])
    return _node("VS_VERSION_INFO", fixed, children=[
        _node("StringFileInfo", children=[table]),
        _node("VarFileInfo", children=[_node("Translation", struct.pack("<HH", LANG_ID, CODEPAGE))]),
    ])


def _existing_version_langs(path: str):
    """列出文件里已有的 RT_VERSION 语言 ID（需要 pefile）。"""
    try:
        import pefile
    except ImportError:
        return []
    try:
        pe = pefile.PE(path, fast_load=True)
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
        langs = []
        for t in getattr(pe, "DIRECTORY_ENTRY_RESOURCE", type("E", (), {"entries": []})).entries:
            if t.id != 16:          # RT_VERSION
                continue
            for name in t.directory.entries:
                for lang in name.directory.entries:
                    langs.append(lang.id)
        pe.close()
        return langs
    except Exception:
        return []


def set_version_info(path: str, strings: dict, file_version: tuple, product_version: tuple) -> None:
    """用 Win32 UpdateResource 把版本信息写进 exe（保留图标等其它资源）。"""
    if os.name != "nt":
        raise OSError("set_version_info 只能在 Windows 上运行")
    blob = build_version_resource(strings, file_version, product_version)
    buf = ctypes.create_string_buffer(blob)

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.BeginUpdateResourceW.argtypes = [ctypes.c_wchar_p, ctypes.c_int]
    k32.BeginUpdateResourceW.restype = ctypes.c_void_p
    k32.UpdateResourceW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                    ctypes.c_ushort, ctypes.c_void_p, ctypes.c_uint]
    k32.UpdateResourceW.restype = ctypes.c_int
    k32.EndUpdateResourceW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    k32.EndUpdateResourceW.restype = ctypes.c_int

    handle = k32.BeginUpdateResourceW(os.path.abspath(path), False)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())

    def update(lang, data):
        ok = k32.UpdateResourceW(handle, ctypes.c_void_p(16), ctypes.c_void_p(1), lang,
                                 buf if data else None, len(blob) if data else 0)
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    try:
        # 先清掉已有的版本资源（任何语言），避免出现两份互相冲突的版本信息
        for lang in _existing_version_langs(path):
            if lang != LANG_ID:
                update(lang, False)
        update(LANG_ID, True)
    except Exception:
        k32.EndUpdateResourceW(handle, True)   # 放弃更改
        raise
    if not k32.EndUpdateResourceW(handle, False):
        raise ctypes.WinError(ctypes.get_last_error())


def read_version_strings(path: str) -> dict:
    """读回 exe 的版本信息字符串，用于自检。"""
    out = {}
    try:
        import pefile
        pe = pefile.PE(path, fast_load=True)
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
        for fi in getattr(pe, "FileInfo", []) or []:
            for entry in fi:
                if getattr(entry, "Key", None) == b"StringFileInfo":
                    for st in entry.StringTable:
                        for k, v in st.entries.items():
                            out[k.decode("utf-8", "ignore")] = v.decode("utf-8", "ignore")
        pe.close()
    except Exception as e:  # 读不回不视为失败，交由调用方另行校验
        out["_error"] = repr(e)
    return out


def pyinstaller_version_text(strings: dict) -> str:
    """生成 PyInstaller --version-file 用的 Python 文本。"""
    lines = [
        "# UTF-8",
        "# 由 build_exe.py 生成，请勿手改；改命名请改 build_exe.py 顶部的常量。",
        "VSVersionInfo(",
        "  ffi=FixedFileInfo(",
        f"    filevers={APP_VERSION!r}, prodvers={APP_VERSION!r}, mask=0x3f, flags=0x0,",
        "    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),",
        "  kids=[",
        "    StringFileInfo([",
        f"      StringTable('{LANG_ID:04x}{CODEPAGE:04x}', [",
    ]
    for k, v in strings.items():
        lines.append(f"        StringStruct('{k}', {v!r}),")
    lines += [
        "      ])]),",
        "    VarFileInfo([VarStruct('Translation', [1033, 1200])])",
        "  ]",
        ")",
    ]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# 打包
# ---------------------------------------------------------------------------
def find_ffmpeg(start: str) -> str:
    """优先使用项目自带的 ffmpeg\\ffmpeg.exe，其次找上级目录的 gyan.dev full build。

    注意：不要用 BtbN 的 GPL 裁剪版——它缺少原件依赖的编码器
    （libaom / libsvtav1 / libvvenc / whisper 等），会导致录制能力退化。
    """
    base = os.path.abspath(start)
    local = os.path.join(base, "ffmpeg", "ffmpeg.exe")
    if os.path.isfile(local):
        return local
    parent = os.path.dirname(base)
    hits = [
        os.path.join(base, "ffmpeg.exe"),
        *glob.glob(os.path.join(parent, "ffmpeg-*", "**", "bin", "ffmpeg.exe"), recursive=True),
    ]
    hits = [h for h in hits if os.path.isfile(h)]
    if not hits:
        return ""
    # 优先 gyan.dev full build
    full = [h for h in hits if "full_build" in h.replace("\\", "/").lower()]
    pool = full or hits
    return sorted(pool, key=os.path.getmtime, reverse=True)[0]


def detect_ffmpeg(path: str):
    """返回 (版本元组, version 首行)；只有 FFMPEG_REQUIRED 对应的 full build 才返回版本，否则版本为 None。"""
    try:
        r = subprocess.run(
            [path, "-hide_banner", "-version"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
        )
    except Exception as e:
        return None, f"无法运行 ffmpeg: {e}"
    output = r.stdout or r.stderr or ""
    first = output.splitlines()[0] if output else ""
    m = re.match(r"ffmpeg version (\d+)\.(\d+)(?:\.(\d+))?", first)
    if not m:
        return None, first
    version = (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))
    if version[:2] != FFMPEG_REQUIRED or "full_build" not in first.lower():
        return None, first
    return version, first


def parse_requirements(path: str):
    pins = []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.split("#", 1)[0].strip()
            if not line or line.startswith("-") or "==" not in line:
                continue
            name, version = line.split("==", 1)
            pins.append((name.strip(), version.strip()))
    return pins


def unmet_requirements():
    path = os.path.join(HERE, "requirements.txt")
    if not os.path.isfile(path):
        return None, []
    unmet = []
    for name, want in parse_requirements(path):
        try:
            got = metadata.version(name)
        except metadata.PackageNotFoundError:
            got = None
        if got != want:
            unmet.append((name, want, got))
    return path, unmet


def ensure_dependencies(install: bool) -> bool:
    """默认自动用 pip 安装 requirements.txt 中锁定的版本。"""
    req, unmet = unmet_requirements()
    if req is None:
        print("[依赖] 未找到 requirements.txt，跳过固定版本检查")
        return True
    if not unmet:
        print("[依赖] requirements.txt 中的固定版本均已安装")
        return True
    print("[依赖] 以下包未安装或版本不符：")
    for name, want, got in unmet:
        print(f"  - {name}: 需要 {want}，当前 {got or '未安装'}")
    if not install:
        print("[错误] 请运行 install_deps.bat，或去掉 --no-install-deps")
        return False
    print("[依赖] 通过 pip 安装 requirements.txt（默认自动安装）...")
    cmd = [
        sys.executable, "-m", "pip", "install",
        "--disable-pip-version-check", "--no-input", "--only-binary=:all:",
        "-r", req,
    ]
    if subprocess.call(cmd) != 0:
        print("[错误] pip 安装依赖失败")
        return False
    _, unmet = unmet_requirements()
    if unmet:
        print("[错误] 安装后仍有版本不符：")
        for name, want, got in unmet:
            print(f"  - {name}: 需要 {want}，当前 {got or '未安装'}")
        return False
    print("[依赖] 安装完成，版本已匹配")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="打包 Al_16606.exe")
    ap.add_argument("--ffmpeg", help="ffmpeg.exe 路径；缺省时优先用项目 ffmpeg\\ffmpeg.exe")
    ap.add_argument("--out", help="输出目录（缺省：源码目录的上级目录）")
    ap.add_argument("--work", help="工作目录（缺省：系统临时目录下的 Al_16606_build）")
    ap.add_argument("--no-install-deps", action="store_true",
                    help="不自动 pip 安装依赖，只在版本不符时报错")
    args = ap.parse_args()

    src = HERE
    main_py = os.path.join(src, "main.py")
    if not os.path.isfile(main_py):
        print(f"[错误] 找不到 {main_py}，请把本脚本放在源码目录里运行")
        return 2

    if sys.version_info[:2] != PYTHON_REQUIRED:
        print(f"[错误] 必须使用 Python 3.13（当前 {sys.version.split()[0]}）；"
              "运行 install_deps.bat 会自动安装 3.13.17")
        return 2
    if sys.version_info[:3] != PYTHON_RECOMMENDED:
        print(f"[提示] 当前 Python {sys.version.split()[0]}；原 exe 使用的是 "
              f"{'.'.join(map(str, PYTHON_RECOMMENDED))}，建议运行 install_deps.bat")
    if not ensure_dependencies(not args.no_install_deps):
        return 2

    ffmpeg_src = args.ffmpeg or find_ffmpeg(src)
    if not ffmpeg_src or not os.path.isfile(ffmpeg_src):
        print("[错误] 找不到 ffmpeg.exe，请用 --ffmpeg 指定")
        return 2
    ffmpeg_ver, ffmpeg_line = detect_ffmpeg(ffmpeg_src)
    if ffmpeg_ver is None:
        print(f"[错误] ffmpeg 必须是 gyan.dev 的 {FFMPEG_RELEASE} full build")
        print(f"       当前: {ffmpeg_line or ffmpeg_src}")
        print("       提示: 运行 install_deps.bat 可自动安装")
        return 2
    out_dir = os.path.abspath(args.out or os.path.dirname(src))
    work = os.path.abspath(args.work or os.path.join(os.environ.get("TEMP", "."), "Al_16606_build"))
    build_dir = os.path.join(work, "build")
    os.makedirs(work, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)

    # 1) ffmpeg 副本：原始 ffmpeg 不动，只改副本
    ffmpeg_dst = os.path.join(work, "ffmpeg.exe")
    shutil.copy2(ffmpeg_src, ffmpeg_dst)
    ffmpeg_strings = dict(FFMPEG_STRINGS)
    ffmpeg_release = f"{ffmpeg_ver[0]}.{ffmpeg_ver[1]}"
    ffmpeg_strings["FileVersion"] = ffmpeg_release
    ffmpeg_strings["ProductVersion"] = ffmpeg_release
    pe_ver = (ffmpeg_ver[0], ffmpeg_ver[1], 0, 0)
    set_version_info(ffmpeg_dst, ffmpeg_strings, pe_ver, pe_ver)
    got = read_version_strings(ffmpeg_dst)
    print(f"[1/3] ffmpeg 副本已写入显示名: {got.get('FileDescription')!r}, "
          f"版本: {got.get('FileVersion')!r}")

    # 2) PyInstaller 版本信息文件
    ver_file = os.path.join(work, "version_info.txt")
    with open(ver_file, "w", encoding="utf-8") as f:
        f.write(pyinstaller_version_text(MAIN_STRINGS))
    print(f"[2/3] 版本信息文件: {ver_file}")

    # 3) 打包
    # 图标文件除了写入 exe 资源（任务管理器可见），还必须随包释放到 _MEIPASS，
    # 否则运行期 MainWindow._icon() 找不到 app.ico / app_icon.png，任务栏只能显示系统默认图标。
    icon_file = os.path.join(src, "app.ico")
    icon_png = os.path.join(src, "app_icon.png")
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile", "--windowed", "--clean", "--noconfirm",
        "--name", APP_NAME,
        "--icon", icon_file,
        "--add-data", f"{icon_file};.",
        "--add-data", f"{icon_png};.",
        "--add-binary", f"{ffmpeg_dst};.",
        "--version-file", ver_file,
        "--distpath", out_dir,
        "--workpath", build_dir,
        "--specpath", work,
        main_py,
    ]
    print("[3/3] PyInstaller 打包中，内置 ffmpeg 较大，请稍候 ...")
    rc = subprocess.call(cmd, cwd=src)
    if rc != 0:
        print(f"[错误] PyInstaller 失败，退出码 {rc}")
        return rc

    exe = os.path.join(out_dir, APP_NAME + ".exe")
    if not os.path.isfile(exe):
        print(f"[错误] 没有生成 {exe}")
        return 1
    info = read_version_strings(exe)
    size_mb = os.path.getsize(exe) / 1048576
    print("-" * 60)
    print(f"完成: {exe}  ({size_mb:.1f} MB)")
    print(f"  FileDescription : {info.get('FileDescription')!r}")
    print(f"  ProductName     : {info.get('ProductName')!r}")
    print(f"  OriginalFilename: {info.get('OriginalFilename')!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
