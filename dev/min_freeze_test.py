# -*- coding: utf-8 -*-
"""复现「最小化一段时间后字幕卡死」。

场景：最小化 -> 等 7 秒（force_topmost 每 2s 跑一次）-> 期间持续来新字幕
      -> 还原 -> 看字幕是否还更新、期间有没有异常、reposition 被调了多少次。
"""
import os
import sys
import time
import traceback

BASE = r"D:\apps\GPUCaptions"
sys.path.insert(0, BASE)
if os.environ.get("REAL_PLATFORM") != "1":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

errs = []


def hook(t, v, tb):
    errs.append("".join(traceback.format_exception(t, v, tb)))


sys.excepthook = hook

app = QApplication(sys.argv)
import ui

bar = ui.CaptionBar()
bar.show()
app.processEvents()

calls = {"reposition": 0, "topmost": 0}
_orig_rep = bar.reposition


def rep():
    calls["reposition"] += 1
    return _orig_rep()


bar.reposition = rep
_orig_top = bar.force_topmost


def top():
    calls["topmost"] += 1
    return _orig_top()


bar._top_timer.timeout.disconnect()
bar._top_timer.timeout.connect(top)

bar.minimize_bar()
app.processEvents()

t0 = time.time()
i = 0
while time.time() - t0 < 7.0:
    if time.time() - t0 > i * 0.4:
        i += 1
        bar.on_message({"final": "第%d句测试文本内容" % i})
    app.processEvents()
    time.sleep(0.01)

print("最小化 %.1fs 后：" % (time.time() - t0))
print("  isMinimized =", bar.isMinimized())
print("  isVisible   =", bar.isVisible())
print("  label 尾部  =", repr(bar.lbl_main.text()[-16:]))
print("  收到消息    =", i, "条")
print("  force_topmost 调用 =", calls["topmost"])
print("  reposition 调用    =", calls["reposition"])
print("  异常数      =", len(errs))
for e in errs[:2]:
    print(e)

bar.show_bar()
app.processEvents()
print("还原后：minimized =", bar.isMinimized(), "visible =", bar.isVisible())
bar.on_message({"final": "还原后的新句子"})
app.processEvents()
print("还原后 label 尾部 =", repr(bar.lbl_main.text()[-20:]))
