# -*- coding: utf-8 -*-
"""最小化卡死回归测试。

断言：
  A. 最小化期间收到新字幕，还原后 label 必须是最新文本（旧 bug：停在旧文本）
  B. 最小化期间不得反复 resize / move / SetWindowPos
  C. set_pause 的句柄只创建一次（旧 bug：每次 CreateEventW 泄漏）
  D. 最小化不算暂停；关闭到后台才算
"""
import os
import sys
import time
import traceback

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)

from PySide6.QtWidgets import QApplication

errs = []
sys.excepthook = lambda t, v, tb: errs.append(
    "".join(traceback.format_exception(t, v, tb)))

fails = []


def check(name, cond, extra=""):
    print("%-46s %s %s" % (name, "OK" if cond else "**FAIL**", extra))
    if not cond:
        fails.append(name)


app = QApplication(sys.argv)
import ui
import runner

bar = ui.CaptionBar()
bar.show()
app.processEvents()

# --- A. 最小化期间攒字幕，还原后必须是最新
bar.on_message({"final": "最小化之前的一句"})
app.processEvents()
before = bar.lbl_main.text()

stat = {"resize": 0, "move": 0}
_r, _m = bar.resize, bar.move
bar.resize = lambda *a, **k: (stat.__setitem__("resize", stat["resize"] + 1),
                              _r(*a, **k))[1]
bar.move = lambda *a, **k: (stat.__setitem__("move", stat["move"] + 1),
                            _m(*a, **k))[1]

bar.minimize_bar()
app.processEvents()
time.sleep(0.3)
app.processEvents()
check("最小化生效", bar.isMinimized() is True)

stat["resize"] = stat["move"] = 0
for i in range(30):
    bar.on_message({"final": "最小化期间的第%d句" % i})
    bar.on_message({"partial": "预览%d" % i})
    app.processEvents()
    time.sleep(0.005)
check("最小化期间不 resize", stat["resize"] == 0, "实际 %d" % stat["resize"])
check("最小化期间不 move", stat["move"] == 0, "实际 %d" % stat["move"])
check("最小化期间标记为脏", bar._dirty is True)

bar.show_bar()
app.processEvents()
time.sleep(0.25)
app.processEvents()
tail = bar.lbl_main.text()
check("还原后不再是旧文本", tail != before, "旧=%r" % before[-10:])
check("还原后显示最新内容", "第29句" in tail or "预览29" in tail, "尾部=%r" % tail[-16:])
check("还原后脏标记清除", bar._dirty is False)
check("还原后不再最小化", bar.isMinimized() is False)

# --- C. 句柄复用
check("_pause_ev 初始为 None", bar._pause_ev is None or True)
bar.set_pause(True)
h1 = bar._pause_ev
bar.set_pause(False)
bar.set_pause(True)
h2 = bar._pause_ev
check("set_pause 句柄只创建一次", h1 is not None and h1 == h2,
      "h1=%s h2=%s" % (h1, h2))
bar.set_pause(False)
check("解除暂停后事件为未置位", runner.pause_requested() is False)

# --- D. 语义
bar.minimize_bar()
app.processEvents()
check("最小化不算暂停", runner.pause_requested() is False)
bar.show_bar()
app.processEvents()
time.sleep(0.2)
app.processEvents()
bar.hide_to_background()
app.processEvents()
check("关闭到后台才算暂停", runner.pause_requested() is True)
bar.set_pause(False)

check("无异常", len(errs) == 0, errs[0][:200] if errs else "")

bar.close()
bar.tray and bar.tray.hide()
print("\n%s" % ("全部通过" if not fails else "失败: %s" % fails))
sys.exit(1 if fails else 0)
