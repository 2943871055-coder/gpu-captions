# -*- coding: utf-8 -*-
"""验证暂停机制与最小化/关闭语义（不启动真正的引擎）。

A. 命名事件往返：set_pause(True/False) 与 pause_requested() 是否一致，
   而且必须能**反复切换**（CreateEventW 的初始状态只在首次创建生效，
   这里就是专门守这个坑）。
B. UI：最小化后仍在任务栏；关闭按钮按设置分流；closeEvent 拦截。
"""
import os
import sys

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import runner

fails = []


def check(name, cond, extra=""):
    print("%-52s %s %s" % (name, "OK" if cond else "**FAIL**", extra), flush=True)
    if not cond:
        fails.append(name)


print("=== A. 命名事件 ===", flush=True)
runner.set_pause(False)
check("初始未暂停", runner.pause_requested() is False)

# 关键回归：必须能来回切换多次
seq = [True, False, True, False, True]
got = []
for want in seq:
    runner.set_pause(want)
    got.append(bool(runner.pause_requested()))
check("多次切换都生效", got == seq, "期望 %s 实际 %s" % (seq, got))

runner.set_pause(True)
check("暂停后 pause_requested=True", runner.pause_requested() is True)
runner.set_pause(False)
check("恢复后 pause_requested=False", runner.pause_requested() is False)

# 幂等
runner.set_pause(True)
runner.set_pause(True)
check("重复置位仍为 True", runner.pause_requested() is True)
runner.set_pause(False)
runner.set_pause(False)
check("重复清除仍为 False", runner.pause_requested() is False)

print("\n=== B. UI 语义 ===", flush=True)
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)
import ui

bar = ui.CaptionBar()
app.processEvents()

# B1 最小化：不是后台，引擎不应被暂停
bar.cfg["close_action"] = "background"
bar.set_pause(False)
bar.show()
app.processEvents()
bar.minimize_bar()
app.processEvents()
check("最小化后窗口仍在（非隐藏）", bar.isVisible() is True)
check("最小化状态生效", bar.isMinimized() is True)
check("最小化不算暂停", runner.pause_requested() is False)

# B2 从托盘恢复
bar.show_bar()
app.processEvents()
check("恢复后不再最小化", bar.isMinimized() is False)
check("恢复后可见", bar.isVisible() is True)

# B3 关闭 = 转后台：界面隐藏 + 暂停置位
bar.hide_to_background()
app.processEvents()
check("关闭到后台：界面隐藏", bar.isVisible() is False)
check("关闭到后台：引擎已暂停", runner.pause_requested() is True)

# B4 从后台恢复应解除暂停
bar.show_bar()
app.processEvents()
check("从后台恢复：解除暂停", runner.pause_requested() is False)

# B5 closeEvent：background 模式必须被拦截
from PySide6.QtGui import QCloseEvent

ev = QCloseEvent()
bar.cfg["close_action"] = "background"
bar.closeEvent(ev)
check("background 模式拦截关闭", ev.isAccepted() is False)
check("background 模式触发暂停", runner.pause_requested() is True)

# B6 closeEvent：quit 模式应放行
runner.set_pause(False)
ev2 = QCloseEvent()
bar.cfg["close_action"] = "quit"
bar.closeEvent(ev2)
check("quit 模式放行关闭", ev2.isAccepted() is True)

# B7 设置项写盘
dlg = ui.SettingsDialog(bar)
dlg.cb_close.setCurrentIndex(1)
check("设置写为 quit", bar.cfg["close_action"] == "quit")
dlg.cb_close.setCurrentIndex(0)
check("设置写为 background", bar.cfg["close_action"] == "background")

import json
cfgdisk = json.load(open(ui.CONFIG_PATH, encoding="utf-8"))
check("close_action 已落盘", cfgdisk.get("close_action") == "background")

# B8 恢复默认要同步下拉框
dlg.cb_close.setCurrentIndex(1)
dlg.on_reset()
check("恢复默认后下拉框同步", dlg.cb_close.currentIndex() == 0)

runner.set_pause(False)
print("\n%s" % ("全部通过" if not fails else "失败 %d 项: %s" %
                (len(fails), ", ".join(fails))), flush=True)
sys.exit(1 if fails else 0)
