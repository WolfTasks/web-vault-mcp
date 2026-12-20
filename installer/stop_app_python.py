"""End web-vault's own console Python processes before an update or uninstall.

They are the stdio servers that Claude Code starts (python.exe -m web_vault serve). They have
no window, so the Restart Manager cannot close them, and their open files make the setup
abort. pythonw.exe stays: the window is closed by the Restart Manager, and the container
service by "container stop".

The installer runs this file with the installed python.exe, which can be any older version,
so it uses the standard library only. Usage: python.exe -I stop_app_python.py <app python dir>
It always exits with 0: nothing here may block the setup.
"""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes

TARGETS = ("python.exe",)
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def should_stop(image: str, app_python: str, *, own_pid: int, pid: int) -> bool:
    if not image or pid == own_pid:
        return False
    image = _norm(image)
    return os.path.dirname(image) == _norm(app_python) and os.path.basename(image) in TARGETS


def _pids() -> list[int]:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    size = 4096
    while True:
        arr = (wintypes.DWORD * size)()
        needed = wintypes.DWORD()
        if not k32.K32EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(needed)):
            return []
        count = needed.value // ctypes.sizeof(wintypes.DWORD)
        if count < size:
            return [p for p in arr[:count] if p]
        size *= 2


def _image(k32, handle) -> str:
    buf = ctypes.create_unicode_buffer(32768)
    length = wintypes.DWORD(len(buf))
    if not k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(length)):
        return ""
    return buf.value


def stop(app_python: str) -> int:
    """End matching processes; returns how many were ended."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                               wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    own = os.getpid()
    ended = 0
    for pid in _pids():
        handle = k32.OpenProcess(PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION
                                 | 0x00100000, False, pid)  # | SYNCHRONIZE
        if not handle:
            continue
        try:
            if should_stop(_image(k32, handle), app_python, own_pid=own, pid=pid):
                if k32.TerminateProcess(handle, 1):
                    k32.WaitForSingleObject(handle, 5000)
                    ended += 1
        finally:
            k32.CloseHandle(handle)
    return ended


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        return 0
    try:
        print(f"ended {stop(argv[0])} process(es)")
    except Exception as exc:  # noqa: BLE001 - never block the setup
        print(f"skipped: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
