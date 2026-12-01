# -*- coding: utf-8 -*-
"""端到端：最小化真实窗口 30 秒后还原，验证字幕是否为最新。

用 Win32 消息最小化/还原真实 UI 窗口（模拟用户点任务栏），
期间持续读 run.log 的定稿计数，还原后截图 + 读标签文本。
"""
import ctypes
import subprocess
import sys
import time

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)

u32 = ctypes.windll.user32
u32.GetWindowThreadProcessId.restype = ctypes.c_ulong


def find_ui_hwnd(pid):
    """按 pid 找该进程最大的可见顶层窗口。"""
    found = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, _):
        p = ctypes.c_ulong()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(hwnd):
            r = ctypes.create_string_buffer(16)
            u32.GetWindowRect(hwnd, r)
            found.append(hwnd)
        return True

    u32.EnumWindows(EnumProc(cb), None)
    return found[0] if found else None


def log_count():
    try:
        with open(BASE + r"\run.log", encoding="utf-8") as f:
            return sum(1 for ln in f if "定稿" in ln)
    except OSError:
        return -1


ps = ("Get-Process pythonw3.12 -ErrorAction SilentlyContinue | "
      "Where-Object { $_.StartTime -gt (Get-Date).AddMinutes(-3) } | "
      "Select-Object Id | ConvertTo-Json -Compress")
out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                     capture_output=True, text=True).stdout.strip()
print("pythonw 进程:", out)

import json
ids = [int(q["Id"]) for q in (json.loads(out) if out.startswith("[")
                              else [json.loads(out)])]
print("候选 pid:", ids)

ui_pid = None
for pid in ids:
    hwnd = find_ui_hwnd(pid)
    if hwnd:
        ui_pid, UI_HWND = pid, hwnd
        print("找到窗口: pid=%d hwnd=%s" % (pid, hwnd))
        break

if not ui_pid:
    print("没找到 UI 窗口")
    sys.exit(1)

SW_MINIMIZE, SW_RESTORE = 6, 9
print("\n最小化前定稿数:", log_count())
u32.ShowWindow(UI_HWND, SW_MINIMIZE)
print("已最小化，等 30 秒…")
c0 = log_count()
time.sleep(30)
c1 = log_count()
print("最小化期间新增定稿:", c1 - c0, "句")

u32.ShowWindow(UI_HWND, SW_RESTORE)
u32.SetForegroundWindow(UI_HWND)
print("已还原，等 3 秒让界面补画…")
time.sleep(3)

print("还原后定稿数:", log_count())
r = subprocess.run(["powershell", "-ExecutionPolicy", "Bypass", "-File",
                    BASE + r"\capture.ps1", "-Mode", "screen",
                    "-Out", BASE + r"\chk_min.png"],
                   capture_output=True, text=True)
print(r.stdout.strip() or r.stderr.strip())
