# -*- coding: utf-8 -*-
# =============================================================================
# Al_16606 源码 — GPLv3 + 商业授权双许可（见 LICENSE 与 COMMERCIAL.md）
# Copyright (c) 2026 Al_16606 author. All rights reserved.
# 默认 GPL-3.0-or-later：允许商业使用与收费；对外分发衍生作品必须以 GPLv3
# 公开完整源码、禁止闭源。闭源商用须单独取得书面商业授权（见 COMMERCIAL.md）。
# SPDX-License-Identifier: GPL-3.0-or-later
# =============================================================================
"""录制小条期间的全局输入锁定（Windows 低级键盘/鼠标钩子）。

锁定生效时：
- 键盘：前台不是本程序时全部拦截；本程序是前台时仍拦截 Win、Alt+Tab、Alt+Esc、
  Ctrl+Esc、Ctrl+Shift+Esc、Alt+F4、Alt+Space 等系统级组合键。
- 鼠标：移动和抬起始终放行；左/右/中/X 键按下与滚轮只有落在本进程窗口上才放行。
这样其它程序无法被打开或操作，而本程序的小条/控制条仍可点击、输入。

必须在拥有 Windows 消息循环的线程（Qt 主线程）中调用 install()。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os

WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14

WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MOUSEWHEEL = 0x020A
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
WM_MOUSEHWHEEL = 0x020E

VK_TAB = 0x09
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_MENU = 0x12
VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_F4 = 0x73

LRESULT = getattr(ctypes, "c_ssize_t", ctypes.c_longlong)
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)

_desk_u = ctypes.WinDLL("user32", use_last_error=True)
_desk_u.OpenInputDesktop.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_desk_u.OpenInputDesktop.restype = wt.HANDLE
_desk_u.GetUserObjectInformationW.argtypes = [
    wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD),
]
_desk_u.GetUserObjectInformationW.restype = wt.BOOL
_desk_u.CloseDesktop.argtypes = [wt.HANDLE]
_desk_u.CloseDesktop.restype = wt.BOOL


def input_desktop_name() -> str:
    """返回当前输入桌面名称（正常桌面为 Default；安全桌面/锁屏时通常访问失败）。"""
    h = _desk_u.OpenInputDesktop(0, False, 0x0001)
    if not h:
        return "ERR:%d" % ctypes.get_last_error()
    try:
        buf = ctypes.create_unicode_buffer(256)
        need = wt.DWORD()
        ok = _desk_u.GetUserObjectInformationW(
            h, 2, buf, ctypes.sizeof(buf), ctypes.byref(need))
        if not ok:
            return "INFOERR:%d" % ctypes.get_last_error()
        return buf.value or "(empty)"
    finally:
        _desk_u.CloseDesktop(h)


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
        ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wt.POINT), ("mouseData", wt.DWORD), ("flags", wt.DWORD),
        ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    ]


class GlobalInputLock:
    """安装/卸载全局低级输入钩子；安装线程必须有消息循环。"""

    def __init__(self):
        self._pid = os.getpid()
        self._active = False
        self._kb_hook = None
        self._mouse_hook = None
        self._kb_proc = None
        self._mouse_proc = None
        self._error = ""
        self._u = ctypes.WinDLL("user32", use_last_error=True)
        self._k = ctypes.WinDLL("kernel32", use_last_error=True)
        u, k = self._u, self._k
        u.GetDC.argtypes = [ctypes.c_void_p]
        u.GetDC.restype = ctypes.c_void_p
        u.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, wt.DWORD]
        u.SetWindowsHookExW.restype = ctypes.c_void_p
        u.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        u.UnhookWindowsHookEx.restype = ctypes.c_int
        u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
        u.CallNextHookEx.restype = LRESULT
        u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u.GetAsyncKeyState.restype = ctypes.c_short
        u.GetForegroundWindow.argtypes = []
        u.GetForegroundWindow.restype = ctypes.c_void_p
        u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.DWORD)]
        u.GetWindowThreadProcessId.restype = wt.DWORD
        u.WindowFromPoint.argtypes = [wt.POINT]
        u.WindowFromPoint.restype = ctypes.c_void_p
        k.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
        k.GetModuleHandleW.restype = ctypes.c_void_p

    @property
    def active(self) -> bool:
        return self._active

    @property
    def last_error(self) -> str:
        return self._error

    def _fg_is_ours(self) -> bool:
        hwnd = self._u.GetForegroundWindow()
        if not hwnd:
            return False
        pid = wt.DWORD()
        self._u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value) == self._pid

    @staticmethod
    def _key_blocked(vk: int, msg: int, fg_ours: bool, alt: bool, ctrl: bool,
                     shift: bool) -> bool:
        # 系统级组合键始终拦截（即使本程序是前台，也不能借此切走/打开其它程序）
        if vk in (VK_LWIN, VK_RWIN):
            return True
        if vk == VK_TAB and alt:
            return True
        if vk == VK_ESCAPE and (alt or ctrl):
            return True
        if vk == VK_F4 and alt:
            return True
        if vk == VK_SPACE and alt:
            return True
        # 前台不是本程序：所有按键都拦截
        return not fg_ours

    @staticmethod
    def _mouse_blocked(msg: int, target_ours: bool) -> bool:
        if msg in (WM_MOUSEMOVE, WM_LBUTTONUP, WM_RBUTTONUP, WM_MBUTTONUP,
                   WM_XBUTTONUP):
            return False
        return not target_ours

    def _call_next(self, n_code, w_param, l_param):
        return self._u.CallNextHookEx(None, n_code, w_param, l_param)

    def _on_keyboard(self, n_code, w_param, l_param):
        if n_code < 0 or not self._active:
            return self._call_next(n_code, w_param, l_param)
        try:
            kb = ctypes.cast(l_param, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
            vk = int(kb.vkCode)
            msg = int(w_param or 0)
            fg_ours = self._fg_is_ours()
            alt = bool(kb.flags & 0x20) or bool(self._u.GetAsyncKeyState(VK_MENU) & 0x8000)
            ctrl = bool(self._u.GetAsyncKeyState(VK_CONTROL) & 0x8000)
            shift = bool(self._u.GetAsyncKeyState(VK_SHIFT) & 0x8000)
            if self._key_blocked(vk, msg, fg_ours, alt, ctrl, shift):
                return 1
        except Exception:
            # 钩子异常时放行，避免把整台机器锁死
            return self._call_next(n_code, w_param, l_param)
        return self._call_next(n_code, w_param, l_param)

    def _on_mouse(self, n_code, w_param, l_param):
        if n_code < 0 or not self._active:
            return self._call_next(n_code, w_param, l_param)
        msg = int(w_param or 0)
        if msg in (WM_MOUSEMOVE, WM_LBUTTONUP, WM_RBUTTONUP, WM_MBUTTONUP,
                   WM_XBUTTONUP):
            return self._call_next(n_code, w_param, l_param)
        try:
            ms = ctypes.cast(l_param, ctypes.POINTER(_MSLLHOOKSTRUCT)).contents
            pt = wt.POINT(int(ms.pt.x), int(ms.pt.y))
            hwnd = self._u.WindowFromPoint(pt)
            target_ours = False
            if hwnd:
                pid = wt.DWORD()
                self._u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                target_ours = int(pid.value) == self._pid
            if self._mouse_blocked(msg, target_ours):
                return 1
        except Exception:
            return self._call_next(n_code, w_param, l_param)
        return self._call_next(n_code, w_param, l_param)

    def install(self) -> bool:
        if self._active:
            return True
        if os.environ.get("AL_16606_NO_INPUT_LOCK") == "1":
            self._error = "disabled by AL_16606_NO_INPUT_LOCK"
            return False
        try:
            module = self._k.GetModuleHandleW(None)
            self._kb_proc = HOOKPROC(self._on_keyboard)
            self._mouse_proc = HOOKPROC(self._on_mouse)
            self._kb_hook = self._u.SetWindowsHookExW(
                WH_KEYBOARD_LL, self._kb_proc, module, 0)
            if not self._kb_hook:
                raise ctypes.WinError(ctypes.get_last_error())
            self._mouse_hook = self._u.SetWindowsHookExW(
                WH_MOUSE_LL, self._mouse_proc, module, 0)
            if not self._mouse_hook:
                raise ctypes.WinError(ctypes.get_last_error())
            self._active = True
            self._error = ""
            return True
        except Exception as e:
            self._error = repr(e)
            self.uninstall()
            return False

    def uninstall(self):
        self._active = False
        try:
            if self._kb_hook:
                self._u.UnhookWindowsHookEx(self._kb_hook)
        except Exception:
            pass
        try:
            if self._mouse_hook:
                self._u.UnhookWindowsHookEx(self._mouse_hook)
        except Exception:
            pass
        self._kb_hook = None
        self._mouse_hook = None
        self._kb_proc = None
        self._mouse_proc = None
