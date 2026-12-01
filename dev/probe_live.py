# -*- coding: utf-8 -*-
"""真实进程诊断：最小化 40 秒，全程采样 UI / 引擎的 CPU、句柄数、内存。

目的：区分「真卡死」和「界面不刷新」。
若 UI 句柄数单调上涨 -> 句柄泄漏（set_pause 每次 CreateEventW）。
若引擎进程消失 -> 暂停被误触发。
若 UI CPU 归零但句柄不涨 -> 纯粹是不重绘，不是卡死。
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)

UI_PORT = 23315
results = []


def sample(pid):
    """用 PowerShell 读句柄数与内存。"""
    ps = ("$p=Get-Process -Id %d -ErrorAction SilentlyContinue;"
          "if($p){'{0}|{1}' -f $p.HandleCount,[int]($p.WorkingSet64/1MB)}else{'-'}" % pid)
    p = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, text=True)
    return p.stdout.strip()


def main():
    # 1. 找到当前 UI 与引擎 pid
    ps = ("Get-Process pythonw*,python* -ErrorAction SilentlyContinue | "
          "Select-Object Id,ProcessName,StartTime | ConvertTo-Json -Compress")
    p = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, text=True)
    procs = json.loads(p.stdout or "[]")
    if isinstance(procs, dict):
        procs = [procs]
    print("当前 python 进程:")
    for q in procs:
        print("  pid=%s %s" % (q["Id"], q["ProcessName"]))

    ids = [int(q["Id"]) for q in procs]
    if not ids:
        print("没有进程在跑")
        return

    # 用消息量判断 UI 是否还在处理：连发 20 条，看 socket 是否接受
    def ping(n=20):
        ok = 0
        for i in range(n):
            try:
                s = socket.create_connection(("127.0.0.1", UI_PORT), timeout=1.0)
                s.sendall((json.dumps({"partial": "探针%d" % i},
                                      ensure_ascii=False) + "\n").encode("utf-8"))
                s.close()
                ok += 1
            except OSError as e:
                print("    发送失败:", e)
                break
        return ok

    print("\n连发 20 条探针 ->", ping(), "条成功")

    # 采样 40 秒
    print("\n采样 40 秒（每 5 秒一行）：pid | 句柄数 | 内存MB | 探针")
    for t in range(0, 45, 5):
        row = []
        for pid in ids[:2]:
            row.append("%d:%s" % (pid, sample(pid)))
        ok = ping(5)
        print("  t=%2ds  %s  探针 %d/5" % (t, "  ".join(row), ok), flush=True)
        time.sleep(5)


main()
