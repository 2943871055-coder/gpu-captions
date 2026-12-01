# -*- coding: utf-8 -*-
"""跨进程验证：A 进程置位暂停，B 进程能否读到。

这才是真实链路（UI 进程 set_pause，引擎进程 pause_requested）。
同进程内验证是测不出「命名对象只能跨进程共享」这个特性的。
"""
import os
import subprocess
import sys
import time

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)

CHILD = r'''
import sys
sys.path.insert(0, r"D:\apps\GPUCaptions")
import runner
print("1" if runner.pause_requested() else "0")
'''

def probe():
    p = subprocess.run([sys.executable, "-c", CHILD],
                       capture_output=True, text=True, encoding="utf-8")
    return p.stdout.strip() == "1"

import runner

fails = []
def check(name, cond, extra=""):
    print("%-46s %s %s" % (name, "OK" if cond else "**FAIL**", extra), flush=True)
    if not cond:
        fails.append(name)

runner.set_pause(False)
check("跨进程：初始未暂停", probe() is False)

runner.set_pause(True)
time.sleep(0.1)
check("跨进程：置位后子进程读到暂停", probe() is True)

runner.set_pause(False)
time.sleep(0.1)
check("跨进程：清除后子进程读到未暂停", probe() is False)

print()
print("全部通过" if not fails else "失败: %s" % fails, flush=True)
sys.exit(1 if fails else 0)
