"""Open Live from the client, even before the Remote Script is reachable."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import subprocess


def live_path():
    override = os.getenv("ABLETONIUS_LIVE_EXE")
    root = Path(os.getenv("ProgramData", r"C:\ProgramData")) / "Ableton"
    paths = [Path(override)] if override else list(root.glob("Live 12*/Program/Ableton Live 12*.exe"))
    if len(paths) != 1 or not paths[0].is_file() or paths[0].suffix.lower() != ".exe":
        raise ValueError("Set ABLETONIUS_LIVE_EXE to the full path of your Live executable.")
    return paths[0].resolve()


def focus(pid):
    user = ctypes.windll.user32
    windows = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def collect(hwnd, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(hwnd) and user.GetWindowTextLengthW(hwnd):
            windows.append(hwnd)
        return True

    user.EnumWindows(collect, 0)
    if windows:
        hwnd = wintypes.HWND(windows[0])
        if user.IsIconic(hwnd):
            user.ShowWindow(hwnd, 9)  # SW_RESTORE
        return bool(user.SetForegroundWindow(hwnd))
    return False


def open_live():
    if os.name != "nt":
        raise RuntimeError("Launching Live requires Windows.")
    import psutil
    for process in psutil.process_iter(["name"]):
        if re.fullmatch(r"Ableton Live \d+.*\.exe", process.info["name"] or "", re.I):
            return "Live activated." if focus(process.pid) else "Live is already running or starting."
    path = live_path()
    subprocess.Popen([str(path)], cwd=path.parent)
    return f"Opening {path.stem}."
